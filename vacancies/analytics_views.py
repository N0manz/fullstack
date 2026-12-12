"""Thin GET controllers: validate filters, call analytics, render Django templates."""
from django.db.models import Count, Max, Min
from django.http import QueryDict
from django.shortcuts import render
from django.urls import reverse
from django.views.decorators.http import require_GET

from .analytics_forms import AnalyticsFilterForm, FullstackFilterForm, SkillsFilterForm
from .models import SyncRun, Vacancy
from .services.analytics import build_dashboard


def _dashboard(request, kind, form_class):
    parameters = request.GET.copy()
    if not parameters.get("period"):
        parameters["period"] = "week"
    form = form_class(parameters)
    valid = form.is_valid()
    values = form.cleaned_data if valid else {}
    data = build_dashboard(Vacancy.objects.all() if valid else Vacancy.objects.none(), values, kind)

    def link(route, **changes):
        query = parameters.copy()
        allowed = {"period", "grade", "city", "company"}
        if route == "dashboard-fullstack":
            allowed |= {"frontend", "backend"}
        else:
            allowed.add("direction")
            if kind == "fullstack":
                query["direction"] = "fullstack"
        if route == "dashboard-skills":
            allowed |= {"skill", "compare"}
        for key in list(query):
            if key not in allowed:
                query.pop(key, None)
        for key, value in changes.items():
            if value:
                query[key] = value
            else:
                query.pop(key, None)
        return f"{reverse(route)}?{query.urlencode()}"

    # Follow a table row to the selected skill, retaining the same population and time step.
    for row in data["skills"]:
        row["href"] = link("dashboard-skills", skill=row["key"])
    for row in data["companies"]:
        row["href"] = link(f"dashboard-{kind}", company=row["key"])
    for row in data["grades"]:
        row["href"] = link(f"dashboard-{kind}", grade=row["key"])
    for row in data["cities"]:
        row["href"] = link(f"dashboard-{kind}", city=row["label"])
    if kind == "demand":
        for row in data["directions"]:
            row["href"] = link("dashboard-demand", direction=row["key"])
    if kind == "fullstack":
        for row in data["frontend"]:
            row["href"] = link("dashboard-fullstack", frontend=row["key"])
        for row in data["backend"]:
            row["href"] = link("dashboard-fullstack", backend=row["key"])
        for row in data["matrix"]:
            for cell in row["cells"]:
                cell["href"] = link("dashboard-fullstack", frontend=cell["frontend"], backend=cell["backend"])
    vacancy_parameters = QueryDict(mutable=True)
    for key in ("period", "grade", "city", "direction", "company"):
        if values.get(key):
            vacancy_parameters[key] = values[key]
    if kind == "fullstack":
        vacancy_parameters["direction"] = "fullstack"
        for key in ("frontend", "backend"):
            if values.get(key):
                vacancy_parameters[key] = values[key]
    if kind == "skills":
        vacancy_parameters["skill"] = data["selected"]["key"]
    vacancy_parameters["date_from"] = data["start"].date().isoformat()
    vacancy_parameters["date_to"] = data["end"].astimezone(data["start"].tzinfo).date().isoformat()
    return render(request, f"analytics/{kind}.html", {
        "form": form, "data": data, "kind": kind, "valid_filters": valid,
        "source": Vacancy.objects.aggregate(count=Count("pk"), first=Min("published_at"), last=Max("published_at")),
        "last_sync": SyncRun.objects.first(),
        "selected_company": form.company_catalog.get(values.get("company")),
        "company_links": [{"key": c.key, "label": c.name, "href": link(f"dashboard-{kind}", company=c.key)}
                          for c in list(form.company_catalog.values())[:10] if c.vacancy_count],
        "vacancies_url": f"{reverse('vacancy-list')}?{vacancy_parameters.urlencode()}",
        "demand_url": link("dashboard-demand"), "skills_url": link("dashboard-skills"),
        "fullstack_url": link("dashboard-fullstack"),
    })


@require_GET
def demand_dashboard(request):
    return _dashboard(request, "demand", AnalyticsFilterForm)


@require_GET
def skills_dashboard(request):
    return _dashboard(request, "skills", SkillsFilterForm)


@require_GET
def fullstack_dashboard(request):
    return _dashboard(request, "fullstack", FullstackFilterForm)
