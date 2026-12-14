import pytest
from django.contrib.gis.geos import MultiPolygon, Point, Polygon
from django.core.management import call_command
from django.db import OperationalError
from django.test import Client

from departments.models import Landmark, Ward
from issues.models import Issue

pytestmark = pytest.mark.django_db
SEARCH = "/api/v1/locations/search/"
LOOKUP = "/api/v1/locations/lookup/"
NEARBY = "/api/v1/issues/nearby/"
CENTRE = {"latitude": 11.51, "longitude": 77.245}


def post(client, path, data):
    return client.post(path, data, content_type="application/json")


@pytest.fixture
def demo():
    call_command("seed_demo", map=True)


def test_map_seeding_is_optional_and_keeps_edits(demo):
    sample = Issue.objects.get(title="Cracked paving")
    sample.is_public = False
    sample.save()
    call_command("seed_demo", map=True)
    assert Landmark.objects.count() == 6
    assert Issue.objects.count() == 11
    assert Issue.objects.filter(is_public=True).count() == 7
    sample.refresh_from_db()
    assert not sample.is_public


def test_address_and_ward_lookup_use_only_landmarks(client, demo, caplog):
    place = {
        "name": "Town hall",
        "address": "4 Central Avenue",
        **CENTRE,
    }
    for query in ("Town HALL", "central avenue"):
        response = post(client, SEARCH, {"address": query})
        assert response.json() == [place]
        assert query not in caplog.text
    assert post(client, SEARCH, {"address": "Cracked paving"}).json() == []
    found = post(client, LOOKUP, CENTRE | {"longitude": 77.2452})
    assert found.json() == {
        "ward": "Demo Central",
        "landmark": place["name"],
        "address": place["address"],
    }
    assert "no-store" in found["Cache-Control"]
    assert "77.2452" not in caplog.text
    assert post(client, LOOKUP, CENTRE | {"longitude": 77.22}).json() == {
        "ward": "Demo Central",
        "landmark": None,
        "address": None,
    }
    assert post(client, LOOKUP, {"latitude": 0, "longitude": 0}).json() == {
        "ward": None,
        "landmark": None,
        "address": None,
    }


def test_shared_boundary_has_no_automatic_ward(client, demo):
    east = Polygon.from_bbox((77.27, 11.49, 77.30, 11.53))
    Ward.objects.create(
        code="east", name="East", boundary=MultiPolygon(east, srid=4326)
    )
    shared = post(client, LOOKUP, CENTRE | {"longitude": 77.27})
    assert shared.json()["ward"] is None


def test_map_uses_local_assets_and_protects_posts():
    client = Client(enforce_csrf_checks=True)
    response = client.get("/map/")
    assert response.status_code == 200
    assert "no-store" in response["Cache-Control"]
    assert b"/static/leaflet/leaflet.js" in response.content
    assert b"https://" not in response.content
    for path, data in ((SEARCH, {"address": "hall"}), (LOOKUP, CENTRE)):
        assert post(client, path, data).status_code == 403
        allowed = client.post(
            path,
            data,
            content_type="application/json",
            HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value,
        )
        assert allowed.status_code == 200


@pytest.mark.parametrize(
    ("path", "data"),
    [
        (SEARCH, {"address": " "}),
        (SEARCH, {"address": 123}),
        (LOOKUP, {"latitude": True, "longitude": 30}),
        (LOOKUP, {"latitude": "nan", "longitude": 0}),
        (LOOKUP, CENTRE | {"ward": "central"}),
        (NEARBY, {"latitude": 9}),
        (NEARBY, CENTRE | {"longitude": -181}),
        (NEARBY, CENTRE | {"latitude": 91}),
        (NEARBY, CENTRE | {"longitude": "inf"}),
        (NEARBY, CENTRE | {"radius_m": 0}),
        (NEARBY, CENTRE | {"radius_m": 5001}),
        (NEARBY, CENTRE | {"status": "invalid"}),
        (NEARBY, CENTRE | {"is_public": "false"}),
        (NEARBY, CENTRE | {"page_size": 101}),
    ],
)
def test_bad_map_input(client, path, data):
    response = client.get(path, data) if path == NEARBY else post(client, path, data)
    assert response.status_code == 400
    assert response.json()["code"] == "invalid_input"


def test_lookup_failure_is_generic(client, monkeypatch):
    def unavailable(*args, **kwargs):
        raise OperationalError("private connection error")

    monkeypatch.setattr(Landmark.objects, "filter", unavailable)
    for path, data in ((SEARCH, {"address": "market"}), (LOOKUP, CENTRE)):
        response = post(client, path, data)
        assert response.status_code == 503
        assert response.json()["code"] == "not_ready"
        assert b"private connection" not in response.content


def test_public_groups_exclude_private_data_even_for_owner(client, demo):
    issue = Issue.objects.get(title="Cracked paving")
    issue.address = "Private door number"
    issue.save()
    response = client.get(NEARBY, CENTRE)
    assert response.status_code == 200
    assert "no-store" in response["Cache-Control"]
    rows = response.json()["results"]
    assert sum(row["count"] for row in rows) == 8
    assert all(
        set(row) == {"latitude", "longitude", "category", "status", "count"}
        for row in rows
    )
    assert [row for row in rows if row["category"] == "road_damage"] == [
        {
            "latitude": 11.506,
            "longitude": 77.238,
            "category": "road_damage",
            "status": "submitted",
            "count": 2,
        }
    ]
    client.force_login(issue.reported_by)
    assert client.get(NEARBY, CENTRE).json() == response.json()
    Issue.objects.update(is_public=False)
    assert client.get(NEARBY, CENTRE).json()["results"] == []


def test_distance_is_measured_to_the_displayed_point(client, demo):
    params = {
        "category": "road_damage",
        "radius_m": 1,
        "latitude": 11.506,
        "longitude": 77.238,
    }
    assert client.get(NEARBY, params).json()["results"][0]["count"] == 2
    exact = params | {"latitude": 11.5061, "longitude": 77.2382}
    assert client.get(NEARBY, exact).json()["results"] == []
    issue = Issue.objects.get(title="Cracked paving")
    issue.location = Point(77.23899, 11.50699, srid=4326)
    issue.save()
    assert client.get(NEARBY, params).json()["results"][0]["count"] == 2


def test_filters_and_paging(client, demo):
    params = CENTRE | {"status": "under_review", "page_size": 2}
    first = client.get(NEARBY, params).json()
    assert first["count"] == 6
    assert first["next"] and len(first["results"]) == 2
    second = client.get(NEARBY, params | {"page": 2}).json()
    assert second["previous"]
    assert all(row not in first["results"] for row in second["results"])
    assert client.get(NEARBY, params | {"category": "road_damage"}).json()["count"] == 0
    assert client.get(NEARBY, CENTRE | {"radius_m": 100}).json()["count"] == 0
