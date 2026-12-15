from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from io import BytesIO
from threading import Barrier
from uuid import uuid4

import pytest
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.db import OperationalError, connections
from django.test import Client
from django.utils import timezone
from PIL import Image

from accounts.models import User
from audit.models import AuditLog
from issues.models import Feedback, Issue, ResolutionEvidence, Status
from notifications.models import Notification, OverdueReminder

pytestmark = pytest.mark.django_db
ROOT = "/api/v1/issues/"


@pytest.fixture
def job(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    call_command("seed_demo", queue=True)
    return Issue.objects.get(category__slug="streetlight")


def account(alias):
    return User.objects.get(email=f"{alias}@example.test")


def login(alias):
    client = Client()
    client.force_login(account(alias))
    return client


def post(client, issue, action, **data):
    response = client.post(
        f"{ROOT}{issue.pk}/{action}/",
        {"version": issue.version, **data},
        content_type="application/json",
    )
    issue.refresh_from_db()
    return response


def photo():
    image = BytesIO()
    metadata = Image.Exif()
    metadata[315] = "Synthetic private metadata"
    Image.new("RGB", (9, 7), "green").save(image, format="PNG", exif=metadata)
    return SimpleUploadedFile("sample.png", image.getvalue(), content_type="image/png")


def resolve(client, issue, **fields):
    data = {
        "version": issue.version,
        "repair_note": "Replaced the lamp.",
        "images": [photo()],
    }
    result = client.post(f"{ROOT}{issue.pk}/resolve/", data | fields)
    issue.refresh_from_db()
    return result


def history(client, issue):
    return client.get(f"{ROOT}{issue.pk}/history/").json()["results"]


def test_full_timeline_with_two_repairs_and_one_rating(job, caplog):
    citizen, admin, officer, worker = map(
        login, ("citizen", "municipal_admin", "roads-officer", "roads-worker")
    )
    receipt = citizen.post(
        ROOT,
        {
            "category": "road_damage",
            "title": "Broken pavement",
            "description": "Uneven surface.",
            "latitude": 11.51,
            "longitude": 77.245,
        },
        content_type="application/json",
        HTTP_IDEMPOTENCY_KEY=str(uuid4()),
    )
    assert receipt.status_code == 201
    ticket = Issue.objects.get(pk=receipt.json()["id"])
    assert post(admin, ticket, "status", status="under_review").status_code == 200
    team = account("roads-officer").department_id
    assert post(admin, ticket, "route", department_id=team).status_code == 200
    worker_id = account("roads-worker").pk

    for attempt in (1, 2):
        assert post(officer, ticket, "verify").status_code == 200
        assert (
            post(
                officer, ticket, "assign", department_id=team, worker_id=worker_id
            ).status_code
            == 200
        )
        assert post(worker, ticket, "status", status="in_progress").status_code == 200
        assert (
            resolve(worker, ticket, repair_note=f"Repair attempt {attempt}").status_code
            == 200
        )
        assert ticket.resolved_at and ticket.status == Status.RESOLVED
        if attempt == 1:
            assert (
                post(citizen, ticket, "reopen", reason="Still uneven").status_code
                == 200
            )
            assert ticket.resolved_at is None and ticket.status == Status.UNDER_REVIEW
            assert ticket.assignments.get().ended_at is not None
            assert worker.get(f"/api/v1/queue/{ticket.pk}/").status_code == 404
    assert post(citizen, ticket, "status", status="closed").status_code == 200
    assert not ticket.assignments.filter(ended_at=None).exists()
    assert ticket.status == Status.CLOSED and ticket.resolved_at
    events = history(citizen, ticket)
    assert [row["status"] for row in events] == [
        "submitted",
        "under_review",
        "verified",
        "assigned",
        "in_progress",
        "resolved",
        "under_review",
        "verified",
        "assigned",
        "in_progress",
        "resolved",
        "closed",
    ]
    first, second = events[5], events[10]
    assert (
        first["public_note"] == "Repair attempt 1"
        and second["public_note"] == "Repair attempt 2"
    )
    assert first["evidence"] != second["evidence"]
    for entry in (first, second):
        link = entry["evidence"][0]
        response = citizen.get(link)
        assert response.status_code == 200 and b"".join(response.streaming_content)
        assert worker.get(link).status_code == 404
    comment = "Much better now"
    assert (
        post(citizen, ticket, "feedback", rating=4, comment=comment).status_code == 200
    )
    assert post(citizen, ticket, "feedback", rating=5).status_code == 409
    assert citizen.get(receipt["Location"]).json()["feedback"] == {
        "rating": 4,
        "comment": comment,
    }
    assert post(admin, ticket, "reopen", reason="New inspection").status_code == 200
    assert ticket.resolved_at is None and ticket.status == Status.UNDER_REVIEW
    assert Feedback.objects.get(issue=ticket).rating == 4
    assert Notification.objects.filter(event__issue=ticket).count() == len(events) + 1
    assert not Notification.objects.exclude(channel="in_app").exists()
    assert comment not in caplog.text and "Still uneven" not in caplog.text


def test_after_photos_require_live_access_and_strip_metadata(job, tmp_path):
    officer, worker, citizen = map(login, ("officer", "worker", "citizen"))
    assert resolve(officer, job, images=[photo(), photo()]).status_code == 200
    event = job.history.last()
    assert event.actor == account("officer")
    assert event.evidence.count() == 2
    assert event.evidence.first().worker == account("worker")
    urls = history(citizen, job)[-1]["evidence"]
    assert len(set(urls)) == 2
    assert (
        officer.get(f"/api/v1/queue/{job.pk}/").json()["history"][-1]["evidence"]
        == urls
    )
    User.objects.create_user("unrelated@example.test")
    for link in urls:
        assert "sample.png" not in link and "repairs/" not in link
        for person in (worker, officer, citizen, login("municipal_admin")):
            response = person.get(link, HTTP_ACCEPT="image/jpeg")
            assert response["Content-Type"] == "image/jpeg"
            assert "no-store" in response["Cache-Control"]
            with Image.open(BytesIO(b"".join(response.streaming_content))) as image:
                assert image.size == (9, 7) and not image.getexif()
        assert Client().get(link).status_code == 403
        for alias in ("roads-worker", "roads-officer", "unrelated"):
            assert login(alias).get(link).status_code == 404
        other = Issue.objects.get(category__slug="road_damage")
        assert citizen.get(link.replace(str(job.pk), str(other.pk))).status_code == 404
    assert len(list(tmp_path.rglob("*.jpg"))) == 2
    assert (
        post(citizen, job, "reopen", reason="Needs a second visit").status_code == 200
    )
    assert worker.get(urls[0]).status_code == 404
    assert history(citizen, job)[-2]["evidence"] == urls


def test_reasons_and_rejection_are_enforced(job):
    ticket = Issue.objects.get(category__slug="traffic")
    admin = login("municipal_admin")
    for reason in (None, " ", "x" * 501):
        assert (
            post(admin, ticket, "status", status="rejected", reason=reason).status_code
            == 400
        )
    assert (
        post(
            login("officer"), ticket, "status", status="rejected", reason="Invalid"
        ).status_code
        == 403
    )
    assert (
        post(
            admin, ticket, "status", status="rejected", reason="Outside the demo area."
        ).status_code
        == 200
    )
    assert ticket.history.last().public_note == "Outside the demo area."
    assert AuditLog.objects.get(issue=ticket).reason == "Outside the demo area."
    assert post(admin, ticket, "reopen", reason="Invalid").status_code == 409
    assert post(admin, ticket, "status", status="under_review").status_code == 409


def test_duplicate_progress_does_not_expose_the_original(job):
    admin, citizen = login("municipal_admin"), login("citizen")
    job.reported_by = User.objects.create_user("other@example.test")
    job.save()
    ticket = Issue.objects.get(category__slug="traffic")
    for original in (ticket.pk, uuid4()):
        assert (
            post(
                admin, ticket, "duplicate", original_id=original, reason="Review"
            ).status_code
            == 400
        )
    assert post(admin, ticket, "duplicate", original_id=job.pk).status_code == 400
    assert (
        post(
            admin, ticket, "duplicate", original_id=job.pk, reason="Internal reference"
        ).status_code
        == 200
    )
    assert ticket.duplicate_of == job and ticket.status == Status.DUPLICATE
    assert citizen.get(f"{ROOT}{job.pk}/").status_code == 404
    assert resolve(login("worker"), job).status_code == 200
    assert post(login("other"), job, "status", status="closed").status_code == 200
    detail = citizen.get(f"{ROOT}{ticket.pk}/").json()
    assert detail["original_status"] == "closed"
    data = str(detail) + str(history(citizen, ticket))
    for private in (
        str(job.pk),
        job.title,
        job.ticket_number,
        "Internal reference",
        "other@example.test",
    ):
        assert private not in data
    third = Issue.objects.get(category__slug="road_damage")
    assert post(admin, third, "status", status="under_review").status_code == 200
    for original in (ticket.pk, job.pk):
        assert (
            post(
                admin, third, "duplicate", original_id=original, reason="Review"
            ).status_code
            == 409
        )
    assert third.duplicate_of_id is None


def test_skipped_steps_roles_and_admin_closure_policy(job, settings):
    citizen, admin, worker = map(login, ("citizen", "municipal_admin", "worker"))
    ticket = Issue.objects.get(category__slug="traffic")
    for action in ("route", "assign", "verify", "duplicate", "priority"):
        assert post(citizen, ticket, action).status_code == 403
    assert resolve(admin, ticket).status_code == 409
    assert post(admin, ticket, "status", status="in_progress").status_code == 409
    assert post(admin, job, "status", status="resolved").status_code == 409
    assert post(citizen, job, "status", status="closed").status_code == 409
    assert post(citizen, job, "feedback", rating=5).status_code == 409
    assert post(citizen, job, "reopen", reason="Early").status_code == 409
    assert resolve(citizen, job).status_code == 403
    assert resolve(login("roads-officer"), job).status_code == 404
    assert resolve(worker, job).status_code == 200
    assert post(worker, job, "status", status="closed").status_code == 403
    assert (
        post(admin, job, "status", status="closed", reason="Manual").status_code == 403
    )
    assert post(worker, job, "reopen", reason="Again").status_code == 403
    assert post(citizen, job, "reopen", reason=" ").status_code == 400
    assert post(citizen, job, "feedback", rating=5).status_code == 409
    User.objects.create_user("second@example.test")
    second = login("second")
    assert post(second, job, "reopen", reason="Not mine").status_code == 404
    assert post(second, job, "status", status="closed").status_code == 404
    settings.ALLOW_ADMIN_CLOSURE = True
    assert post(admin, job, "status", status="closed").status_code == 400
    assert (
        post(admin, job, "status", status="closed", reason="Inspected").status_code
        == 200
    )
    for bad in (0, 6, True, 2.5):
        assert post(citizen, job, "feedback", rating=bad).status_code == 400
    assert post(second, job, "feedback", rating=5).status_code == 404
    assert post(admin, job, "feedback", rating=5).status_code == 403


def test_evidence_validation_and_csrf(job, tmp_path):
    client = Client(enforce_csrf_checks=True)
    client.force_login(account("worker"))
    assert resolve(client, job).status_code == 403
    oversized = client.post(
        f"{ROOT}{job.pk}/resolve/",
        {"images": photo()},
        CONTENT_LENGTH=str(16 * 1024 * 1024 + 1),
    )
    assert oversized.status_code == 413
    client.defaults["HTTP_X_CSRFTOKEN"] = client.get("/api/v1/auth/csrf/").json()[
        "csrfToken"
    ]
    bad = SimpleUploadedFile("bad.jpg", b"plain text", content_type="image/jpeg")
    for fields in (
        {"images": []},
        {"repair_note": "  "},
        {"repair_note": "x" * 2001},
        {"images": [bad]},
        {"images": [photo() for _ in range(4)]},
        {"version": ["4", "5"]},
        {"worker_id": "other"},
    ):
        assert resolve(client, job, **fields).status_code == 400
    assert resolve(client, job, version=job.version - 1).status_code == 409
    assert job.status == Status.IN_PROGRESS and not list(tmp_path.rglob("*.jpg"))
    assert resolve(client, job).status_code == 200


@pytest.mark.parametrize("failure", ["second_photo", "notification"])
def test_failed_resolution_cleans_all_files_and_rows(
    job, monkeypatch, tmp_path, failure
):
    version = job.version
    store = default_storage.save

    def fail_second(*args, **kwargs):
        if ResolutionEvidence.objects.exists():
            raise OSError("storage unavailable")
        return store(*args, **kwargs)

    def fail_notification(**kwargs):
        raise OperationalError("database unavailable")

    if failure == "second_photo":
        monkeypatch.setattr(default_storage, "save", fail_second)
    else:
        monkeypatch.setattr(Notification.objects, "create", fail_notification)
    result = resolve(login("worker"), job, images=[photo(), photo()])
    assert result.status_code == 503
    assert (
        job.status == Status.IN_PROGRESS
        and job.version == version
        and not job.resolved_at
    )
    assert not job.history.filter(status="resolved").exists()
    assert not ResolutionEvidence.objects.exists() and not AuditLog.objects.exists()
    assert not list(tmp_path.rglob("*.jpg"))


def test_overdue_reminders_are_scoped_repeatable_and_deadline_specific(job):
    ticket = Issue.objects.get(category__slug="traffic")
    job.due_at = timezone.now() - timedelta(hours=1)
    job.save()
    future = Issue.objects.get(category__slug="road_damage")
    future.due_at = timezone.now() + timedelta(days=2)
    future.save()
    call_command("remind_overdue")
    call_command("remind_overdue")
    reminders = OverdueReminder.objects
    assert reminders.count() == 3
    assert reminders.get(issue=ticket).recipient == account("municipal_admin")
    assert set(
        reminders.filter(issue=job).values_list("recipient__role", flat=True)
    ) == {"worker", "officer"}
    assert AuditLog.objects.filter(action="overdue_reminder", actor=None).count() == 3
    officer = login("officer")
    assert officer.get(ROOT).json()["results"][0]["reminded"]
    assert login("roads-officer").get(ROOT).json()["count"] == 0
    job.due_at -= timedelta(hours=1)
    job.save()
    assert not officer.get(ROOT).json()["results"][0]["reminded"]
    call_command("remind_overdue")
    assert reminders.count() == 5
    assert resolve(login("worker"), job).status_code == 200
    call_command("remind_overdue")
    assert reminders.count() == 5
    assert not officer.get(ROOT).json()["results"][0]["reminded"]
    assert not Notification.objects.exclude(channel="in_app").exists()


@pytest.mark.django_db(transaction=True)
def test_close_and_reopen_cannot_both_commit(job):
    assert resolve(login("worker"), job).status_code == 200
    version = job.version
    clients = [login("citizen"), login("municipal_admin")]
    barrier = Barrier(2)

    def edit(index):
        try:
            ticket = Issue.objects.get(pk=job.pk)
            barrier.wait(timeout=10)
            if index:
                return post(
                    clients[index], ticket, "reopen", reason="Inspect again"
                ).status_code
            return post(clients[index], ticket, "status", status="closed").status_code
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(edit, (0, 1))) == [200, 409]
    job.refresh_from_db()
    assert job.version == version + 1
    assert job.status in (Status.CLOSED, Status.UNDER_REVIEW)
    assert job.history.filter(version__gt=version).count() == 1
    assert not job.assignments.filter(ended_at=None).exists()


@pytest.mark.django_db(transaction=True)
def test_concurrent_duplicate_links_cannot_form_a_cycle(job):
    User.objects.create_user("reviewer@example.test", role=User.Role.ADMIN)
    clients = [login("municipal_admin"), login("reviewer")]
    a = Issue.objects.get(category__slug="traffic")
    b = Issue.objects.get(category__slug="road_damage")
    assert post(clients[0], b, "status", status="under_review").status_code == 200
    barrier = Barrier(2)

    def link(index):
        ticket, original = (a, b) if index == 0 else (b, a)
        try:
            barrier.wait(timeout=10)
            return post(
                clients[index],
                ticket,
                "duplicate",
                original_id=original.pk,
                reason="Same crossing",
            ).status_code
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(link, (0, 1))) == [200, 409]
    linked = Issue.objects.get(status=Status.DUPLICATE)
    assert linked.duplicate_of.status == Status.UNDER_REVIEW
    assert AuditLog.objects.filter(action="duplicate_linked").count() == 1
