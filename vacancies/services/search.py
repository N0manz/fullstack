"""Shared search rules for server-rendered pages and the REST API."""
from django.db.models import Q

from vacancies.models import Direction, Vacancy
from .hh import DIRECTION_NAMES

VACANCY_SORTS = {
    "newest": ("-published_at", "external_id"), "oldest": ("published_at", "external_id"),
    "title": ("title", "external_id"), "company": ("company", "title", "external_id"),
}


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
    if values.get("grade"):
        queryset = queryset.filter(grade=values["grade"])
    if values.get("city"):
        queryset = queryset.filter(city__icontains=values["city"])
    if values.get("available") and user is not None:
        active_ids = user.applications.active().values("vacancy_id")
        queryset = queryset.exclude(pk__in=active_ids)
    return queryset.distinct().order_by(*VACANCY_SORTS.get(values.get("sort"), VACANCY_SORTS["newest"]))
