from django.contrib import admin
from .models import Direction, SyncRun, Vacancy
from django.db.models import Count, Q
from django.db import models
from applications.admin import ApplicationInline


class HasPlansFilter(admin.SimpleListFilter):
    title = "активные планы откликов"
    parameter_name = "has_plans"

    def lookups(self, request, model_admin):
        return (("yes", "Есть"), ("no", "Нет"))

    def queryset(self, request, queryset):
        if self.value() == "yes":
            return queryset.filter(active_plans__gt=0)
        if self.value() == "no":
            return queryset.filter(active_plans=0)
        return queryset


@admin.register(Vacancy)
class VacancyAdmin(admin.ModelAdmin):
    formfield_overrides = {models.URLField: {"assume_scheme": "https"}}
    list_display = ("title", "company", "company_key", "grade", "city", "published_at", "plans_count")
    list_filter = ("company_key", "directions", "grade", HasPlansFilter)
    search_fields = ("title", "company", "hh_employer_id", "external_id")
    readonly_fields = ("first_seen_at", "fetched_at", "salary_span", "company_key")
    prepopulated_fields = {"slug": ("title",)}
    list_per_page = 25
    ordering = ("-published_at", "external_id")
    inlines = (ApplicationInline,)
    filter_horizontal = ("directions",)
    date_hierarchy = "published_at"

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(active_plans=Count(
            "applications", filter=Q(applications__status="active"), distinct=True))

    @admin.display(description="Активные планы", ordering="active_plans")
    def plans_count(self, obj):
        return obj.active_plans


@admin.register(SyncRun)
class SyncRunAdmin(admin.ModelAdmin):
    list_display = ("started_at", "status", "fetched_count", "created_count", "initiated_by")
    readonly_fields = tuple(field.name for field in SyncRun._meta.fields)
    list_select_related = ("initiated_by",)
    list_filter = ("status",)
    search_fields = ("initiated_by__email", "error")

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


admin.site.register(Direction)
