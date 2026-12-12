from django.urls import path
from . import views

app_name = "api"
urlpatterns = [
    path("", views.docs, name="docs"),
    path("v1/", views.index, name="index"),
    path("v1/schema/", views.schema, name="schema"),
    path("v1/session/", views.session, name="session"),
    path("v1/vacancies/", views.vacancy_list, name="vacancy-list"),
    path("v1/vacancies/trend/", views.trend, name="vacancy-trend"),
    path("v1/vacancies/<str:pk>/", views.vacancy_detail, name="vacancy-detail"),
    path("v1/directions/", views.direction_list, name="direction-list"),
    path("v1/companies/", views.company_list, name="company-list"),
    path("v1/applications/", views.application_list, name="application-list"),
    path("v1/applications/<int:pk>/", views.application_detail, name="application-detail"),
    path("v1/applications/<int:pk>/cancel/", views.application_cancel, name="application-cancel"),
    path("v1/applications/<int:pk>/complete/", views.application_complete, name="application-complete"),
    path("<path:path>", views.not_found),
]
