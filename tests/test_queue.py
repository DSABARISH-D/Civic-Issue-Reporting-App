from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from uuid import UUID, uuid4

import pytest
from django.core.management import call_command
from django.db import OperationalError, connections
from django.test import Client
from django.utils import timezone

from accounts.models import User
from audit.models import AuditLog
from departments.models import Department
from issues.models import Assignment, Issue, IssueImage, Status
from notifications.models import Notification

pytestmark = pytest.mark.django_db
QUEUE = "/api/v1/issues/"


@pytest.fixture
def ticket():
    call_command("seed_demo", queue=True)
    return Issue.objects.get(category__slug="traffic")


def account(alias):
    return User.objects.get(email=f"{alias}@example.test")


def login(alias, *, csrf=False):
    client = Client(enforce_csrf_checks=csrf)
    client.force_login(account(alias))
    return client


def detail(ticket):
    return f"/api/v1/queue/{ticket.pk}/"


def change(client, ticket, action, **fields):
    response = client.post(
        f"{QUEUE}{ticket.pk}/{action}/",
        {"version": ticket.version, **fields},
        content_type="application/json",
    )
    ticket.refresh_from_db()
    return response


def route(ticket):
    team = Department.objects.get(code="roads")
    result = change(login("municipal_admin"), ticket, "route", department_id=team.pk)
    assert result.status_code == 200 and ticket.status == Status.UNDER_REVIEW
    return team


def verify(ticket):
    route(ticket)
    result = change(login("roads-officer"), ticket, "verify", note="Checked on site")
    assert result.status_code == 200 and ticket.status == Status.VERIFIED


def assign(client, ticket, alias="roads-worker", **fields):
    return change(
        client,
        ticket,
        "assign",
        department_id=ticket.department_id,
        worker_id=account(alias).pk,
        **fields,
    )


def test_repeatable_queue_demo_and_filters(ticket):
    admin = login("municipal_admin")
    before = ticket.due_at
    call_command("seed_demo", queue=True)
    ticket.refresh_from_db()
    assert ticket.due_at == before and Issue.objects.count() == 4
    assert User.objects.count() == 7
    assert not account("roads-worker").has_usable_password()
    result = admin.get(QUEUE, {"page_size": 1})
    assert "no-store" in result["Cache-Control"]
    page = result.json()
    assert page["count"] == 4 and page["next"] and not page["previous"]
    item = page["results"][0]
    assert item["id"] == str(ticket.pk)
    assert item["overdue"] and item["assigned_to"] is None
    assert item["suggested_department_id"] == str(ticket.category.default_department_id)
    assert item["department_id"] is None
    assert admin.get(QUEUE, {"unassigned": "false"}).json()["count"] == 1
    assert admin.get(QUEUE, {"department": "unrouted"}).json()["count"] == 3
    assert admin.get(QUEUE, {"overdue": "false"}).json()["count"] == 3
    params = {
        "priority": "medium",
        "ward": "demo-central",
        "ticket_number": ticket.ticket_number,
        "category": "traffic",
        "status": "under_review",
        "overdue": "true",
    }
    assert admin.get(QUEUE, params).json()["results"] == [item]
    for field in params:
        wrong = {"priority": "low", "status": "submitted", "overdue": "false"}.get(
            field, "other"
        )
        assert admin.get(QUEUE, params | {field: wrong}).json()["count"] == 0
    for bad in (
        {"overdue": "test"},
        {"status": "bad"},
        {"worker_id": "me"},
        {"page_size": 500},
    ):
        assert admin.get(QUEUE, bad).status_code == 400
    ticket.status = Status.RESOLVED
    ticket.save()
    assert admin.get(QUEUE, {"overdue": "true"}).json()["count"] == 0


