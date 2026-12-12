import pytest
from django.urls import resolve, reverse

from applications.models import Application


@pytest.mark.parametrize(("name", "kwargs", "path"), [
    ("application-list", {}, "/applications/"),
    ("application-detail", {"pk": 42}, "/applications/42/"),
    ("application-edit", {"pk": 42}, "/applications/42/edit/"),
    ("application-create", {}, "/applications/new/"),
])
def test_named_plan_routes(name, kwargs, path):
    assert reverse(name, kwargs=kwargs) == path
    assert resolve(path).url_name == name


def test_guests_see_jobs_but_need_login_for_plans(client, plan):
    assert client.get(reverse("vacancy-list")).status_code == 200
    assert client.get(plan.vacancy.get_absolute_url()).status_code == 200
    for url in (reverse("application-list"), reverse("application-create"), plan.get_absolute_url()):
        response = client.get(url)
        assert response.status_code == 302
        assert response.url == f"{reverse('login')}?next={url}"


def test_list_context_and_detail_are_scoped_to_owner(client, owner, other_user, plan, plan_factory):
    second = plan_factory(owner)
    foreign = plan_factory(other_user)
    client.force_login(owner)
    response = client.get(reverse("application-list"))
    assert response.status_code == 200
    assert {row["id"] for row in response.context["applications"]} == {plan.pk, second.pk}
    response = client.get(plan.get_absolute_url())
    assert response.status_code == 200
    assert response.context["application"] == plan
    assert plan.vacancy.title in response.text
    assert client.get(foreign.get_absolute_url()).status_code == 404
    assert client.get(reverse("application-detail", args=[max(plan.pk, second.pk, foreign.pk) + 1])).status_code == 404


def test_foreign_edit_and_cancel_leave_plan_intact(client, other_user, plan):
    client.force_login(other_user)
    assert client.post(reverse("application-edit", args=[plan.pk]), {"note": "чужая правка"}).status_code == 404
    assert client.post(reverse("application-cancel", args=[plan.pk])).status_code == 404
    original_note = plan.note
    plan.refresh_from_db()
    assert plan.note == original_note
    assert plan.status == Application.Status.ACTIVE


@pytest.mark.parametrize("status", ["active", "cancelled", "completed"])
def test_cancel_is_post_only_and_has_no_effect_on_closed_plans(client, owner, plan_factory, status):
    item = plan_factory(owner, status=status)
    client.force_login(owner)
    url = reverse("application-cancel", args=[item.pk])
    assert client.get(url).status_code == 405
    item.refresh_from_db()
    assert item.status == status
    assert client.post(url).status_code == 302
    item.refresh_from_db()
    assert item.status == ("cancelled" if status == "active" else status)
