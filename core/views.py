from django.contrib.admin.views.decorators import staff_member_required
from django.shortcuts import render

from vacancies.services.statistics import data_summary


@staff_member_required
def data_report(request):
    return render(request, "vacancies/data_report.html", data_summary())
