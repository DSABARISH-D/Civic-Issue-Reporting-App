"""Notification policy (pure), email API backend and outbox delivery.

The database tests need PostGIS/GDAL like the rest of the suite; the
policy and backend tests run anywhere.
"""

import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from django.core.exceptions import ImproperlyConfigured

from notifications import email_api
from notifications.email_api import ApiEmailBackend, build_payload, check_api_url
from notifications.policy import escalation_level, retry_delay, status_email

NOW = datetime(2026, 12, 25, 2, 0, tzinfo=UTC)


def test_status_email_is_minimal_and_private():
    subject, body = status_email(
        "CIV-2026-000001", "in_progress", "Crew on site.", "https://example.test/"
    )
    assert subject == "CivicConnect CIV-2026-000001: report being repaired"
    assert "Crew on site." in body
    assert "https://example.test/reports/" in body


def test_status_email_without_note_or_site():
    subject, body = status_email("CIV-2026-000002", "submitted")
    assert "received" in subject
    assert "http" not in body


def test_retry_delay_backs_off_and_caps():
    assert retry_delay(1, 60) == timedelta(seconds=60)
    assert retry_delay(2, 60) == timedelta(seconds=120)
    assert retry_delay(3, 60) == timedelta(seconds=240)
    assert retry_delay(20, 60) == timedelta(seconds=3600)


def test_escalation_levels_at_boundaries():
    due = NOW - timedelta(hours=1)
    assert escalation_level(None, NOW) == 0
    assert escalation_level(NOW + timedelta(hours=1), NOW) == 0
    assert escalation_level(due, NOW) == 1
    assert escalation_level(NOW - timedelta(hours=24), NOW) == 2
    assert escalation_level(NOW - timedelta(hours=71), NOW) == 2
    assert escalation_level(NOW - timedelta(hours=72), NOW) == 3
    assert escalation_level(NOW - timedelta(days=30), NOW) == 3


def test_email_api_payload_and_url_rules():
    assert build_payload("a@example.test", ["b@example.test"], "s", "body") == {
        "from": "a@example.test",
        "to": ["b@example.test"],
        "subject": "s",
        "text": "body",
    }
    assert check_api_url("https://api.example.test/emails")
    assert check_api_url("http://127.0.0.1:9999/emails")
    with pytest.raises(ImproperlyConfigured):
        check_api_url("http://api.example.test/emails")


def test_email_api_backend_posts_with_idempotency_key(monkeypatch):
    captured = {}

    class Response:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def fake_urlopen(request, timeout):
        captured["url"] = request.full_url
        captured["headers"] = dict(request.header_items())
        captured["payload"] = json.loads(request.data)
        captured["timeout"] = timeout
        return Response()

    monkeypatch.setattr(email_api.urllib.request, "urlopen", fake_urlopen)
    backend = ApiEmailBackend.__new__(ApiEmailBackend)
    backend.url = "https://api.example.test/emails"
    backend.api_key = "test-key"
    backend.fail_silently = False
    message = SimpleNamespace(
        from_email="a@example.test",
        to=["b@example.test"],
        subject="s",
        body="body",
        extra_headers={"X-Civic-Notification": "42"},
    )
    assert backend.send_messages([message]) == 1
    assert captured["payload"]["to"] == ["b@example.test"]
    assert captured["headers"]["Idempotency-key"] == "42"
    assert captured["headers"]["Authorization"] == "Bearer test-key"


def test_email_api_backend_hides_provider_response(monkeypatch):
    import urllib.error

    def failing_urlopen(request, timeout):
        raise urllib.error.HTTPError(
            request.full_url, 422, "b@example.test rejected", {}, None
        )

    monkeypatch.setattr(email_api.urllib.request, "urlopen", failing_urlopen)
    backend = ApiEmailBackend.__new__(ApiEmailBackend)
    backend.url = "https://api.example.test/emails"
    backend.api_key = "test-key"
    backend.fail_silently = False
    message = SimpleNamespace(
        from_email="a@example.test",
        to=["b@example.test"],
        subject="s",
        body="body",
        extra_headers={},
    )
    with pytest.raises(email_api.EmailApiError) as error:
        backend.send_messages([message])
    assert "422" in str(error.value)
    assert "b@example.test" not in str(error.value)


# --- Database tests (PostGIS) -------------------------------------------


@pytest.fixture
def job(settings, tmp_path):
    from django.core.management import call_command

    from issues.models import Issue

    settings.MEDIA_ROOT = tmp_path
    call_command("seed_demo", queue=True)
    return Issue.objects.get(category__slug="streetlight")


