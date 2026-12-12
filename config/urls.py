from django.contrib import admin
from django.urls import include, path
from django.conf import settings
from django.conf.urls.static import static
from core.views import data_report, health

urlpatterns = [
    path("health/", health, name="health"),
    path("api/", include("api.urls")),
    path("data-report/", data_report, name="data-report"),
    path("admin/", admin.site.urls),
    path("accounts/", include("accounts.urls")),
    path("applications/", include("applications.urls")),
    path("", include("vacancies.urls")),
]
admin.site.site_header = "HH Radar · управление"
admin.site.site_title = "HH Radar"
admin.site.index_title = "Вакансии, пользователи и планы откликов"

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
if settings.ENABLE_DEBUG_TOOLBAR:
    from debug_toolbar.toolbar import debug_toolbar_urls
    urlpatterns += debug_toolbar_urls()
