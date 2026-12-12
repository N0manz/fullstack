from django.contrib.admin.views.decorators import staff_member_required
from django.shortcuts import render
from django.db import DatabaseError, connection
from django.http import JsonResponse
from django.views.decorators.http import require_GET

from vacancies.services.statistics import data_summary


@staff_member_required
def data_report(request):
    return render(request, "vacancies/data_report.html", data_summary())


@require_GET
def health(request):
    """Readiness probe without accounts, counters or database error details."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except DatabaseError:
        response = JsonResponse({"status": "unavailable"}, status=503)
    else:
        response = JsonResponse({"status": "ok"})
    response["Cache-Control"] = "no-store"
    return response