def email_row(job):
    from notifications.models import Channel, Notification

    return Notification.objects.create(
        event=job.history.order_by("version").first(),
        recipient=job.reported_by,
        channel=Channel.EMAIL,
    )


@pytest.mark.django_db
def test_notify_reporter_queues_email_only_when_enabled(job, settings):
    from notifications.models import Channel, Notification
    from notifications.services import notify_reporter

    event = job.history.order_by("-version").first()
    settings.NOTIFICATION_EMAIL_ENABLED = True
    notify_reporter(event, job.reported_by_id)
    channels = set(
        Notification.objects.filter(event=event).values_list("channel", flat=True)
    )
    assert channels == {Channel.IN_APP, Channel.EMAIL}


@pytest.mark.django_db
def test_delivery_marks_sent_once(job):
    from django.utils import timezone as django_timezone

    from notifications.delivery import deliver_pending
    from notifications.models import DeliveryState

    row = email_row(job)
    sent = []
    now = django_timezone.now()
    counts = deliver_pending(now=now, send=lambda r: sent.append(r.pk))
    assert counts == {"claimed": 1, "sent": 1, "retried": 0, "failed": 0}
    row.refresh_from_db()
    assert row.state == DeliveryState.SENT
    assert row.attempts == 1 and row.sent_at == now and row.locked_until is None
    assert deliver_pending(now=now, send=lambda r: sent.append(r.pk))["claimed"] == 0
    assert sent == [row.pk]


@pytest.mark.django_db
def test_delivery_retries_with_backoff_then_fails(job, settings):
    from django.utils import timezone as django_timezone

    from notifications.delivery import deliver_pending
    from notifications.models import DeliveryState

    settings.NOTIFICATION_MAX_ATTEMPTS = 2
    settings.NOTIFICATION_RETRY_BASE_SECONDS = 60
    row = email_row(job)
    now = django_timezone.now()

    def broken(_row):
        raise RuntimeError("provider down for resident@example.test")

    counts = deliver_pending(now=now, send=broken)
    assert counts["retried"] == 1
    row.refresh_from_db()
    assert row.state == DeliveryState.PENDING and row.attempts == 1
    assert row.next_attempt_at == now + timedelta(seconds=60)
    # Only the exception class is stored, never its message.
    assert row.last_error == "RuntimeError"
    # Not due yet, and a live lock also blocks claiming.
    assert deliver_pending(now=now, send=broken)["claimed"] == 0

    counts = deliver_pending(now=now + timedelta(seconds=61), send=broken)
    assert counts["failed"] == 1
    row.refresh_from_db()
    assert row.state == DeliveryState.FAILED and row.attempts == 2
    assert deliver_pending(now=now + timedelta(days=1), send=broken)["claimed"] == 0


@pytest.mark.django_db
def test_delivery_skips_locked_and_inactive_recipients(job):
    from django.utils import timezone as django_timezone

    from notifications.delivery import deliver_pending
    from notifications.models import DeliveryState

    row = email_row(job)
    now = django_timezone.now()
    row.locked_until = now + timedelta(minutes=5)
    row.save(update_fields=["locked_until"])
    assert deliver_pending(now=now, send=lambda r: None)["claimed"] == 0

    row.locked_until = None
    row.save(update_fields=["locked_until"])
    job.reported_by.is_active = False
    job.reported_by.save(update_fields=["is_active"])
    counts = deliver_pending(now=now, send=lambda r: None)
    assert counts["failed"] == 1
    row.refresh_from_db()
    assert row.state == DeliveryState.FAILED
    assert row.last_error == "RecipientInactive"


@pytest.mark.django_db
def test_overdue_escalation_is_idempotent_and_widens_scope(job):
    from django.core.management import call_command
    from django.utils import timezone as django_timezone

    from accounts.models import User
    from audit.models import AuditLog
    from notifications.models import OverdueReminder

    priority, status = job.priority, job.status
    job.due_at = django_timezone.now() - timedelta(hours=80)
    job.save(update_fields=["due_at"])
    call_command("remind_overdue")
    call_command("remind_overdue")
    reminders = OverdueReminder.objects.filter(issue=job, due_at=job.due_at)
    assert {reminder.level for reminder in reminders} == {3}
    roles = set(reminders.values_list("recipient__role", flat=True))
    assert roles == {User.Role.WORKER, User.Role.OFFICER, User.Role.ADMIN}
    assert (
        AuditLog.objects.filter(issue=job, action="overdue_escalation").count()
        == reminders.count()
    )
    job.refresh_from_db()
    # Escalation flags people; it never reprioritises or closes by itself.
    assert (job.priority, job.status) == (priority, status)
