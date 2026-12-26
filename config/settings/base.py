import os
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from django.core.exceptions import ImproperlyConfigured


def required(name):
    value = os.getenv(name, "").strip()
    if not value:
        raise ImproperlyConfigured(f"Set {name} before starting CivicConnect.")
    return value


SECRET_KEY = required("DJANGO_SECRET_KEY")
DEBUG = False
ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.gis",
    "django.contrib.staticfiles",
    "leaflet",
    "rest_framework",
    "accounts",
    "departments",
    "issues",
    "notifications",
    "ai_engine",
    "audit",
]

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": ["django.template.context_processors.request"]
        },
    }
]
STATIC_URL = "/static/"
STATIC_ROOT = Path(__file__).resolve().parents[2] / "staticfiles"
# WhiteNoise serves collected static files from the app process itself, so
# the free Render tier needs no separate static host or persistent disk.
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"
    },
}
LEAFLET_CONFIG = {"TILES": []}

MIDDLEWARE = [
    "django.middleware.gzip.GZipMiddleware",
    "config.middleware.request_log",
    "config.middleware.security_headers",
    "config.middleware.static_cache_headers",
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

def _database_config():
    """Neon/Render provide one DATABASE_URL; local dev uses POSTGRES_* vars."""
    url = os.getenv("DATABASE_URL", "").strip()
    if url:
        parsed = urlparse(url)
        if parsed.scheme not in ("postgres", "postgresql"):
            raise ImproperlyConfigured("DATABASE_URL must be a postgres:// URL.")
        query = {k: v[0] for k, v in parse_qs(parsed.query).items()}
        options = {"connect_timeout": 10}
        if query.get("sslmode"):
            options["sslmode"] = query["sslmode"]
        return {
            "NAME": unquote(parsed.path.lstrip("/")),
            "USER": unquote(parsed.username or ""),
            "PASSWORD": unquote(parsed.password or ""),
            "HOST": parsed.hostname or "",
            "PORT": str(parsed.port or 5432),
            "OPTIONS": options,
        }
    return {
        "NAME": os.getenv("POSTGRES_DB", "civicconnect"),
        "USER": os.getenv("POSTGRES_USER", "civicconnect"),
        "PASSWORD": required("POSTGRES_PASSWORD"),
        "HOST": os.getenv("POSTGRES_HOST", "127.0.0.1"),
        "PORT": os.getenv("POSTGRES_PORT", "5432"),
        "OPTIONS": {"connect_timeout": 3},
    }


DATABASES = {
    "default": {
        "ENGINE": "django.contrib.gis.db.backends.postgis",
        **_database_config(),
        # Reuse connections across requests (Neon/Render free tiers have
        # small connection budgets); health-check before reuse so a
        # dropped idle connection never fails a request.
        "CONN_MAX_AGE": int(os.getenv("POSTGRES_CONN_MAX_AGE", "60")),
        "CONN_HEALTH_CHECKS": True,
    }
}

# Only public reference data is cached (issues/reference.py). The local
# memory cache is per-process and needs no extra service on free tiers;
# never put account, ticket or notification data in it.
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "TIMEOUT": 300,
        "OPTIONS": {"MAX_ENTRIES": 500},
    }
}

AUTH_USER_MODEL = "accounts.User"
ALLOW_ADMIN_CLOSURE = False
CIVIC_CATEGORY_MODEL = os.getenv("CIVIC_CATEGORY_MODEL", "").strip()
PASSWORD_RESET_TIMEOUT = 30 * 60
SIGNUP_TIMEOUT = 60 * 60
CSRF_FAILURE_VIEW = "config.errors.csrf_failure"
# Explicit cookie/header policy (Django defaults, stated so they cannot
# silently drift): HttpOnly session, Lax SameSite, same-origin referrer,
# framing only by our own map picker.
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_AGE = 12 * 60 * 60
CSRF_COOKIE_SAMESITE = "Lax"
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "SAMEORIGIN"
# Only enable behind a trusted reverse proxy (e.g. Render) that sets
# X-Forwarded-For/Proto itself; otherwise clients could spoof them.
CIVIC_TRUST_PROXY = os.getenv("CIVIC_TRUST_PROXY") == "1"
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 10},
    },
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
# Request-size ceilings. Report photos are separately capped at 3 x 5 MiB
# and re-encoded (issues/photos.py); these bound everything else so a
# huge or field-stuffed body is rejected before it is parsed.
DATA_UPLOAD_MAX_MEMORY_SIZE = 1024 * 1024
DATA_UPLOAD_MAX_NUMBER_FIELDS = 50
DATA_UPLOAD_MAX_NUMBER_FILES = 4
FILE_UPLOAD_MAX_MEMORY_SIZE = 5 * 1024 * 1024

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.SessionAuthentication"
    ],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "EXCEPTION_HANDLER": "config.errors.api_exception",
}

LANGUAGE_CODE = "en"
LANGUAGES = [("en", "English"), ("ta", "Tamil")]
TIME_ZONE = "Asia/Kolkata"
USE_TZ = True
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Report photos are read through an authorised view. Never serve this directory.
MEDIA_ROOT = Path(
    os.getenv("CIVIC_PRIVATE_MEDIA") or Path(__file__).resolve().parents[2] / "media"
)
FILE_UPLOAD_PERMISSIONS = 0o600
FILE_UPLOAD_DIRECTORY_PERMISSIONS = 0o700

EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
DEFAULT_FROM_EMAIL = (
    os.getenv("CIVIC_FROM_EMAIL", "").strip() or "accounts@example.test"
)

# Email notifications use a durable database outbox (see
# docs/notifications.md). They stay off until a provider is configured:
# the free Render tier blocks outbound SMTP, so delivery goes through an
# HTTPS email API instead. Setting CIVIC_EMAIL_API_URL switches every
# outgoing message (including account codes) to that API backend.
CIVIC_EMAIL_API_URL = os.getenv("CIVIC_EMAIL_API_URL", "").strip()
CIVIC_EMAIL_API_KEY = os.getenv("CIVIC_EMAIL_API_KEY", "").strip()
if CIVIC_EMAIL_API_URL:
    EMAIL_BACKEND = "notifications.email_api.ApiEmailBackend"
NOTIFICATION_EMAIL_ENABLED = os.getenv("CIVIC_EMAIL_NOTIFICATIONS") == "1"
NOTIFICATION_MAX_ATTEMPTS = max(
    1, int(os.getenv("CIVIC_NOTIFICATION_MAX_ATTEMPTS", "5"))
)
NOTIFICATION_RETRY_BASE_SECONDS = max(
    1, int(os.getenv("CIVIC_NOTIFICATION_RETRY_BASE_SECONDS", "60"))
)
CIVIC_SITE_URL = os.getenv("CIVIC_SITE_URL", "").strip().rstrip("/")

# The request middleware logs route names instead of raw URLs and query strings.
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {
        "console": {"class": "logging.StreamHandler"},
        "null": {"class": "logging.NullHandler"},
    },
    "loggers": {
        "civicconnect": {"handlers": ["console"], "level": "INFO", "propagate": False},
        "django.request": {"handlers": ["null"], "propagate": False},
        "django.server": {"handlers": ["null"], "propagate": False},
        # Set CIVIC_DB_LOG_LEVEL=DEBUG locally to see every SQL query;
        # slow requests are always logged by the request middleware.
        "django.db.backends": {
            "handlers": ["console"],
            "level": os.getenv("CIVIC_DB_LOG_LEVEL", "WARNING"),
            "propagate": False,
        },
    },
}
