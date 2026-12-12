from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.db.models import Count, Q
from django.http import Http404, HttpResponse, JsonResponse
from django.middleware.csrf import get_token
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views.decorators.http import require_GET

from accounts.forms import LoginForm
from applications.forms import APPLICATION_SORTS, ApplicationFilterForm, ApplicationForm
from applications.models import Application
from applications.services import delete_application, save_application_form
from vacancies.companies import company_catalog
from vacancies.forms import VacancyFilterForm
from vacancies.models import Direction, Vacancy
from vacancies.services.search import filter_vacancies
from vacancies.services.trends import vacancy_trend
from .http import ApiError, api_endpoint, paginate, parse_data, validate_filters
from .schema import build_schema
from .serializers import serialize_application, serialize_vacancy


@login_required
@require_GET
def docs(request):
    return render(request, "api/docs.html")


@api_endpoint(["GET"], public=True)
def schema(request):
    return JsonResponse(build_schema(), json_dumps_params={"ensure_ascii": False})


@api_endpoint(["GET"])
def index(request):
    return JsonResponse({"version": "1", "resources": {
        key: reverse(f"api:{name}") for key, name in (
            ("vacancies", "vacancy-list"), ("trend", "vacancy-trend"),
            ("applications", "application-list"), ("companies", "company-list"),
            ("directions", "direction-list"), ("session", "session"), ("schema", "schema"),
        )
    }, "documentation": reverse("api:docs")})


@api_endpoint(["GET", "POST", "DELETE"], public=True)
def session(request):
    if request.method == "POST":
        data = parse_data(request, allowed={"email", "password"}, required={"email", "password"})
        form = LoginForm(request, data={"username": data["email"], "password": data["password"]})
        if not form.is_valid():
            raise ApiError(401, "invalid_credentials", "Неверный email или пароль.")
        login(request, form.get_user())
    elif request.method == "DELETE":
        logout(request)
        return HttpResponse(status=204)
    user = request.user
    return JsonResponse({
        "authenticated": user.is_authenticated, "csrf_token": get_token(request),
        "user": {"id": user.pk, "email": user.email, "first_name": user.first_name,
                 "is_staff": user.is_staff} if user.is_authenticated else None,
    })


@api_endpoint(["GET"])
def vacancy_list(request):
    values = validate_filters(VacancyFilterForm, request)
    queryset = filter_vacancies(values, user=request.user).prefetch_related("directions")
    return paginate(request, queryset, serialize_vacancy)


@api_endpoint(["GET"])
def vacancy_detail(request, pk):
    return JsonResponse(serialize_vacancy(get_object_or_404(Vacancy.objects.prefetch_related("directions"), pk=pk)))


@api_endpoint(["GET"])
def trend(request):
    values = validate_filters(VacancyFilterForm, request)
    queryset = filter_vacancies(values, user=request.user)
    data = vacancy_trend(queryset, values["period"] or "week")
    data["percentage"] = float(data["percentage"]) if data["percentage"] is not None else None
    return JsonResponse({"count": queryset.count(), "period": values["period"] or "week", "trend": data})


@api_endpoint(["GET"])
def direction_list(request):
    directions = (Direction.objects.annotate(vacancy_count=Count("vacancies", distinct=True))
                  .order_by("-vacancy_count", "name", "slug").values("slug", "name", "vacancy_count"))
    return JsonResponse({"results": list(directions)})


@api_endpoint(["GET"])
def company_list(request):
    return paginate(request, [c for c in company_catalog().values() if c.vacancy_count], lambda c: {
        "key": c.key, "name": c.name, "hh_employer_id": c.employer_id,
        "source_url": c.url, "vacancy_count": c.vacancy_count,
    }, default_page_size=10)


def _save_plan(request, instance=None):
    data = parse_data(request, allowed={"vacancy", "scheduled_for", "note"},
                      required=() if request.method == "PATCH" else {"vacancy", "scheduled_for"})
    if instance and request.method == "PATCH":
        data = {"vacancy": instance.vacancy_id, "scheduled_for": instance.scheduled_for.isoformat(),
                "note": instance.note, **data}
    form = ApplicationForm(data, user=request.user, instance=instance)
    if not form.is_valid():
        raise ApiError(400, "validation_error", "Исправьте поля плана.", dict(form.errors))
    try:
        item = save_application_form(form)
    except IntegrityError:
        raise ApiError(409, "conflict", "Активный план на эту вакансию уже существует.") from None
    except ValidationError as exc:
        raise ApiError(409, "conflict", "; ".join(exc.messages)) from None
    response = JsonResponse(serialize_application(item), status=200 if instance else 201)
    if instance is None:
        response["Location"] = reverse("api:application-detail", args=[item.pk])
    return response


@api_endpoint(["GET", "POST"])
def application_list(request):
    if request.method == "POST":
        return _save_plan(request)
    values = validate_filters(ApplicationFilterForm, request)
    queryset = Application.objects.for_user(request.user).with_related()
    if values["date"]:
        queryset = queryset.for_date(values["date"])
    if values["status"]:
        queryset = queryset.filter(status=values["status"])
    if values["q"]:
        query = values["q"]
        queryset = queryset.filter(Q(vacancy__title__icontains=query) | Q(vacancy__company__icontains=query)
                                   | Q(note__icontains=query))
    queryset = queryset.order_by(*APPLICATION_SORTS[values["sort"] or "date"])
    return paginate(request, queryset, serialize_application)


@api_endpoint(["GET", "PUT", "PATCH", "DELETE"])
def application_detail(request, pk):
    item = get_object_or_404(Application.objects.for_user(request.user).with_related(), pk=pk)
    if request.method == "DELETE":
        delete_application(pk=item.pk, user=request.user)
        return HttpResponse(status=204)
    if request.method in {"PUT", "PATCH"}:
        if item.status != Application.Status.ACTIVE:
            raise ApiError(409, "conflict", "Изменять можно только активный план.")
        return _save_plan(request, item)
    return JsonResponse(serialize_application(item))


@api_endpoint(["POST"])
def application_cancel(request, pk):
    item = get_object_or_404(Application.objects.for_user(request.user).with_related(), pk=pk)
    item.cancel()
    return JsonResponse(serialize_application(item))


@api_endpoint(["POST"])
def application_complete(request, pk):
    item = get_object_or_404(Application.objects.for_user(request.user).with_related(), pk=pk)
    item.complete()
    return JsonResponse(serialize_application(item))


@api_endpoint(["GET", "POST", "PUT", "PATCH", "DELETE"], public=True)
def not_found(request, path):
    raise Http404
