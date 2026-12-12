from django.urls import path
from django.views.decorators.cache import never_cache

from .health import health

urlpatterns = [
    path("api/v1/health/", never_cache(health), name="health"),
]

handler404 = "config.errors.not_found"
handler500 = "config.errors.server_error"
