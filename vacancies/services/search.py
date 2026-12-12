"""Shared search rules for the server-rendered vacancy pages."""
import json
from datetime import datetime, time
from django.db.models import Q
from django.utils import timezone

from vacancies.models import Direction, Vacancy
from vacancies.skills import BACKEND, FRONTEND, MATRIX_FRONTEND
from .hh import DIRECTION_NAMES

VACANCY_SORTS = {
    "newest": ("-published_at", "external_id"), "oldest": ("published_at", "external_id"),
    "title": ("title", "external_id"), "company": ("company", "title", "external_id"),
}


def any_skill_query(skills):
    query = Q()
    for skill in skills:
        query |= Q(skills__icontains=json.dumps(skill))
    return query


def direction_choices():
    # Keep the original parser catalogue available even before the first sync.
    return list((DIRECTION_NAMES | dict(Direction.objects.values_list("slug", "name"))).items())


def filter_vacancies(values, queryset=None, user=None):
    queryset = Vacancy.objects.all() if queryset is None else queryset
    if values.get("q"):
        query = values["q"]
        queryset = queryset.filter(
            Q(title__icontains=query) | Q(company__icontains=query) | Q(skills__icontains=query)
        )
    if values.get("direction"):
        queryset = queryset.filter(directions__slug=values["direction"])
    if values.get("company"):
        queryset = queryset.filter(company_key=values["company"])
    if values.get("grade"):
        queryset = queryset.filter(grade=values["grade"])
    if values.get("city"):
        queryset = queryset.filter(city__icontains=values["city"])
    if values.get("date_from"):
        start = timezone.make_aware(datetime.combine(values["date_from"], time.min))
        queryset = queryset.filter(published_at__gte=start)
    if values.get("date_to"):
        end = timezone.make_aware(datetime.combine(values["date_to"], time.max))
        queryset = queryset.filter(published_at__lte=end)
    if values.get("skill"):
        # Quoted JSON string: an exact identifier, not a substring such as java in javascript.
        # JSONField contains is unavailable on SQLite; this works on SQLite and PostgreSQL.
        queryset = queryset.filter(skills__icontains=json.dumps(values["skill"]))
    for field, definitions in (("frontend", FRONTEND | MATRIX_FRONTEND), ("backend", BACKEND)):
        key = values.get(field)
        if key:
            queryset = queryset.filter(any_skill_query(definitions[key][1]))
            if key == "ts_js":
                framework_skills = set().union(*(value[1] for name, value in MATRIX_FRONTEND.items() if name != "ts_js"))
                queryset = queryset.exclude(any_skill_query(framework_skills))
    if values.get("available") and user is not None:
        active_ids = user.applications.active().values("vacancy_id")
        queryset = queryset.exclude(pk__in=active_ids)
    return queryset.distinct().order_by(*VACANCY_SORTS.get(values.get("sort"), VACANCY_SORTS["newest"]))
