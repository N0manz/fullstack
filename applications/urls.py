from django.urls import path
from . import views

urlpatterns = [
    path("", views.ApplicationListView.as_view(), name="application-list"),
    path("new/", views.ApplicationCreateView.as_view(), name="application-create"),
    path("statistics/", views.PlanStatisticsView.as_view(), name="plan-statistics"),
    path("<int:pk>/", views.ApplicationDetailView.as_view(), name="application-detail"),
    path("<int:pk>/edit/", views.ApplicationUpdateView.as_view(), name="application-edit"),
    path("<int:pk>/cancel/", views.application_transition, {"action": "cancel"}, name="application-cancel"),
    path("<int:pk>/complete/", views.application_transition, {"action": "complete"}, name="application-complete"),
]
