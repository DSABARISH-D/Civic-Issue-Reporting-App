# CivicConnect production image: Django + PostGIS client + GDAL.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    DJANGO_SETTINGS_MODULE=config.settings.production

# GDAL/GEOS/PROJ are required by django.contrib.gis at import time.
RUN apt-get update && apt-get install -y --no-install-recommends \
        gdal-bin libgdal-dev libgeos-dev libproj-dev \
        postgresql-client curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .
# collectstatic needs a secret key but no database; use a throwaway value
# that is never used at runtime (real key comes from the environment).

RUN DJANGO_SECRET_KEY=build-only-not-a-real-secret-key-0123456789abcdef0123456789 \
    DJANGO_ALLOWED_HOSTS=localhost POSTGRES_PASSWORD=build-only \
    python manage.py collectstatic --noinput

RUN useradd --create-home --uid 10001 civic \
    && mkdir -p /app/media && chown -R civic:civic /app
USER civic

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
    CMD curl -fsS "http://127.0.0.1:${PORT:-8000}/api/v1/health/" || exit 1

# Migrations run on boot (free tier has no release phase); they are
# idempotent. PORT is provided by Render; 8000 locally.
CMD ["sh", "-c", "python manage.py migrate --noinput && exec gunicorn config.wsgi:application --bind 0.0.0.0:${PORT:-8000} --workers 2 --threads 4 --timeout 120"]
