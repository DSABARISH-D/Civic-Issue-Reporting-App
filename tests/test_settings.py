from runpy import run_module
from secrets import token_urlsafe

import pytest
from django.core.exceptions import ImproperlyConfigured

from config.settings import base


@pytest.fixture
def production(monkeypatch):
    monkeypatch.setattr(base, "SECRET_KEY", token_urlsafe(64))
    monkeypatch.setenv("DJANGO_ALLOWED_HOSTS", "civic.example.test")
    return "config.settings.production"


def test_production_requires_secure_connections(production):
    config = run_module(production)
    assert config["DEBUG"] is False
    assert config["ALLOWED_HOSTS"] == ["civic.example.test"]
    assert config["SECURE_SSL_REDIRECT"] and config["SESSION_COOKIE_SECURE"]
    assert config["CSRF_COOKIE_SECURE"]
    assert config["DATABASES"]["default"]["OPTIONS"]["sslmode"] == "verify-full"
    assert "sslmode" not in base.DATABASES["default"]["OPTIONS"]


def test_production_keeps_mail_in_memory(production, monkeypatch):
    monkeypatch.setenv("CIVIC_LOCAL_MAIL", "1")
    config = run_module(production)
    assert config["EMAIL_BACKEND"] == "django.core.mail.backends.locmem.EmailBackend"
    assert "EMAIL_FILE_PATH" not in config


@pytest.mark.parametrize("hosts", ["", " , ", "localhost,*"])
def test_production_needs_explicit_hosts(production, monkeypatch, hosts):
    monkeypatch.setenv("DJANGO_ALLOWED_HOSTS", hosts)
    with pytest.raises(ImproperlyConfigured, match="DJANGO_ALLOWED_HOSTS"):
        run_module(production)


def test_production_rejects_short_key(production, monkeypatch):
    monkeypatch.setattr(base, "SECRET_KEY", "too short")
    with pytest.raises(ImproperlyConfigured, match="DJANGO_SECRET_KEY"):
        run_module(production)
