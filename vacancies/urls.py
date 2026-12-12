from django.urls import path
from . import views
from . import analytics_views

urlpatterns = [
    path("", views.VacancyHomeView.as_view(), name="vacancy-list"),
    path("dashboard/", analytics_views.demand_dashboard, name="dashboard-demand"),
    path("dashboard/skills/", analytics_views.skills_dashboard, name="dashboard-skills"),
    path("dashboard/fullstack/", analytics_views.fullstack_dashboard, name="dashboard-fullstack"),
    path("sync/", views.sync_now, name="sync-vacancies"),
    path("vacancies/<slug:slug>/", views.VacancyDetailView.as_view(), name="vacancy-detail"),
]
