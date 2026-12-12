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
DATABASES["default"]["OPTIONS"]["sslmode"] = "verify-full"
SECURE_SSL_REDIRECT = True
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_HSTS_SECONDS = 3600
