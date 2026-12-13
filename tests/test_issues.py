import re
import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from django.contrib.gis.geos import Point
from django.db import IntegrityError, connection, connections, transaction
from django.db.models.deletion import ProtectedError
from django.utils import timezone

from accounts.models import User
from departments.models import Category, Department
from issues.models import Assignment, Issue, Status, StatusHistory

pytestmark = pytest.mark.django_db


@pytest.fixture
def report():
    return {
        "category": Category.objects.create(
            slug="road_damage", name_en="Road damage", name_ta="சாலை சேதம்"
        ),
        "reported_by": User.objects.create_user("resident@example.test"),
        "location": Point(77.2383, 11.5052, srid=4326),
        "title": "Pothole at the crossing",
        "description": "The left lane is damaged.",
        "request_hash": "a" * 64,
        "submission_key": uuid.uuid4(),
    }


def test_ticket_numbers_are_unique_and_private_by_default(report):
    first = Issue.objects.create(**report)
    first.full_clean()
    assert re.fullmatch(
        rf"CIV-{timezone.localdate().year}-[0-9]{{6,}}", first.ticket_number
    )
    assert not first.is_public and first.department_id is None
    assert first.priority == "medium" and first.version == 1
    report["submission_key"] = uuid.uuid4()
    second = Issue.objects.create(**report)
    assert first.ticket_number != second.ticket_number
    with pytest.raises(IntegrityError), transaction.atomic():
        Issue.objects.filter(pk=second.pk).update(ticket_number=first.ticket_number)


def test_submission_key_is_scoped_to_reporter(report):
    Issue.objects.create(**report)
    with pytest.raises(IntegrityError), transaction.atomic():
        Issue.objects.create(**report)
    report["reported_by"] = User.objects.create_user("another@example.test")
    Issue.objects.create(**report)
    assert Issue.objects.count() == 2


@pytest.mark.django_db(transaction=True)
def test_concurrent_retries_share_a_receipt(report):
    ready = Barrier(2)
    key = report.pop("submission_key")
    resident = report.pop("reported_by")

    def submit():
        try:
            ready.wait(timeout=10)
            row, created = Issue.objects.get_or_create(
                reported_by=resident, submission_key=key, defaults=report
            )
            return row.ticket_number, created
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        requests = [pool.submit(submit) for _ in range(2)]
        first, second = [task.result(timeout=20) for task in requests]
    assert first[0] == second[0] and first[1] != second[1]
    assert Issue.objects.count() == 1


def test_orphaned_reports_and_loss_of_references_are_blocked(report):
    issue = Issue.objects.create(**report)
    with pytest.raises(IntegrityError), transaction.atomic():
        Issue.objects.filter(pk=issue.pk).update(reported_by_id=uuid.uuid4())
        # Django's PostgreSQL foreign keys are deferred until commit.
        with connection.cursor() as cursor:
            cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
    with pytest.raises(ProtectedError):
        report["category"].delete()
    with pytest.raises(ProtectedError):
        report["reported_by"].delete()


@pytest.mark.parametrize(
    "bad_value",
    [
        {"status": "lost"},
        {"priority": "unknown"},
        {"version": 0},
        {"title": " "},
        {"description": ""},
        {"accuracy_m": -1},
        {"request_hash": "short"},
        {"status": Status.DUPLICATE},
    ],
)
def test_invalid_report_fails_at_database(report, bad_value):
    with pytest.raises(IntegrityError), transaction.atomic():
        Issue.objects.create(**(report | bad_value))


def test_duplicate_links_cannot_form_chains_or_cycles(report):
    original = Issue.objects.create(**report)
    report["submission_key"] = uuid.uuid4()
    copy = Issue.objects.create(
        **report, status=Status.DUPLICATE, duplicate_of=original
    )
    report["submission_key"] = uuid.uuid4()
    other = Issue.objects.create(**report)
    for source, target in [
        (other, other),
        (other, copy),
        (original, copy),
        (original, other),
    ]:
        with pytest.raises(IntegrityError), transaction.atomic():
            Issue.objects.filter(pk=source.pk).update(
                status=Status.DUPLICATE, duplicate_of=target
            )
    Issue.objects.filter(pk=original.pk).update(status=Status.CLOSED)
    with pytest.raises(IntegrityError), transaction.atomic():
        Issue.objects.filter(pk=other.pk).update(
            status=Status.DUPLICATE, duplicate_of=original
        )
    copy.refresh_from_db()
    assert copy.duplicate_of_id == original.pk


def test_history_versions_are_unique_and_ordered(report):
    issue = Issue.objects.create(**report)
    data = {"issue": issue, "actor": issue.reported_by}
    StatusHistory.objects.create(**data, version=1, status=Status.SUBMITTED)
    StatusHistory.objects.create(
        **data, version=2, previous_status=Status.SUBMITTED, status=Status.UNDER_REVIEW
    )
    for version in (1, 3):
        with pytest.raises(IntegrityError), transaction.atomic():
            StatusHistory.objects.create(
                **data, version=version, status=Status.SUBMITTED
            )
    assert list(issue.history.values_list("version", flat=True)) == [1, 2]


@pytest.mark.parametrize("role", [User.Role.WORKER, User.Role.OFFICER])
def test_field_staff_must_have_a_department(role):
    with pytest.raises(IntegrityError), transaction.atomic():
        User.objects.create_user("staff@example.test", role=role)


def test_only_one_active_worker_in_the_right_department(report):
    roads = Department.objects.create(code="roads", name="Roads")
    parks = Department.objects.create(code="parks", name="Parks")
    issue = Issue.objects.create(**report, department=roads)
    officer = User.objects.create_user(
        "lead@example.test", role=User.Role.OFFICER, department=roads
    )
    worker = User.objects.create_user(
        "worker@example.test", role=User.Role.WORKER, department=roads
    )
    other = User.objects.create_user(
        "other@example.test", role=User.Role.WORKER, department=parks
    )
    data = {"issue": issue, "assigned_by": officer, "department": roads}
    for invalid in [officer, other]:
        with pytest.raises(IntegrityError), transaction.atomic():
            Assignment.objects.create(**data, worker=invalid)
    roads.is_active = False
    roads.save()
    with pytest.raises(IntegrityError), transaction.atomic():
        Assignment.objects.create(**data, worker=worker)
    roads.is_active = True
    roads.save()
    first = Assignment.objects.create(**data, worker=worker)
    with pytest.raises(IntegrityError), transaction.atomic():
        Assignment.objects.create(**data, worker=worker)
    first.ended_at = timezone.now()
    first.save()
    Assignment.objects.create(**data, worker=worker)
    assert issue.assignments.count() == 2
    assert issue.assignments.filter(ended_at__isnull=True).count() == 1
