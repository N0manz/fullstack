from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("accounts/", include("accounts.urls")),
    path("", include("vacancies.urls")),
]
admin.site.site_header = "HH Radar · управление"
admin.site.site_title = "HH Radar"
