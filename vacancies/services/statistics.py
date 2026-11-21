from django.db.models import Avg, Count, Max, Min, Sum

from applications.models import Application
from vacancies.models import Direction, Vacancy


def data_summary():
    return {
        "directions": Direction.objects.annotate(total=Count("vacancies", distinct=True)).order_by("-total", "name"),
        "salaries": Vacancy.objects.exclude(salary_from__isnull=True).order_by().values("salary_currency").annotate(
            count=Count("pk"), average=Avg("salary_from"), minimum=Min("salary_from"),
            maximum=Max("salary_from"), total=Sum("salary_from"),
        ).order_by("salary_currency"),
        "applications": Application.objects.all().statistics(),
        "companies": Application.objects.active().order_by().values("vacancy__company").annotate(
            total=Count("pk")).filter(total__gt=0).order_by("-total", "vacancy__company")[:10],
    }
