from django.urls import path
from . import views

urlpatterns = [
    path("", views.application_list, name="application-list"),
    path("new/", views.application_form, name="application-create"),
    path("<int:pk>/", views.application_detail, name="application-detail"),
    path("<int:pk>/edit/", views.application_form, name="application-edit"),
    path("<int:pk>/cancel/", views.application_transition, {"action": "cancel"}, name="application-cancel"),
    path("<int:pk>/complete/", views.application_transition, {"action": "complete"}, name="application-complete"),
]
