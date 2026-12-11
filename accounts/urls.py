from django.contrib.auth import views as auth_views
from django.urls import path, reverse_lazy
from .forms import LoginForm
from .views import RegisterView, RegistrationDoneView, profile

urlpatterns = [
    path("profile/", profile, name="profile"),
    path("login/", auth_views.LoginView.as_view(
        template_name="accounts/login.html", authentication_form=LoginForm,
        redirect_authenticated_user=True,
    ), name="login"),
    path("register/", RegisterView.as_view(), name="register"),
    path("register/done/", RegistrationDoneView.as_view(), name="registration-done"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("password/change/", auth_views.PasswordChangeView.as_view(
        template_name="accounts/password_form.html",
        extra_context={"title": "Смена пароля", "submit_label": "Сменить пароль"},
    ), name="password_change"),
    path("password/change/done/", auth_views.PasswordChangeDoneView.as_view(
        template_name="accounts/account_notice.html", extra_context={
            "title": "Пароль изменён", "description": "Для следующего входа используйте новый пароль.",
            "destination": reverse_lazy("profile"), "link_label": "Вернуться в профиль",
        },
    ), name="password_change_done"),
    path("password/reset/", auth_views.PasswordResetView.as_view(
        template_name="accounts/password_form.html", email_template_name="accounts/password_reset_email.txt",
        subject_template_name="accounts/password_reset_subject.txt", extra_context={
            "title": "Восстановление пароля", "submit_label": "Отправить ссылку",
            "description": "Введите email, который используете для входа.",
        },
    ), name="password_reset"),
    path("password/reset/done/", auth_views.PasswordResetDoneView.as_view(
        template_name="accounts/account_notice.html", extra_context={
            "title": "Проверьте почту",
            "description": "Если этот адрес связан с активным аккаунтом, на него отправлена ссылка.",
            "destination": reverse_lazy("login"), "link_label": "Вернуться ко входу",
        },
    ), name="password_reset_done"),
    path("password/reset/<uidb64>/<token>/", auth_views.PasswordResetConfirmView.as_view(
        template_name="accounts/password_form.html",
        extra_context={"submit_label": "Сохранить новый пароль", "reset_confirm": True},
    ), name="password_reset_confirm"),
    path("password/reset/complete/", auth_views.PasswordResetCompleteView.as_view(
        template_name="accounts/account_notice.html", extra_context={
            "title": "Новый пароль сохранён", "description": "Теперь можно войти с новым паролем.",
            "destination": reverse_lazy("login"), "link_label": "Войти",
        },
    ), name="password_reset_complete"),
]
