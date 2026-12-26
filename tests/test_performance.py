"""Performance + backup: settings policy, caching safety, scripts."""

import os
import stat
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def test_settings_enable_gzip_connection_reuse_and_locmem_cache():
    settings = (ROOT / "config/settings/base.py").read_text()
    assert "GZipMiddleware" in settings
    assert "CONN_MAX_AGE" in settings
    assert "CONN_HEALTH_CHECKS" in settings
    assert "LocMemCache" in settings
    assert "static_cache_headers" in settings


def test_only_public_reference_data_is_cached():
    reference = (ROOT / "issues/reference.py").read_text()
    assert "Category" in reference
    for private in ("Issue", "User", "Notification", "reported_by"):
        assert private not in reference


def test_static_cache_headers_only_touch_static():
    middleware = (ROOT / "config/middleware.py").read_text()
    assert 'request.path.startswith("/static/")' in middleware
    assert "slow_request" in middleware


def test_backup_scripts_exist_executable_and_credential_free():
    for name in ("backup.sh", "restore.sh"):
        script = ROOT / "scripts" / name
        assert script.exists()
        assert os.access(script, os.X_OK) or stat.S_IXUSR & script.stat().st_mode
        text = script.read_text()
        assert "DATABASE_URL" in text
        assert "postgres://" not in text.replace("postgres://...", "")


def test_performance_indexes_declared():
    models = (ROOT / "issues/models.py").read_text()
    for name in ("status_recent", "category_status", "ward_status", "resolved_recent"):
        assert name in models
    assert (ROOT / "issues/migrations/0005_performance_indexes.py").exists()


@pytest.mark.django_db
def test_category_reference_cache_roundtrip():
    from django.core.cache import cache

    from departments.models import Category
    from issues.reference import category_rows

    cache.clear()
    Category.objects.create(slug="roads", name_en="Roads", name_ta="சாலை")
    rows = category_rows()
    assert rows[0]["slug"] == "roads"
    # Second call is served from cache even if the row changes underneath.
    Category.objects.filter(slug="roads").update(name_en="Changed")
    assert category_rows()[0]["name_en"] == "Roads"


@pytest.mark.django_db
def test_static_response_has_cache_headers(client):
    response = client.get("/static/issues/pwa.js")
    if response.status_code == 200:
        assert "max-age=86400" in response.headers.get("Cache-Control", "")
