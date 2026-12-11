from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db import IntegrityError, transaction
from django.shortcuts import redirect, render
from django.urls import reverse_lazy
from django.views.decorators.http import require_http_methods
from django.views.generic import CreateView, TemplateView

from .forms import ProfileEditForm, RegisterForm
from .models import Profile, User


class RegisterView(CreateView):
    form_class = RegisterForm
    template_name = "accounts/register.html"
    success_url = reverse_lazy("registration-done")
    http_method_names = ["get", "post"]

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            return redirect("vacancy-list")
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        try:
            with transaction.atomic():
                response = super().form_valid(form)
        except IntegrityError:
            if not User.objects.filter(email__iexact=form.cleaned_data["email"]).exists():
                raise
            form.add_error("email", "Этот email уже зарегистрирован.")
            return self.form_invalid(form)
        login(self.request, self.object)
        return response


class RegistrationDoneView(LoginRequiredMixin, TemplateView):
    template_name = "accounts/registration_done.html"


@login_required
@require_http_methods(["GET", "POST"])
def profile(request):
    instance = Profile.objects.filter(user=request.user).first() or Profile(user=request.user)
    old_name = instance.avatar.name
    form = ProfileEditForm(
        request.POST if request.method == "POST" else None, request.FILES or None,
        instance=instance, initial={"first_name": request.user.first_name},
    )
    if request.method == "POST" and form.is_valid():
        try:
            with transaction.atomic():
                saved = form.save()
                if "first_name" in request.POST and "first_name" in form.changed_data:
                    request.user.first_name = form.cleaned_data["first_name"]
                    request.user.save(update_fields=["first_name"])
                if old_name and old_name != saved.avatar.name:
                    transaction.on_commit(lambda: saved.avatar.storage.delete(old_name))
        except IntegrityError:
            form.add_error(None, "Профиль изменился в другом запросе. Обновите страницу и повторите попытку.")
        else:
            messages.success(request, "Профиль сохранён.")
            return redirect("profile")
    return render(request, "accounts/profile.html", {"form": form, "profile": instance})
