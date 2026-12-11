from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.forms import AdminUserCreationForm, UserChangeForm
from .models import Profile, User
from .forms import ProfileForm
from applications.admin import ApplicationInline
from django.utils.html import format_html


class ProfileInline(admin.StackedInline):
    model = Profile
    form = ProfileForm
    extra = 0
    max_num = 1


class AdminProfileForm(ProfileForm):
    class Meta(ProfileForm.Meta):
        fields = ("user", "contact_email", "avatar", "bio")


class AdminCreateForm(AdminUserCreationForm):
    class Meta(AdminUserCreationForm.Meta):
        model = User
        fields = ("email",)


class AdminChangeForm(UserChangeForm):
    class Meta(UserChangeForm.Meta):
        model = User
        fields = "__all__"


@admin.register(User)
class AccountAdmin(UserAdmin):
    add_form = AdminCreateForm
    form = AdminChangeForm
    ordering = ("email",)
    list_display = ("email", "first_name", "is_staff", "is_active")
    search_fields = ("email", "first_name")
    inlines = (ProfileInline, ApplicationInline)

    def get_inlines(self, request, obj=None):
        return self.inlines if obj is not None else ()
    fieldsets = (
        (None, {"fields": ("email", "password")}),
        ("Личные данные", {"fields": ("first_name", "last_name")}),
        ("Доступ", {"fields": ("is_active", "is_staff", "is_superuser", "groups", "user_permissions")}),
        ("Даты", {"fields": ("last_login", "date_joined")}),
    )
    add_fieldsets = ((None, {"classes": ("wide",), "fields": (
        "email", "password1", "password2", "usable_password",
    )}),)


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    form = AdminProfileForm
    list_display = ("user", "avatar_preview", "updated_at")
    list_select_related = ("user",)
    search_fields = ("user__email", "user__first_name")
    readonly_fields = ("avatar_preview", "created_at", "updated_at")

    @admin.display(description="Изображение")
    def avatar_preview(self, obj):
        if obj.avatar:
            return format_html('<img src="{}" alt="Изображение профиля" width="64" height="64" style="object-fit:cover">', obj.avatar.url)
        return "Не загружено"
