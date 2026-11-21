from django.urls import path
from . import views

urlpatterns = [
    path("", views.vacancy_list, name="vacancy-list"),
    path("sync/", views.sync_now, name="sync-vacancies"),
]
