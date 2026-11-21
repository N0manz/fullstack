from django.contrib.auth import login
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods
from django.db import IntegrityError, transaction

from .forms import ProfileForm, RegisterForm
from .models import Profile
from django.contrib.auth.decorators import login_required
from django.contrib import messages


@require_http_methods(["GET", "POST"])
def register(request):
    if request.user.is_authenticated:
        return redirect("vacancy-list")
    form = RegisterForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        login(request, user)
        return redirect("vacancy-list")
    return render(request, "accounts/register.html", {"form": form})


@login_required
@require_http_methods(["GET", "POST"])
def profile(request):
    instance = Profile.objects.filter(user=request.user).first() or Profile(user=request.user)
    old_name = instance.avatar.name
    form = ProfileForm(request.POST if request.method == "POST" else None, request.FILES or None, instance=instance)
    if request.method == "POST" and form.is_valid():
        try:
            with transaction.atomic():
                saved = form.save()
                if old_name and old_name != saved.avatar.name:
                    transaction.on_commit(lambda: saved.avatar.storage.delete(old_name))
        except IntegrityError:
            form.add_error(None, "Профиль изменился в другом запросе. Обновите страницу и повторите попытку.")
        else:
            messages.success(request, "Профиль сохранён.")
            return redirect("profile")
    return render(request, "accounts/profile.html", {"form": form, "profile": instance})
