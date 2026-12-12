from datetime import timedelta

import pytest

from applications.forms import ApplicationForm
from applications.models import Application


def test_vacancy_and_plan_relationships(owner, vacancy, plan):
    assert str(vacancy) == vacancy.title
    assert owner.applications.get() == plan
    assert vacancy.applications.get() == plan
    assert str(plan) == f"{owner} · {vacancy.title} · {plan.scheduled_for:%d.%m.%Y}"


@pytest.mark.parametrize("status", ["active", "cancelled", "completed"])
def test_plan_querysets_by_status_and_date(owner, other_user, plan_factory, status):
    saved = {value: plan_factory(owner, status=value) for value in ("active", "cancelled", "completed")}
    plan_factory(other_user, status=status)
    own = Application.objects.for_user(owner)
    filtered = getattr(own, status)()
    assert list(filtered) == [saved[status]]
    assert list(filtered.for_date(saved[status].scheduled_for)) == [saved[status]]
    assert not filtered.for_date(saved[status].scheduled_for + timedelta(days=1)).exists()


@pytest.mark.parametrize("case", ["past", "duplicate", "cancelled", "completed", "edit"])
def test_plan_form_applies_business_rules(owner, plan, case):
    data = {"vacancy": plan.vacancy_id, "scheduled_for": plan.scheduled_for.isoformat(), "note": "Пример"}
    instance = None
    if case == "past":
        data["scheduled_for"] = (plan.scheduled_for - timedelta(days=2)).isoformat()
    elif case == "cancelled":
        plan.cancel()
    elif case == "completed":
        plan.complete()
    elif case == "edit":
        instance = plan

    form = ApplicationForm(data, user=owner, instance=instance)
    if case in {"past", "duplicate"}:
        assert not form.is_valid()
        expected_field = "scheduled_for" if case == "past" else "__all__"
        assert expected_field in form.errors
    else:
        assert form.is_valid(), form.errors
