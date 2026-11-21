from django.contrib import admin
from .models import Direction, SyncRun, Vacancy


@admin.register(Vacancy)
class VacancyAdmin(admin.ModelAdmin):
    list_display = ("title", "company", "grade", "city", "published_at")
    list_filter = ("directions", "grade")
    search_fields = ("title", "company", "external_id")
    readonly_fields = ("first_seen_at", "fetched_at")
    filter_horizontal = ("directions",)
    date_hierarchy = "published_at"


@admin.register(SyncRun)
class SyncRunAdmin(admin.ModelAdmin):
    list_display = ("started_at", "status", "fetched_count", "created_count", "initiated_by")
    readonly_fields = tuple(field.name for field in SyncRun._meta.fields)

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


admin.site.register(Direction)
