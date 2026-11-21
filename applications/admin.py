from django.contrib import admin, messages
from django.utils import timezone

from .models import Application


@admin.register(Application)
class ApplicationAdmin(admin.ModelAdmin):
    list_display = ("id", "vacancy", "user", "scheduled_for", "status")
    list_display_links = ("id", "vacancy")
    list_editable = ("status",)
    list_filter = ("status", "scheduled_for", "vacancy__directions")
    search_fields = ("vacancy__title", "vacancy__company", "user__email", "note")
    list_select_related = ("user", "vacancy")
    autocomplete_fields = ("user", "vacancy")
    readonly_fields = ("created_at", "updated_at")
    list_per_page = 25
    ordering = ("scheduled_for", "pk")
    date_hierarchy = "scheduled_for"
    actions = ("cancel_selected", "complete_selected")

    @admin.action(description="Отменить активные планы", permissions=["change"])
    def cancel_selected(self, request, queryset):
        count = queryset.active().update(status=Application.Status.CANCELLED, updated_at=timezone.now())
        self.message_user(request, f"Отменено планов: {count}.", messages.WARNING)

    @admin.action(description="Отметить активные планы выполненными", permissions=["change"])
    def complete_selected(self, request, queryset):
        count = queryset.active().update(status=Application.Status.COMPLETED, updated_at=timezone.now())
        self.message_user(request, f"Выполнено планов: {count}.", messages.SUCCESS)


class ApplicationInline(admin.TabularInline):
    model = Application
    extra = 0
    fields = ("user", "vacancy", "scheduled_for", "status", "note")
    readonly_fields = ("user", "vacancy", "scheduled_for", "status", "note")
    can_delete = False
    show_change_link = True

    def has_add_permission(self, request, obj=None):
        return False

    def get_queryset(self, request):
        return super().get_queryset(request).with_related()
