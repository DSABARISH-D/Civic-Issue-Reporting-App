from django.urls import include, path
from django.views.decorators.cache import never_cache

from issues.map_views import map_page
from issues.staff_views import queue_page

from .health import health

urlpatterns = [
    path("map/", map_page, name="map"),
    path("queue/", queue_page, name="queue"),
    path("api/v1/health/", never_cache(health), name="health"),
    path("api/v1/", include("accounts.urls")),
    path("api/v1/", include("issues.urls")),
]

handler404 = "config.errors.not_found"
handler500 = "config.errors.server_error"