@pytest.mark.parametrize("missing", ["ward", "rule", "active"])
def test_no_automatic_route_when_rule_is_incomplete(ticket, missing):
    admin = login("municipal_admin")
    if missing == "ward":
        ticket.ward = None
        ticket.save()
    elif missing == "rule":
        ticket.category.default_department = None
        ticket.category.save()
    else:
        team = ticket.category.default_department
        team.is_active = False
        team.save()
        assert change(admin, ticket, "route", department_id=team.pk).status_code == 400
    data = admin.get(detail(ticket)).json()
    assert data["suggested_department_id"] is data["department_id"] is None
    assert login("officer").get(detail(ticket)).status_code == 404
    team = Department.objects.get(code="electrical")
    assert change(admin, ticket, "route", department_id=team.pk).status_code == 200
    assert login("officer").get(detail(ticket)).status_code == 200


def test_review_priority_deadline_and_rerouting(ticket, caplog):
    admin = login("municipal_admin")
    issue = Issue.objects.get(category__slug="road_damage")
    assert change(admin, issue, "verify").status_code == 409
    assert change(admin, issue, "status", status="assigned").status_code == 409
    assert change(admin, issue, "status", status="under_review").status_code == 200
    assert change(admin, issue, "status", status="under_review").status_code == 409
    assert change(admin, issue, "priority", priority="high").status_code == 400
    reason = "Synthetic internal decision"
    result = change(admin, issue, "priority", priority="high", reason=reason)
    assert result.status_code == 200 and issue.priority == "high"
    entry = AuditLog.objects.get(issue=issue, action="priority_changed")
    assert entry.reason == reason and entry.request_id == UUID(result["X-Request-ID"])
    assert entry.actor == account("municipal_admin")
    team = route(issue)
    assert login("roads-officer").get(detail(issue)).status_code == 200
    new_team = Department.objects.get(code="electrical")
    deadline = timezone.now() - timedelta(minutes=10)
    result = change(
        admin, issue, "route", department_id=new_team.pk, due_at=deadline.isoformat()
    )
    assert result.status_code == 200 and issue.due_at == deadline
    assert login("roads-officer").get(detail(issue)).status_code == 404
    assert login("officer").get(QUEUE, {"overdue": "true"}).json()["count"] == 1
    assert admin.get(QUEUE, {"department": team.code}).json()["count"] == 0
    assert reason not in caplog.text
    edits = AuditLog.objects.filter(issue=issue)
    # Status, priority, suggestion outcome, route, reroute + deadline.
    assert issue.history.count() == 2 and edits.count() == 6
    changed = edits.get(action="deadline_changed")
    assert changed.request_id == UUID(result["X-Request-ID"])
    assert (
        change(
            admin, issue, "route", department_id=new_team.pk, due_at=None
        ).status_code
        == 200
    )
    assert issue.due_at is None
    assert edits.get(target_id="cleared").action == "deadline_changed"
    assert edits.filter(action="department_routed").count() == 2


def test_no_operational_access_for_visitors_citizens_or_super_admins(ticket):
    owner = User.objects.create_superuser("owner@example.test")
    for user in (None, ticket.reported_by, owner):
        client = Client()
        if user:
            client.force_login(user)
        assert client.get(QUEUE).status_code == 403
        assert client.head(QUEUE).status_code == 403
        assert client.get(detail(ticket)).status_code == 403
        assert change(client, ticket, "verify").status_code == 403
        assert ticket.title not in client.get("/queue/").content.decode()
    assert not AuditLog.objects.exists()


def test_csrf_and_invalid_input(ticket):
    admin = login("municipal_admin", csrf=True)
    team = ticket.category.default_department
    assert change(admin, ticket, "route", department_id=team.pk).status_code == 403
    admin.defaults["HTTP_X_CSRFTOKEN"] = admin.get("/api/v1/auth/csrf/").json()[
        "csrfToken"
    ]
    for data in (
        {"version": 0},
        {"version": True},
        {"actor": str(uuid4())},
        {"due_at": "bad"},
    ):
        assert (
            change(admin, ticket, "route", department_id=team.pk, **data).status_code
            == 400
        )
    assert change(admin, ticket, "route", department_id=team.pk).status_code == 200
    assert change(admin, ticket, "verify", version=2).status_code == 409
    assert ticket.version == 3 and AuditLog.objects.count() == 1


