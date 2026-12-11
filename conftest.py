from datetime import timedelta
from itertools import count

import pytest
from django.utils import timezone


@pytest.fixture
def account_password():
    return "study-account!742"


@pytest.fixture
def owner(django_user_model, db, account_password):
    return django_user_model.objects.create_user("owner@example.test", account_password, first_name="Анна")


@pytest.fixture
def other_user(django_user_model, db, account_password):
    return django_user_model.objects.create_user("other@example.test", account_password, first_name="Олег")


@pytest.fixture
def vacancy_factory(db):
    from vacancies.models import Vacancy

    ids = count(100000)

    def create(**fields):
        external_id = str(next(ids))
        defaults = {
            "external_id": external_id, "title": f"Инженер {external_id}", "company": "Учебная команда",
            "grade": Vacancy.Grade.MIDDLE, "city": "Москва", "published_at": timezone.now() - timedelta(days=1),
            "url": f"https://hh.ru/vacancy/{external_id}",
        }
        return Vacancy.objects.create(**(defaults | fields))

    return create


@pytest.fixture
def vacancy(vacancy_factory):
    return vacancy_factory()


@pytest.fixture
def plan_factory(vacancy_factory):
    from applications.models import Application

    def create(user, vacancy=None, **fields):
        defaults = {"scheduled_for": timezone.localdate() + timedelta(days=1)}
        job = vacancy if vacancy is not None else vacancy_factory()
        return Application.objects.create(user=user, vacancy=job, **(defaults | fields))

    return create


@pytest.fixture
def plan(owner, vacancy, plan_factory):
    return plan_factory(owner, vacancy)
