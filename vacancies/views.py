from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST
from django.views.generic import DetailView, TemplateView

from core.mixins import DataMixin
from .forms import CompanySyncForm, VacancyFilterForm
from .models import SyncRun, Vacancy
from .services.sync import SyncAlreadyRunning, sync_vacancies
from .services.trends import vacancy_trend
from .services.search import filter_vacancies
from .skills import BACKEND, FRONTEND, MATRIX_FRONTEND


class VacancyHomeView(DataMixin, TemplateView):
    template_name = "vacancies/list.html"
    title_page = "IT-вакансии"
    http_method_names = ["get"]

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        request = self.request
        parameters = request.GET.copy()
        if not request.user.is_authenticated:
            parameters.pop("available", None)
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
        paginator = Paginator(queryset.prefetch_related("directions"), self.paginate_by)
        page = paginator.get_page(request.GET.get("page"))
        parameters.pop("page", None)
        return self.get_mixin_context(context, **{
            "form": form, "page_obj": page, "trend": trend,
            "page_query": parameters.urlencode(), "last_sync": SyncRun.objects.first(),
            "has_filters": any(parameters.get(k) for k in (
                "q", "direction", "company", "grade", "city", "skill", "available", "frontend", "backend",
                "date_from", "date_to",
            )),
            "stack_labels": [definitions[key][0] for key, definitions in (
                (form.cleaned_data.get("frontend"), FRONTEND | MATRIX_FRONTEND),
                (form.cleaned_data.get("backend"), BACKEND),
            ) if key in definitions],
            "has_vacancies": Vacancy.objects.exists(),
            "selected_company": form.company_catalog.get(form.cleaned_data.get("company")),
            "sort_label": dict(form.fields["sort"].choices).get(parameters.get("sort"), "Сначала новые"),
        })


class VacancyDetailView(DataMixin, DetailView):
    queryset = Vacancy.objects.prefetch_related("directions")
    template_name = "vacancies/detail.html"
    context_object_name = "vacancy"
    http_method_names = ["get"]

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        active_plan = user.applications.active().filter(vacancy=self.object).first() if user.is_authenticated else None
        return self.get_mixin_context(context, title=self.object.title, active_plan=active_plan)


@login_required
@require_POST
def sync_now(request):
    if not request.user.is_staff:
        raise PermissionDenied
    form = CompanySyncForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Неизвестная компания для сбора.")
        return redirect("vacancy-list")
    company = form.cleaned_data["company"]
    next_url = form.cleaned_data["next"]
    if not url_has_allowed_host_and_scheme(next_url, {request.get_host()}, require_https=request.is_secure()):
        next_url = reverse("vacancy-list")
    try:
        run = sync_vacancies(user=request.user, **({"companies": [company], "max_pages": 1} if company else {}))
    except SyncAlreadyRunning as exc:
        messages.info(request, str(exc))
    else:
        if run.status == SyncRun.Status.FAILED:
            messages.error(request, "Не удалось собрать вакансии с hh.ru. Сохранённые данные доступны. Подробности — в истории сбора.")
        elif run.status == SyncRun.Status.PARTIAL:
            messages.warning(request, f"Сбор выполнен частично: сохранено {run.fetched_count} вакансий, новых — {run.created_count}.")
        else:
            messages.success(request, f"Данные обновлены: получено {run.fetched_count} вакансий, новых — {run.created_count}.")
    return redirect(next_url)
