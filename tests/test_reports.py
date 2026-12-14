from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import pytest
from django.contrib.gis.geos import MultiPolygon, Polygon
from django.db import connections
from django.test import Client
from django.urls import reverse

from accounts.models import User
from departments.models import Category, Ward
from issues.models import Issue, Status, StatusHistory
from notifications.models import Channel, Notification

pytestmark = pytest.mark.django_db


@pytest.fixture
def resident():
    return User.objects.create_user("resident@example.test")


@pytest.fixture
def draft():
    category = Category.objects.create(
        slug="road_damage", name_en="Road damage", name_ta="சாலை சேதம்"
    )
    return {
        "category": category.slug,
        "title": "Pothole near the bus stop",
        "description": "The left lane has a deep pothole.",
        "latitude": 11.5052,
        "longitude": 77.2383,
    }


@pytest.fixture
def signed_in(client, resident):
    client.force_login(resident)
    return client


def submit(client, draft, key=None):
    return client.post(
        "/api/v1/issues/",
        draft,
        content_type="application/json",
        HTTP_IDEMPOTENCY_KEY=str(key or uuid4()),
    )


def test_categories_are_public_and_bilingual(client, draft):
    response = client.get("/api/v1/categories/")
    assert response.status_code == 200
    assert response.json()["results"] == [
        {"slug": draft["category"], "name_en": "Road damage", "name_ta": "சாலை சேதம்"}
    ]


def test_submission_and_private_tracking(signed_in, resident, draft, caplog):
    key = uuid4()
    fields = draft | {"address": "Demo crossing", "accuracy_m": 4.5}
    response = submit(signed_in, fields, key)
    assert response.status_code == 201
    assert "no-store" in response["Cache-Control"]
    issue = Issue.objects.get()
    receipt = response.json()
    assert receipt["id"] == str(issue.pk)
    assert receipt["ticket_number"] == issue.ticket_number
    assert receipt["status"] == "submitted" and receipt["version"] == 1
    assert receipt["priority"] == "medium"
    assert issue.reported_by == resident and issue.submission_key == key
    assert not issue.is_public and issue.department is None
    assert issue.location.coords == (fields["longitude"], fields["latitude"])
    assert issue.location.srid == 4326
    assert response["Location"] == f"/api/v1/issues/{issue.pk}/"

    event = issue.history.get()
    assert event.actor == resident and event.created_at == issue.created_at
    assert event.version == 1 and event.previous_status is None
    assert event.status == Status.SUBMITTED
    notice = Notification.objects.get()
    assert notice.event == event and notice.recipient == resident
    assert notice.channel == Channel.IN_APP and notice.state == "pending"

    detail = signed_in.get(response["Location"])
    assert "no-store" in detail["Cache-Control"]
    assert detail.json().items() >= fields.items()
    assert detail.json()["images"] == []
    assert detail.json()["ward"] is None
    assert not {"request_hash", "submission_key", "reported_by"} & detail.json().keys()
    history = signed_in.get(response["Location"] + "history/").json()["results"]
    assert history == [
        {
            "version": 1,
            "previous_status": None,
            "status": "submitted",
            "created_at": detail.json()["created_at"],
            "public_note": "",
        }
    ]
    for value in (
        str(key),
        fields["title"],
        str(fields["latitude"]),
        fields["address"],
    ):
        assert value not in caplog.text


def test_retries_return_original_receipt_after_status_changes(signed_in, draft):
    key = uuid4()
    original = submit(signed_in, draft, key)
    Issue.objects.update(status=Status.UNDER_REVIEW, version=2, priority="high")
    normalised = draft | {
        "title": "  " + draft["title"],
        "latitude": "11.505200",
        "address": "",
    }
    replay = submit(signed_in, normalised, key)
    assert replay.status_code == 200
    assert replay.json() == original.json()
    assert replay["Location"] == original["Location"]
    assert signed_in.get(replay["Location"]).json()["status"] == "under_review"
    conflict = submit(signed_in, draft | {"longitude": 77.9}, key)
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "submission_conflict"
    assert (
        Issue.objects.count()
        == StatusHistory.objects.count()
        == Notification.objects.count()
        == 1
    )


def test_a_second_citizen_has_independent_tickets_and_no_access(signed_in, draft):
    key = uuid4()
    first = submit(signed_in, draft, key)
    Issue.objects.update(is_public=True)
    other = Client()
    other.force_login(User.objects.create_user("other@example.test"))
    assert other.get(first["Location"]).status_code == 404
    assert other.get(first["Location"] + "history/").status_code == 404
    duplicate = submit(other, draft, key)
    assert duplicate.status_code == 201
    number = first.json()["ticket_number"]
    assert duplicate.json()["ticket_number"] != number
    url = reverse("my-reports")
    assert other.get(url, {"ticket_number": number}).json()["count"] == 0
    mine = signed_in.get(url).json()
    assert mine["count"] == 1 and mine["results"][0]["ticket_number"] == number


def test_my_reports_are_paginated_newest_first(signed_in, draft):
    first = submit(signed_in, draft).json()
    second = submit(signed_in, draft).json()
    url = reverse("my-reports")
    result = signed_in.get(url, {"page_size": 1}).json()
    assert result["count"] == 2 and result["next"] and not result["previous"]
    assert [row["id"] for row in result["results"]] == [second["id"]]
    matches = signed_in.get(url, {"ticket_number": first["ticket_number"]}).json()
    assert matches["count"] == 1 and matches["results"][0]["id"] == first["id"]


