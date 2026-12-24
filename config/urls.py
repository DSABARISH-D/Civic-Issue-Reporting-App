from django.urls import include, path
from django.views.decorators.cache import never_cache

from ai_engine.views import DuplicateCandidates, SuggestCategory, UrgencySuggestion
from issues import citizen_views
from issues.map_views import map_page
from issues.staff_views import queue_page

from .health import health

urlpatterns = [
    path("", citizen_views.home, name="home"),
    path("account/", citizen_views.account_page, name="account-page"),
    path("report/", citizen_views.report_page, name="report-page"),
    path("reports/", citizen_views.reports_page, name="reports-page"),
    path(
        "reports/<uuid:pk>/",
        citizen_views.report_detail_page,
        name="report-page-detail",
    ),
    path("notifications/", citizen_views.notifications_page, name="notifications-page"),
    path("help/", citizen_views.help_page, name="help-page"),
    path("privacy/", citizen_views.privacy_page, name="privacy-page"),
    path("map/", map_page, name="map"),
    path("offline/", citizen_views.offline_page, name="offline"),
    path("sw.js", citizen_views.service_worker, name="service-worker"),
    path("icons/<str:name>", citizen_views.app_icon, name="app-icon"),
    path("queue/", queue_page, name="queue"),
    path("api/v1/health/", never_cache(health), name="health"),
    path("api/v1/ai/classify/", SuggestCategory.as_view(), name="suggest-category"),
    path("api/v1/ai/duplicates/", DuplicateCandidates.as_view(), name="duplicate-candidates"),
    path("api/v1/ai/urgency/", UrgencySuggestion.as_view(), name="urgency-suggestion"),
    path("api/v1/", include("accounts.urls")),
    path("api/v1/", include("issues.urls")),
    path("api/v1/", include("notifications.urls")),
]

handler404 = "config.errors.not_found"
handler500 = "config.errors.server_error"
