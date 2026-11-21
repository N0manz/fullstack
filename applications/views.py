from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import DatabaseError, IntegrityError
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_POST, require_http_methods

from .forms import APPLICATION_SORTS, ApplicationFilterForm, ApplicationForm
from .models import Application
from .services import save_application_form


@login_required
@require_GET
def application_list(request):
    params = request.GET.copy()
    if not params.get("sort"):
        params["sort"] = "date"
    form = ApplicationFilterForm(params)
    own = Application.objects.for_user(request.user)
    queryset = own
    if form.is_valid():
        values = form.cleaned_data
        if values["date"]:
            queryset = queryset.for_date(values["date"])
        if values["status"]:
            queryset = getattr(queryset, values["status"])()
        if values["q"]:
            query = values["q"]
            queryset = queryset.filter(Q(vacancy__title__icontains=query) | Q(vacancy__company__icontains=query)
                                       | Q(note__icontains=query))
        queryset = queryset.order_by(*APPLICATION_SORTS[values["sort"] or "date"])
    else:
        queryset = queryset.none()
    page = Paginator(queryset.for_cards(), 12).get_page(request.GET.get("page"))
    params.pop("page", None)
    return render(request, "applications/list.html", {
        "form": form, "page_obj": page, "page_query": params.urlencode(), "stats": own.statistics(),
    })


@login_required
@require_GET
def application_detail(request, pk):
    application = get_object_or_404(Application.objects.for_user(request.user).with_related(), pk=pk)
    return render(request, "applications/detail.html", {"application": application})


@login_required
@require_http_methods(["GET", "POST"])
def application_form(request, pk=None):
    instance = get_object_or_404(Application.objects.for_user(request.user), pk=pk) if pk is not None else None
    if instance and instance.status != Application.Status.ACTIVE:
        messages.info(request, "Завершённые и отменённые планы доступны только для просмотра.")
        return redirect(instance)
    initial = {"vacancy": request.GET["vacancy"]} if instance is None and request.GET.get("vacancy") else {}
    form = ApplicationForm(request.POST if request.method == "POST" else None,
                           user=request.user, instance=instance, initial=initial)
    if request.method == "POST" and form.is_valid():
        try:
            application = save_application_form(form)
        except IntegrityError:
            form.add_error(None, "У вас уже есть активный план отклика на эту вакансию.")
        except ValidationError as exc:
            form.add_error(None, "; ".join(exc.messages))
        except DatabaseError:
            form.add_error(None, "Не удалось сохранить план. Повторите попытку позже.")
        else:
            messages.success(request, "План отклика сохранён.")
            return redirect(application)
    return render(request, "applications/form.html", {"form": form, "application": instance})


@login_required
@require_POST
def application_transition(request, pk, action):
    application = get_object_or_404(Application.objects.for_user(request.user), pk=pk)
    if action == "cancel":
        changed = application.cancel()
        text = "План отклика отменён. Запись сохранена в истории."
    else:
        changed = application.complete()
        text = "Отклик отмечен выполненным."
    messages.success(request, text) if changed else messages.info(request, "Статус уже изменён.")
    return redirect(application)
