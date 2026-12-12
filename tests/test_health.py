from unittest.mock import patch
from uuid import UUID

import pytest
from django.db import OperationalError, ProgrammingError, connection
from django.urls import reverse

from config.health import health


@pytest.mark.django_db
def test_health_checks_real_postgis(client):
    with connection.cursor() as cursor:
        cursor.execute("SELECT ST_SRID(ST_SetSRID(ST_MakePoint(77.2, 11.5), 4326))")
        assert cursor.fetchone() == (4326,)

    url = reverse("health")
    assert url == "/api/v1/health/"
    response = client.get(url)
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert "no-store" in response["Cache-Control"]
    assert UUID(response["X-Request-ID"]).version == 4


@pytest.mark.parametrize("error", [OperationalError, ProgrammingError])
def test_health_hides_connection_errors(client, error, caplog):
    with patch("config.health.connection.cursor", side_effect=error("private-detail")):
        response = client.get("/api/v1/health/?token=private-query")

    assert response.status_code == 503
    assert response.json() == {
        "code": "not_ready",
        "message": "Service temporarily unavailable.",
        "fields": {},
    }
    assert "no-store" in response["Cache-Control"]
    logs = caplog.text
    assert response["X-Request-ID"] in logs
    assert "code=not_ready" in logs
    assert "private-detail" not in logs
    assert "private-query" not in logs


def test_health_rejects_writes_without_querying_database(client):
    response = client.post("/api/v1/health/")
    assert response.status_code == 405
    assert response.json()["code"] == "method_not_allowed"
    assert "GET" in response["Allow"]


def test_unknown_route_returns_json(client, settings):
    settings.DEBUG = False
    response = client.get("/api/v1/unknown/")
    assert response.status_code == 404
    assert response.json()["code"] == "not_found"


def test_unexpected_error_keeps_debug_info_private(client, settings):
    settings.DEBUG = False
    client.raise_request_exception = False
    with patch.object(health.cls, "get", side_effect=RuntimeError("private-detail")):
        response = client.get("/api/v1/health/")

    assert response.status_code == 500
    assert response.json()["code"] == "server_error"
    assert b"private-detail" not in response.content


@pytest.mark.django_db
def test_health_fails_when_postgis_functions_are_unavailable(client):
    # Hide extension functions just for this transaction.
    with connection.cursor() as cursor:
        cursor.execute("SET LOCAL search_path = pg_catalog")
    response = client.get("/api/v1/health/")
    assert response.status_code == 503
    assert response.json()["code"] == "not_ready"


def test_validation_errors_preserve_field_names():
    from rest_framework.exceptions import ValidationError

    from config.errors import api_exception

    response = api_exception(ValidationError({"detail": ["Enter a value."]}), {})
    assert response.status_code == 400
    assert response.data["code"] == "invalid_input"
    assert response.data["fields"] == {"detail": ["Enter a value."]}
