from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.core.exceptions import ValidationError
from django.db import DatabaseError, IntegrityError
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect
from django.utils.decorators import method_decorator
from django.utils.functional import cached_property
from django.views.decorators.http import require_POST
from django.views.generic import CreateView, DetailView, ListView, TemplateView, UpdateView

from core.mixins import DataMixin
from .forms import APPLICATION_SORTS, ApplicationFilterForm, ApplicationForm
from .models import Application
from .services import save_application_form


class OwnApplicationMixin:
    model = Application

    def get_queryset(self):
        return super().get_queryset().for_user(self.request.user)


class ApplicationListView(DataMixin, LoginRequiredMixin, OwnApplicationMixin, ListView):
    template_name = "applications/list.html"
    context_object_name = "applications"
    title_page = "Мои отклики"
    extra_context = {"empty_message": "Планов по этим условиям нет"}
    http_method_names = ["get"]
    allow_empty = True

    @cached_property
    def filter_form(self):
        params = self.request.GET.copy()
        if not params.get("sort"):
            params["sort"] = "date"
        return ApplicationFilterForm(params)

    def get_queryset(self):
        queryset = super().get_queryset()
        if not self.filter_form.is_valid():
            return queryset.none().for_cards()

        values = self.filter_form.cleaned_data
        if values["date"]:
            queryset = queryset.for_date(values["date"])
        if values["status"]:
            queryset = getattr(queryset, values["status"])()
        if values["q"]:
            query = values["q"]
            queryset = queryset.filter(Q(vacancy__title__icontains=query) | Q(vacancy__company__icontains=query)
                                       | Q(note__icontains=query))
        return queryset.order_by(*APPLICATION_SORTS[values["sort"] or "date"]).for_cards()

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        # context["demo_message"] = "Проверка контекста"
        page = context["page_obj"]
        return self.get_mixin_context(
            context, form=self.filter_form, stats=super().get_queryset().statistics(),
            page_numbers=page.paginator.get_elided_page_range(page.number) if page else (),
        )


class ApplicationDetailView(DataMixin, LoginRequiredMixin, OwnApplicationMixin, DetailView):
    template_name = "applications/detail.html"
    context_object_name = "application"
    http_method_names = ["get"]

    def get_queryset(self):
        return super().get_queryset().with_related()

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        return self.get_mixin_context(context, title=f"План отклика № {self.object.pk}")


class ApplicationFormMixin:
    model = Application
    form_class = ApplicationForm
    template_name = "applications/form.html"
    context_object_name = "application"
    http_method_names = ["get", "post"]

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["user"] = self.request.user
        return kwargs

    def form_valid(self, form):
        try:
            self.object = save_application_form(form)
        except IntegrityError:
            form.add_error(None, "У вас уже есть активный план отклика на эту вакансию.")
        except ValidationError as exc:
            form.add_error(None, "; ".join(exc.messages))
        except DatabaseError:
            form.add_error(None, "Не удалось сохранить план. Повторите попытку позже.")
        else:
            messages.success(self.request, "План отклика сохранён.")
            return redirect(self.get_success_url())
        return self.form_invalid(form)


class ApplicationCreateView(DataMixin, LoginRequiredMixin, ApplicationFormMixin, CreateView):
    title_page = "Новый план"

    def get_initial(self):
        initial = super().get_initial()
        if vacancy := self.request.GET.get("vacancy"):
            initial["vacancy"] = vacancy
        return initial


class ApplicationUpdateView(DataMixin, OwnApplicationMixin, ApplicationFormMixin, UpdateView):
    title_page = "Редактирование плана"

    @method_decorator(login_required)
    def dispatch(self, request, *args, **kwargs):
        if request.method.lower() in self.http_method_names:
            self.object = self.get_object()
            if self.object.status != Application.Status.ACTIVE:
                messages.info(request, "Завершённые и отменённые планы доступны только для просмотра.")
                return redirect(self.object)
        return super().dispatch(request, *args, **kwargs)

    def get_object(self, queryset=None):
        if queryset is None and hasattr(self, "object"):
            return self.object
        return super().get_object(queryset)


class PlanStatisticsView(DataMixin, LoginRequiredMixin, PermissionRequiredMixin, TemplateView):
    permission_required = "applications.view_plan_statistics"
    template_name = "applications/statistics.html"
    title_page = "Сводка по планам"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["stats"] = Application.objects.statistics()
        return context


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
