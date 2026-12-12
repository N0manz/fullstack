"""Explicit public fields; passwords and other users' data never enter responses."""
from django.urls import reverse


def serialize_vacancy(item):
    return {
        "id": item.pk, "title": item.title, "company": item.company,
        "company_key": item.company_key, "hh_employer_id": item.hh_employer_id,
        "grade": item.grade, "city": item.city, "skills": item.skills,
        "directions": [{"slug": d.slug, "name": d.name} for d in item.directions.all()],
        "salary_from": item.salary_from, "salary_to": item.salary_to,
        "salary_currency": item.salary_currency, "salary_gross": item.salary_gross,
        "published_at": item.published_at, "source_url": item.url,
        "url": reverse("api:vacancy-detail", args=[item.pk]), "page_url": item.get_absolute_url(),
    }


def serialize_application(item):
    return {
        "id": item.pk, "vacancy": item.vacancy_id, "vacancy_title": item.vacancy.title,
        "company": item.vacancy.company, "scheduled_for": item.scheduled_for, "note": item.note,
        "status": item.status, "created_at": item.created_at, "updated_at": item.updated_at,
        "url": reverse("api:application-detail", args=[item.pk]), "page_url": item.get_absolute_url(),
    }