def test_other_department_cannot_read_change_or_reassign(ticket):
    other = login("officer")
    verify(ticket)
    team = ticket.department_id
    assert other.get(QUEUE, {"department": "roads"}).json()["count"] == 0
    assert other.get(detail(ticket)).status_code == 404
    assert ticket.title not in other.get("/queue/").content.decode()
    assert change(other, ticket, "verify").status_code == 404
    assert change(other, ticket, "route", department_id=team).status_code == 403
    assert assign(other, ticket).status_code == 404
    officer = login("roads-officer")
    assert assign(officer, ticket).status_code == 200
    assert assign(other, ticket, "roads-relief", reason="Transfer").status_code == 404
    assert assign(officer, ticket, "roads-relief", reason="Transfer").status_code == 403
    assert ticket.assignments.get().worker == account("roads-worker")
    assert not AuditLog.objects.filter(actor=account("officer")).exists()
    Department.objects.filter(pk=team).update(is_active=False)
    assert officer.get(QUEUE).status_code == 403
    assert login("roads-worker").get(detail(ticket)).status_code == 403


def test_first_assignment_requires_verification_and_correct_active_worker(ticket):
    admin = login("municipal_admin")
    assert assign(admin, ticket).status_code == 400
    route(ticket)
    assert assign(admin, ticket).status_code == 409
    officer = login("roads-officer")
    assert change(officer, ticket, "verify").status_code == 200
    User.objects.filter(pk=account("roads-relief").pk).update(is_active=False)
    options = officer.get(detail(ticket)).json()["workers"]
    assert options == [{"id": str(account("roads-worker").pk), "name": "Anu"}]
    for alias in ("worker", "roads-relief", "roads-officer", "citizen"):
        assert assign(officer, ticket, alias).status_code == 400
    wrong = Department.objects.get(code="electrical")
    assert (
        change(
            admin,
            ticket,
            "assign",
            department_id=wrong.pk,
            worker_id=account("worker").pk,
        ).status_code
        == 400
    )
    assert not ticket.assignments.exists()
    assert assign(officer, ticket).status_code == 200
    assert change(admin, ticket, "route", department_id=wrong.pk).status_code == 409


def test_reassignment_revokes_ticket_and_photo_and_keeps_history(
    ticket, settings, tmp_path
):
    settings.MEDIA_ROOT = tmp_path
    (tmp_path / "sample.jpg").write_bytes(b"sample")
    IssueImage.objects.create(
        issue=ticket,
        position=1,
        object_key="sample.jpg",
        content_type="image/jpeg",
        byte_count=6,
        checksum="a" * 64,
    )
    verify(ticket)
    officer = login("roads-officer")
    worker = login("roads-worker")
    admin = login("municipal_admin")
    assert worker.get(QUEUE).json()["count"] == 0
    assert assign(officer, ticket).status_code == 200
    assert ticket.status == Status.ASSIGNED
    data = worker.get(detail(ticket)).json()
    assert data["assigned_to"] == str(account("roads-worker").pk)
    assert not {"reported_by", "email", "request_hash", "submission_key"} & data.keys()
    assert data["workers"] == []
    url = data["images"][0]
    assert b"".join(worker.get(url).streaming_content) == b"sample"
    assert login("officer").get(url).status_code == 404
    assert login("citizen").get(url).status_code == 403
    assert assign(worker, ticket, "roads-relief").status_code == 403
    assert assign(admin, ticket, "roads-relief", reason="   ").status_code == 400
    assert assign(admin, ticket, "roads-worker", reason="Duplicate").status_code == 409
    previous = ticket.version
    result = assign(admin, ticket, "roads-relief", reason="Shift change")
    assert result.status_code == 200 and ticket.version == previous + 1
    assert ticket.status == Status.ASSIGNED
    assert worker.get(QUEUE).json()["count"] == 0
    assert worker.get(detail(ticket)).status_code == worker.get(url).status_code == 404
    relief = login("roads-relief")
    assert relief.get(detail(ticket)).status_code == 200
    old, new = ticket.assignments.order_by("started_at")
    assert old.ended_at == new.started_at and new.ended_at is None
    assert new.worker == account("roads-relief")
    entry = AuditLog.objects.get(issue=ticket, action="worker_reassigned")
    assert entry.reason == "Shift change" and entry.target_id == str(new.pk)
    assert entry.request_id == UUID(result["X-Request-ID"])
    history = login("citizen").get(f"{QUEUE}{ticket.pk}/history/").json()["results"]
    assert [h["status"] for h in history] == [
        "submitted",
        "under_review",
        "verified",
        "assigned",
    ]
    assert all(not h["public_note"] for h in history)
    assert (
        Notification.objects.filter(event__issue=ticket, channel="in_app").count() == 2
    )


