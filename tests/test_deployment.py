"""Deployment configuration: DATABASE_URL, Docker, Render, CI."""

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _settings_probe(env):
    code = (
        "import django, os;"
        "os.environ.setdefault('DJANGO_SETTINGS_MODULE','config.settings.base');"
        "from django.conf import settings;"
        "db=settings.DATABASES['default'];"
        "print(db['HOST'], db['NAME'], db['OPTIONS'].get('sslmode','-'))"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        timeout=60,
        env={**os.environ, **env},
        cwd=ROOT,
    )
    assert result.returncode == 0, result.stderr
    return result.stdout.strip()


def test_database_url_is_parsed_for_neon():
    out = _settings_probe(
        {
            "DJANGO_SECRET_KEY": "x" * 60,
            "DATABASE_URL": "postgresql://u:p@ep-x.neon.tech/civic?sslmode=require",
        }
    )
    assert out == "ep-x.neon.tech civic require"


def test_postgres_vars_still_work_without_database_url():
    out = _settings_probe(
        {
            "DJANGO_SECRET_KEY": "x" * 60,
            "DATABASE_URL": "",
            "POSTGRES_PASSWORD": "local",
            "POSTGRES_HOST": "db.local",
        }
    )
    assert out.startswith("db.local civicconnect")


def test_dockerfile_is_production_shaped():
    dockerfile = (ROOT / "Dockerfile").read_text()
    assert "gunicorn" in dockerfile
    assert "collectstatic" in dockerfile
    assert "USER civic" in dockerfile  # non-root
    assert "gdal" in dockerfile.lower()
    assert (ROOT / ".dockerignore").exists()


def test_render_blueprint_keeps_secrets_out_of_git():
    render = (ROOT / "render.yaml").read_text()
    assert "plan: free" in render
    assert "healthCheckPath: /api/v1/health/" in render
    assert "CIVIC_TRUST_PROXY" in render
    assert "sync: false" in render  # DATABASE_URL set in dashboard only
    assert "postgresql://" not in render


def test_ci_runs_full_suite_with_postgis():
    ci = (ROOT / ".github/workflows/ci.yml").read_text()
    assert "postgis/postgis" in ci
    assert "ruff check" in ci
    assert "pytest" in ci
    assert "docker build" in ci
