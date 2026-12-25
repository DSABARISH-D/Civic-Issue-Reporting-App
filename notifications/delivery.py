"""Email outbox delivery worker.

Delivery is at-least-once: a row is claimed with a short lock, sent
outside the claim transaction, then marked sent. If the worker crashes
after the provider accepted the message, the lock expires and the row
is retried with the same idempotency key, so a provider that honours
idempotency keys can drop the duplicate. Rows that keep failing are
retried with exponential backoff and finally marked failed instead of
retrying forever.
"""

from datetime import timedelta

from django.conf import settings
from django.core.mail import EmailMessage
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from .models import Channel, DeliveryState, Notification
from .policy import retry_delay, status_email

LOCK_MINUTES = 5


def claim_batch(limit, now):
    """Claim up to `limit` due email rows; returns [(pk, attempts)]."""
    due = Q(next_attempt_at__isnull=True) | Q(next_attempt_at__lte=now)
    unlocked = Q(locked_until__isnull=True) | Q(locked_until__lte=now)
    claimed = []
    with transaction.atomic():
        rows = (
            Notification.objects.select_for_update(skip_locked=True)
            .filter(channel=Channel.EMAIL, state=DeliveryState.PENDING)
            .filter(due, unlocked)
            .order_by("created_at", "pk")[:limit]
        )
        for row in rows:
            row.attempts += 1
            row.last_attempt_at = now
            row.locked_until = now + timedelta(minutes=LOCK_MINUTES)
            row.save(update_fields=["attempts", "last_attempt_at", "locked_until"])
            claimed.append((row.pk, row.attempts))
    return claimed


def _send(row):
    issue = row.event.issue
    subject, body = status_email(
        issue.ticket_number,
        row.event.status,
        row.event.public_note,
        getattr(settings, "CIVIC_SITE_URL", ""),
    )
    message = EmailMessage(
        subject,
        body,
        settings.DEFAULT_FROM_EMAIL,
        [row.recipient.email],
        headers={"X-Civic-Notification": str(row.pk)},
    )
    if message.send(fail_silently=False) != 1:
        raise RuntimeError("email backend did not accept the message")


def _finish(pk, attempts, **fields):
    # Guard on the claimed attempt count so a stale worker cannot
    # overwrite a newer claim of the same row.
    Notification.objects.filter(
        pk=pk, state=DeliveryState.PENDING, attempts=attempts
    ).update(locked_until=None, **fields)


def deliver_pending(limit=50, now=None, send=None):
    """Deliver one batch of due email. Returns outcome counts."""
    now = now or timezone.now()
    send = send or _send
    max_attempts = getattr(settings, "NOTIFICATION_MAX_ATTEMPTS", 5)
    base_seconds = getattr(settings, "NOTIFICATION_RETRY_BASE_SECONDS", 60)
    counts = {"claimed": 0, "sent": 0, "retried": 0, "failed": 0}
    for pk, attempts in claim_batch(limit, now):
        counts["claimed"] += 1
        row = (
            Notification.objects.select_related("event__issue", "recipient")
            .filter(pk=pk)
            .first()
        )
        if row is None:
            continue
        if not row.recipient.is_active:
            _finish(
                pk,
                attempts,
                state=DeliveryState.FAILED,
                last_error="RecipientInactive",
            )
            counts["failed"] += 1
            continue
        try:
            send(row)
        except Exception as exc:  # provider/network failure: retry later
            if attempts >= max_attempts:
                _finish(
                    pk,
                    attempts,
                    state=DeliveryState.FAILED,
                    last_error=type(exc).__name__[:120],
                )
                counts["failed"] += 1
            else:
                _finish(
                    pk,
                    attempts,
                    next_attempt_at=now + retry_delay(attempts, base_seconds),
                    last_error=type(exc).__name__[:120],
                )
                counts["retried"] += 1
        else:
            _finish(
                pk,
                attempts,
                state=DeliveryState.SENT,
                sent_at=now,
                next_attempt_at=None,
                last_error="",
            )
            counts["sent"] += 1
    return counts