def test_failed_audit_rolls_back_reassignment(ticket, monkeypatch):
    verify(ticket)
    admin = login("municipal_admin")
    assert assign(admin, ticket).status_code == 200
    previous = ticket.version

    def unavailable(**kwargs):
        raise OperationalError("internal audit error")

    monkeypatch.setattr(AuditLog.objects, "create", unavailable)
    result = assign(admin, ticket, "roads-relief", reason="New shift")
    assert result.status_code == 503 and b"internal audit" not in result.content
    assert ticket.version == previous
    assert ticket.assignments.get().ended_at is None


@pytest.mark.django_db(transaction=True)
def test_two_assignments_using_the_same_version(ticket):
    verify(ticket)
    clients = [login("municipal_admin"), login("roads-officer")]
    barrier = Barrier(2)
    version = ticket.version

    def save(index):
        try:
            copy = Issue.objects.get(pk=ticket.pk)
            barrier.wait(timeout=10)
            alias = ("roads-worker", "roads-relief")[index]
            return assign(clients[index], copy, alias).status_code
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(save, (0, 1))) == [200, 409]
    ticket.refresh_from_db()
    assert ticket.version == version + 1
    assert Assignment.objects.filter(issue=ticket).count() == 1
    assert AuditLog.objects.filter(issue=ticket, action="worker_assigned").count() == 1


def test_replacing_worker_during_repairs_keeps_progress(ticket):
    issue = Issue.objects.get(category__slug="streetlight")
    original = account("worker")
    replacement = User.objects.create_user(
        "replacement@example.test",
        role=User.Role.WORKER,
        department=original.department,
    )
    old_version = issue.version
    result = assign(login("municipal_admin"), issue, "replacement", reason="New shift")
    assert result.status_code == 200
    assert issue.status == Status.IN_PROGRESS and issue.version == old_version + 1
    assert issue.history.count() == old_version
    assert issue.assignments.get(ended_at=None).worker == replacement
    assert login("worker").get(detail(issue)).status_code == 404
    assert login("replacement").get(detail(issue)).status_code == 200


def test_staff_page_keeps_private_details_scoped_and_no_cache(ticket):
    admin = login("municipal_admin")
    first = admin.get("/queue/", {"page_size": 1})
    assert "no-store" in first["Cache-Control"]
    assert ticket.title in first.content.decode()
    assert "page=2" in first.content.decode()
    assert admin.get("/queue/", {"page_size": "bad"}).status_code == 400
    other = login("officer")
    page = other.get("/queue/", {"ticket": ticket.pk})
    assert "no longer on this page" in page.content.decode()
    assert ticket.description not in page.content.decode()
    assert other.get("/api/v1/issues/mine/").status_code == 403
    assert admin.get(f"{QUEUE}{ticket.pk}/").status_code == 403
