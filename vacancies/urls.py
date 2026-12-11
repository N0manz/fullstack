from django.urls import path
from . import views

urlpatterns = [
    path("", views.VacancyHomeView.as_view(), name="vacancy-list"),
    path("sync/", views.sync_now, name="sync-vacancies"),
    path("vacancies/<slug:slug>/", views.VacancyDetailView.as_view(), name="vacancy-detail"),
]
