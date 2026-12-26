"""Day 7 security pass: headers, rate limits, upload caps, privacy."""

from pathlib import Path
from runpy import run_module
from secrets import token_urlsafe

import pytest

from config.middleware import security_headers
from config.settings import base

ROOT = Path(__file__).resolve().parent.parent


class FakeResponse(dict):
    def setdefault(self, key, value):
        return super().setdefault(key, value)


def test_security_headers_are_strict_and_same_origin():
    response = security_headers(lambda request: FakeResponse())(object())
    csp = response["Content-Security-Policy"]
    assert "default-src 'self'" in csp
    assert "object-src 'none'" in csp
    assert "frame-ancestors 'self'" in csp  # map picker iframe still works
    assert "unsafe-inline" not in csp and "unsafe-eval" not in csp
    assert "geolocation=(self)" in response["Permissions-Policy"]
    assert "camera=()" in response["Permissions-Policy"]
    assert response["X-Content-Type-Options"] == "nosniff"
    assert response["Cross-Origin-Opener-Policy"] == "same-origin"


def test_cookie_and_upload_policy_in_base_settings():
    assert base.SESSION_COOKIE_HTTPONLY is True
    assert base.SESSION_COOKIE_SAMESITE == "Lax"
    assert base.SECURE_REFERRER_POLICY == "same-origin"
    assert base.DATA_UPLOAD_MAX_NUMBER_FIELDS == 50
    assert base.DATA_UPLOAD_MAX_NUMBER_FILES == 4
    validators = {v["NAME"].rsplit(".", 1)[-1]: v for v in base.AUTH_PASSWORD_VALIDATORS}
    assert validators["MinimumLengthValidator"]["OPTIONS"]["min_length"] == 10
    # Proxy headers are never trusted unless explicitly enabled.
    assert base.CIVIC_TRUST_PROXY is False


def test_production_hsts_and_proxy_header(monkeypatch):
    monkeypatch.setattr(base, "SECRET_KEY", token_urlsafe(64))
    monkeypatch.setenv("DJANGO_ALLOWED_HOSTS", "civic.example.test")
    monkeypatch.delenv("CIVIC_TRUST_PROXY", raising=False)
    config = run_module("config.settings.production")
    assert config["SECURE_HSTS_SECONDS"] == 365 * 24 * 60 * 60
    assert config["SECURE_HSTS_INCLUDE_SUBDOMAINS"] is True
    assert "SECURE_PROXY_SSL_HEADER" not in config
    monkeypatch.setenv("CIVIC_TRUST_PROXY", "1")
    config = run_module("config.settings.production")
    assert config["SECURE_PROXY_SSL_HEADER"] == ("HTTP_X_FORWARDED_PROTO", "https")


def test_rate_limits_wired_on_sensitive_endpoints():
    views = (ROOT / "issues/views.py").read_text()
    assert 'check_limit(request, 10, identity=f"user:{request.user.pk}")' in views
    assert 'response["Cache-Control"] = "private, no-store"' in views
    map_views = (ROOT / "issues/map_views.py").read_text()
    assert map_views.count("check_limit(request,") == 3
    limits = (ROOT / "accounts/limits.py").read_text()
    assert "CIVIC_TRUST_PROXY" in limits and "HTTP_X_FORWARDED_FOR" in limits


@pytest.mark.django_db
def test_report_submission_is_rate_limited(client):
    from accounts.models import User

    citizen = User.objects.create_user("resident@example.test")
    client.force_login(citizen)
    statuses = [
        client.post(
            "/api/v1/issues/",
            data={},
            content_type="application/json",
            HTTP_IDEMPOTENCY_KEY="00000000-0000-4000-8000-000000000001",
        ).status_code
        for _ in range(11)
    ]
    assert statuses[-1] == 429


@pytest.mark.django_db
def test_public_map_lookup_is_rate_limited(client):
    statuses = [
        client.post(
            "/api/v1/locations/lookup/",
            data={"latitude": 13.08, "longitude": 80.27},
            content_type="application/json",
        ).status_code
        for _ in range(61)
    ]
    assert statuses[-1] == 429
