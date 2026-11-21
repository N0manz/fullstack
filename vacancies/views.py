from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_POST

from .forms import VacancyFilterForm
from .models import SyncRun, Vacancy
from .services.sync import SyncAlreadyRunning, sync_vacancies
from .services.trends import vacancy_trend
from .services.search import filter_vacancies


@login_required
@require_GET
def vacancy_list(request):
    parameters = request.GET.copy()
    if not parameters.get("period"):
        parameters["period"] = "week"
    if not parameters.get("sort"):
        parameters["sort"] = "newest"
    form = VacancyFilterForm(parameters)
    queryset = Vacancy.objects.all()
    if form.is_valid():
        values = form.cleaned_data
        queryset = filter_vacancies(values, queryset, user=request.user)
        period = values["period"] or "week"
    else:
        queryset = queryset.none()
        period = "week"
    queryset = queryset.distinct()
    trend = vacancy_trend(queryset, period)
    page = Paginator(queryset.prefetch_related("directions"), 12).get_page(request.GET.get("page"))
    parameters.pop("page", None)
    return render(request, "vacancies/list.html", {
        "form": form, "page_obj": page, "trend": trend,
        "page_query": parameters.urlencode(), "last_sync": SyncRun.objects.first(),
        "has_filters": any(request.GET.get(k) for k in ("q", "direction", "grade", "city", "available")),
        "has_vacancies": Vacancy.objects.exists(),
        "sort_label": dict(form.fields["sort"].choices).get(parameters.get("sort"), "Сначала новые"),
    })


@login_required
@require_GET
def vacancy_detail(request, slug):
    vacancy = get_object_or_404(Vacancy.objects.prefetch_related("directions"), slug=slug)
    active_plan = request.user.applications.active().filter(vacancy=vacancy).first()
    return render(request, "vacancies/detail.html", {"vacancy": vacancy, "active_plan": active_plan})


@login_required
@require_POST
def sync_now(request):
    if not request.user.is_staff:
        raise PermissionDenied
    try:
        run = sync_vacancies(user=request.user)
    except SyncAlreadyRunning as exc:
        messages.info(request, str(exc))
    else:
        if run.status == SyncRun.Status.FAILED:
            messages.error(request, "Не удалось собрать вакансии с hh.ru. Сохранённые данные доступны. Подробности — в истории сбора.")
        elif run.status == SyncRun.Status.PARTIAL:
            messages.warning(request, f"Сбор выполнен частично: сохранено {run.fetched_count} вакансий, новых — {run.created_count}.")
        else:
            messages.success(request, f"Данные обновлены: получено {run.fetched_count} вакансий, новых — {run.created_count}.")
    return redirect("vacancy-list")