def test_registration_and_csrf_are_required(resident, draft):
    browser = Client(enforce_csrf_checks=True)
    assert submit(browser, draft).status_code == 403
    assert browser.get(reverse("my-reports")).status_code == 403
    browser.force_login(resident)
    assert submit(browser, draft).status_code == 403
    csrf = browser.get(reverse("csrf")).json()["csrfToken"]
    browser.defaults["HTTP_X_CSRFTOKEN"] = csrf
    result = submit(browser, draft)
    assert result.status_code == 201
    browser.logout()
    assert browser.get(result["Location"]).status_code == 403
    browser.force_login(
        User.objects.create_user("admin@example.test", role=User.Role.ADMIN)
    )
    browser.defaults["HTTP_X_CSRFTOKEN"] = browser.get(reverse("csrf")).json()[
        "csrfToken"
    ]
    assert submit(browser, draft).status_code == 403
    assert browser.get(reverse("my-reports")).status_code == 403
    assert Issue.objects.count() == 1


@pytest.mark.parametrize(
    "change",
    [
        {"category": "missing"},
        {"title": "   "},
        {"title": 42},
        {"title": "x" * 121},
        {"description": ""},
        {"description": "x" * 2001},
        {"address": "x" * 501},
        {"latitude": None},
        {"latitude": True},
        {"latitude": "nan"},
        {"latitude": 90.01},
        {"longitude": -181},
        {"longitude": "inf"},
        {"accuracy_m": -1},
        {"accuracy_m": "NaN"},
        {"priority": "critical"},
        {"is_public": True},
        {"status": "resolved"},
        {"department_id": str(uuid4())},
        {"reported_by": str(uuid4())},
        {"images": ["not-a-file"]},
    ],
)
def test_invalid_reports_leave_no_records(signed_in, draft, change):
    response = submit(signed_in, draft | change)
    assert response.status_code == 400
    assert change.keys() <= response.json()["fields"].keys()
    assert not Issue.objects.exists()
    assert not StatusHistory.objects.exists()
    assert not Notification.objects.exists()


def test_request_size_and_content_type(signed_in):
    url = reverse("submit-report")
    key = str(uuid4())
    oversized = signed_in.post(
        url,
        b"x",
        content_type="application/json",
        CONTENT_LENGTH=str(16 * 1024 * 1024 + 1),
        HTTP_IDEMPOTENCY_KEY=key,
    )
    assert oversized.status_code == 413
    invalid = signed_in.post(
        url, b"plain", content_type="text/plain", HTTP_IDEMPOTENCY_KEY=key
    )
    assert invalid.status_code == 415
    assert not Issue.objects.exists()


def test_multipart_rejects_repeated_coordinates(signed_in, draft):
    response = signed_in.post(
        reverse("submit-report"),
        draft | {"latitude": ["11", "12"]},
        HTTP_IDEMPOTENCY_KEY=str(uuid4()),
    )
    assert response.status_code == 400 and "latitude" in response.json()["fields"]
    assert not Issue.objects.exists()


def test_idempotency_key_is_required(signed_in, draft):
    for headers in [{}, {"HTTP_IDEMPOTENCY_KEY": "bad-key"}]:
        response = signed_in.post(
            reverse("submit-report"), draft, content_type="application/json", **headers
        )
        assert response.status_code == 400
        assert "Idempotency-Key" in response.json()["fields"]
    assert not Issue.objects.exists()


@pytest.mark.django_db(transaction=True)
def test_concurrent_retries_create_one_ticket_and_event(resident, draft):
    ready = Barrier(2)
    key = uuid4()

    def send():
        try:
            browser = Client()
            browser.force_login(resident)
            ready.wait(timeout=10)
            response = submit(browser, draft, key)
            return response.status_code, response.json()
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        tasks = [pool.submit(send) for _ in range(2)]
        replies = dict(task.result(timeout=20) for task in tasks)
    assert replies[200] == replies[201]
    assert (
        Issue.objects.count()
        == StatusHistory.objects.count()
        == Notification.objects.count()
        == 1
    )


def test_server_matches_ward_only_on_first_submission(signed_in, draft, monkeypatch):
    boundary = Polygon.from_bbox((77.22, 11.49, 77.27, 11.53))
    ward = Ward.objects.create(
        code="central", name="Central", boundary=MultiPolygon(boundary, srid=4326)
    )
    assert submit(signed_in, draft | {"ward": "central"}).status_code == 400

    def unavailable(*args, **kwargs):
        raise AssertionError("Submission should not depend on address lookup")

    monkeypatch.setattr("issues.map_views.nearest_landmark", unavailable)
    key = uuid4()
    response = submit(signed_in, draft, key)
    assert response.status_code == 201
    assert signed_in.get(response["Location"]).json()["ward"] == ward.name
    assert Issue.objects.get().department is None

    ward.boundary = MultiPolygon(Polygon.from_bbox((0, 0, 1, 1)), srid=4326)
    ward.save()
    assert submit(signed_in, draft, key).status_code == 200
    assert Issue.objects.get().ward == ward
    assert submit(signed_in, draft).status_code == 201
    assert Issue.objects.get(ward=None).department is None
