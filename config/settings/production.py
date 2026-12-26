import os
from copy import deepcopy

from django.core.exceptions import ImproperlyConfigured

from . import base
from .base import *  # noqa: F403
from .base import SECRET_KEY, required

if len(SECRET_KEY) < 50 or SECRET_KEY.startswith("django-insecure-"):
    raise ImproperlyConfigured("Generate a new DJANGO_SECRET_KEY for production.")

ALLOWED_HOSTS = [
    host.strip() for host in required("DJANGO_ALLOWED_HOSTS").split(",") if host.strip()
]
if not ALLOWED_HOSTS or "*" in ALLOWED_HOSTS:
    raise ImproperlyConfigured("Specify explicit hosts in DJANGO_ALLOWED_HOSTS.")

DATABASES = deepcopy(base.DATABASES)
# Respect an explicit sslmode from DATABASE_URL (Neon sends sslmode=require);
# otherwise demand full verification for the POSTGRES_* configuration.
DATABASES["default"]["OPTIONS"].setdefault("sslmode", "verify-full")
SECURE_SSL_REDIRECT = True
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_HSTS_SECONDS = 365 * 24 * 60 * 60
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
# No preload: the final domain is not settled yet and preload is hard to undo.
SECURE_HSTS_PRELOAD = False
if os.getenv("CIVIC_TRUST_PROXY") == "1":
    # Render terminates TLS and forwards the original scheme; without this
    # SECURE_SSL_REDIRECT would loop. Only safe behind that trusted proxy.
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
CSRF_TRUSTED_ORIGINS = [
    origin.strip()
    for origin in os.getenv("DJANGO_CSRF_TRUSTED_ORIGINS", "").split(",")
    if origin.strip()
]
