import pytest
from django.core.management import call_command
from django.db import IntegrityError, transaction

from accounts.models import User
from ai_engine.models import AIAnalysis
from audit.models import AuditLog
from issues.models import (
    Comment,
    Feedback,
    Issue,
    IssueImage,
    IssueVote,
    ResolutionEvidence,
    Status,
    StatusHistory,
)
from notifications.models import Channel, Notification

pytestmark = pytest.mark.django_db


@pytest.fixture
def issue():
    call_command("seed_demo")
    return Issue.objects.get(category__slug="streetlight")


def test_image_limits_and_private_comments(issue):
    fields = {
        "issue": issue,
        "content_type": "image/jpeg",
        "byte_count": 1024,
        "checksum": "a" * 64,
        "position": 1,
    }
    IssueImage.objects.create(**fields, object_key="test/first")
    for invalid in [
        {"position": 1},
        {"position": 4},
        {"byte_count": 5242881},
        {"content_type": "text/plain"},
    ]:
        with pytest.raises(IntegrityError), transaction.atomic():
            IssueImage.objects.create(
                **(fields | {"position": 2} | invalid), object_key="test/other"
            )
    note = Comment.objects.create(
        issue=issue, author=issue.assignments.get().worker, text="Spare lamp requested."
    )
    assert note.staff_only


def test_notifications_are_unique_per_event_recipient_and_channel(issue):
    fields = {"event": issue.history.first(), "recipient": issue.reported_by}
    delivery = Notification.objects.create(**fields, channel=Channel.IN_APP)
    assert delivery.state == "pending" and delivery.attempts == 0
    Notification.objects.create(**fields, channel=Channel.EMAIL)
    with pytest.raises(IntegrityError), transaction.atomic():
        Notification.objects.create(**fields, channel=Channel.IN_APP)


def test_resolution_evidence_is_tied_to_one_attempt(issue):
    worker = issue.assignments.get().worker
    photo = ResolutionEvidence(
        event=issue.history.first(),
        worker=worker,
        object_key="test/after",
        repair_note="Replaced the lamp.",
    )
    with pytest.raises(IntegrityError, match="resolution event"), transaction.atomic():
        photo.save()
    event = StatusHistory.objects.create(
        issue=issue,
        actor=worker,
        version=6,
        previous_status=Status.IN_PROGRESS,
        status=Status.RESOLVED,
    )
    photo.event = event
    photo.full_clean()
    photo.save()
    StatusHistory.objects.create(
        issue=issue,
        actor=issue.reported_by,
        version=7,
        previous_status=Status.RESOLVED,
        status=Status.UNDER_REVIEW,
    )
    assert event.evidence.get() == photo
    assert not issue.history.last().evidence.exists()


def test_vote_requires_public_issue_and_unique_citizen(issue):
    vote = IssueVote(issue=issue, citizen=issue.reported_by)
    with pytest.raises(IntegrityError, match="public"), transaction.atomic():
        vote.save()
    issue.is_public = True
    issue.save()
    with pytest.raises(IntegrityError, match="citizens"), transaction.atomic():
        IssueVote.objects.bulk_create(
            [IssueVote(issue=issue, citizen=issue.assignments.get().worker)]
        )
    vote.full_clean()
    vote.save()
    with pytest.raises(IntegrityError), transaction.atomic():
        IssueVote.objects.create(issue=issue, citizen=issue.reported_by)


def test_only_the_reporter_can_rate_a_closed_issue_once(issue):
    feedback = Feedback(issue=issue, reporter=issue.reported_by, rating=5)
    with pytest.raises(IntegrityError, match="closed"), transaction.atomic():
        feedback.save()
    issue.status = Status.CLOSED
    issue.save()
    feedback.reporter = User.objects.create_user("other@example.test")
    with pytest.raises(IntegrityError, match="reporter"), transaction.atomic():
        feedback.save()
    feedback.reporter = issue.reported_by
    feedback.full_clean()
    feedback.save()
    with pytest.raises(IntegrityError), transaction.atomic():
        Feedback.objects.create(issue=issue, reporter=issue.reported_by, rating=4)
    with pytest.raises(IntegrityError), transaction.atomic():
        Feedback.objects.filter(pk=feedback.pk).update(rating=6)


def test_suggestions_are_separate_from_the_report(issue):
    analysis = AIAnalysis.objects.create(
        issue=issue,
        task="priority",
        model_version="test-only",
        suggestion={"priority": "high"},
        confidence="0.75",
    )
    with pytest.raises(IntegrityError), transaction.atomic():
        AIAnalysis.objects.filter(pk=analysis.pk).update(confidence=2)
    issue.refresh_from_db()
    assert issue.priority == "medium"


def test_audit_log_is_append_only_even_for_bulk_writes(issue):
    entry = AuditLog.objects.create(
        issue=issue, target_id=str(issue.pk), action="assigned"
    )
    rows = AuditLog.objects.filter(pk=entry.pk)
    with pytest.raises(IntegrityError), transaction.atomic():
        rows.update(action="changed")
    with pytest.raises(IntegrityError), transaction.atomic():
        rows.delete()
    assert rows.get().action == "assigned"
