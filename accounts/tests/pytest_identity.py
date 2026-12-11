from datetime import datetime, timedelta
from email import policy
from email.parser import BytesParser
import re
from unittest.mock import patch
from urllib.parse import urlsplit

from django.contrib.auth.models import Group, Permission
from django.urls import reverse

from accounts.forms import RegisterForm
from accounts.models import Profile


def test_model_hash_and_registration_form(owner, account_password):
    assert str(owner) == owner.email
    assert owner.password != account_password
    assert owner.check_password(account_password)
    values = {"first_name": "Ирина", "password1": account_password, "password2": account_password}
    assert RegisterForm(values | {"email": "new@example.test"}).is_valid()
    duplicate = RegisterForm(values | {"email": owner.email.upper()})
    assert not duplicate.is_valid()
    assert "email" in duplicate.errors


def test_profile_updates_contact_data_without_changing_login(client, owner, other_user):
    client.force_login(owner)
    response = client.post(reverse("profile"), {
        "first_name": "Новое имя", "contact_email": "contact@example.test", "bio": "О себе",
        "user": other_user.pk, "email": "wrong@example.test", "is_staff": True,
    })
    assert response.status_code == 302
    owner.refresh_from_db()
    assert owner.first_name == "Новое имя"
    assert owner.email == "owner@example.test"
    assert not owner.is_staff
    assert Profile.objects.get(user=owner).contact_email == "contact@example.test"
    assert not Profile.objects.filter(user=other_user).exists()


def test_password_change_checks_old_password_and_keeps_session(client, owner, account_password):
    url = reverse("password_change")
    assert client.get(url).status_code == 302
    client.force_login(owner)
    new_password = "new-study-password!381"
    data = {"new_password1": new_password, "new_password2": new_password}
    response = client.post(url, data | {"old_password": "wrong-password"})
    assert "old_password" in response.context["form"].errors
    assert owner.check_password(account_password)
    response = client.post(url, data | {"old_password": account_password})
    assert response.url == reverse("password_change_done")
    owner.refresh_from_db()
    assert owner.check_password(new_password)
    assert not owner.check_password(account_password)
    assert client.get(reverse("profile")).status_code == 200


def test_password_reset_uses_local_mail_and_a_single_use_expiring_link(client, owner, settings, tmp_path):
    settings.EMAIL_BACKEND = "django.core.mail.backends.filebased.EmailBackend"
    settings.EMAIL_FILE_PATH = tmp_path
    reset_url = reverse("password_reset")
    unknown = client.post(reset_url, {"email": "unknown@example.test"})
    assert unknown.url == reverse("password_reset_done")
    assert not list(tmp_path.iterdir())
    with patch("django.contrib.auth.tokens.PasswordResetTokenGenerator._now", return_value=datetime(2026, 1, 1)):
        known = client.post(reset_url, {"email": owner.email})
        assert known.url == unknown.url
        message_path, = tmp_path.iterdir()
        message = BytesParser(policy=policy.default).parsebytes(message_path.read_bytes())
        assert message["To"] == owner.email
        reset_link = re.search(r"https?://\S+", message.get_body().get_content()).group()
        path = urlsplit(reset_link).path
        response = client.get(path)
        assert response.status_code == 302
        confirm_path = response.url
        assert "/set-password/" in confirm_path
        assert client.get(confirm_path).context["validlink"]
        new_password = "reset-study-password!612"
        response = client.post(confirm_path, {"new_password1": new_password, "new_password2": new_password})
        assert response.url == reverse("password_reset_complete")
        owner.refresh_from_db()
        assert owner.check_password(new_password)
        assert not client.get(path).context["validlink"]

        settings.EMAIL_FILE_PATH = tmp_path / "second"
        assert client.post(reset_url, {"email": owner.email}).status_code == 302
        newer, = settings.EMAIL_FILE_PATH.iterdir()
        message = BytesParser(policy=policy.default).parsebytes(newer.read_bytes())
        links = re.findall(r"https?://\S+", message.get_body().get_content())
        fresh_path = urlsplit(links[-1]).path
        assert fresh_path != path
    expired_time = datetime(2026, 1, 1) + timedelta(seconds=settings.PASSWORD_RESET_TIMEOUT + 1)
    with patch("django.contrib.auth.tokens.PasswordResetTokenGenerator._now", return_value=expired_time):
        assert not client.get(fresh_path).context["validlink"]


def test_group_and_direct_permission_only_grant_statistics(client, owner, other_user, plan_factory):
    foreign_plan = plan_factory(other_user)
    group = Group.objects.get(name="Менеджеры планов отклика")
    permission = Permission.objects.get(content_type__app_label="applications", codename="view_plan_statistics")
    key = "applications.view_plan_statistics"
    url = reverse("plan-statistics")
    assert client.get(url).status_code == 302
    client.force_login(owner)
    assert client.get(url).status_code == 403
    assert "Сводка по планам" not in client.get(reverse("profile")).text

    owner.groups.add(group)
    assert client.get(url).status_code == 200
    assert "Сводка по планам" in client.get(reverse("profile")).text
    assert client.get(foreign_plan.get_absolute_url()).status_code == 404
    owner.groups.remove(group)
    assert client.get(url).status_code == 403

    owner.user_permissions.add(permission)
    assert type(owner).objects.get(pk=owner.pk).has_perm(key)
    assert client.get(url).status_code == 200
    owner.user_permissions.remove(permission)
    assert not type(owner).objects.get(pk=owner.pk).has_perm(key)
    assert client.get(url).status_code == 403
