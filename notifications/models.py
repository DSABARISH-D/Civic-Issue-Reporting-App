from django.conf import settings
from django.db import models
from django.utils import timezone


class Channel(models.TextChoices):
    IN_APP = "in_app", "In app"
    EMAIL = "email", "Email"
    PUSH = "push", "Web push"


class DeliveryState(models.TextChoices):
    PENDING = "pending", "Pending"
    SENT = "sent", "Sent"
    FAILED = "failed", "Failed"


class Notification(models.Model):
    event = models.ForeignKey("issues.StatusHistory", on_delete=models.PROTECT)
    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    channel = models.CharField(max_length=10, choices=Channel)
    state = models.CharField(
        max_length=10, choices=DeliveryState, default=DeliveryState.PENDING
    )
    attempts = models.PositiveIntegerField(default=0)
    read_at = models.DateTimeField(null=True, blank=True)
    # Email outbox bookkeeping. A pending email row is the durable queue
    # entry: it is created in the same transaction as the status event, so
    # a crash can delay delivery but never lose the notification.
    created_at = models.DateTimeField(default=timezone.now)
    next_attempt_at = models.DateTimeField(null=True, blank=True)
    locked_until = models.DateTimeField(null=True, blank=True)
    last_attempt_at = models.DateTimeField(null=True, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    # Exception class name only; never store provider responses or content.
    last_error = models.CharField(max_length=120, blank=True, default="")

    class Meta:
        indexes = (
            models.Index(
                fields=["channel", "state", "next_attempt_at"], name="email_outbox_due"
            ),
        )
        constraints = (
            models.UniqueConstraint(
                fields=["event", "recipient", "channel"],
                name="one_delivery_per_channel",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    channel__in=Channel.values, state__in=DeliveryState.values
                ),
                name="known_delivery_options",
            ),
        )


def resident_updates(user):
    return (
        Notification.objects.filter(
            recipient=user, channel=Channel.IN_APP, event__issue__reported_by=user
        )
        .select_related("event__issue")
        .order_by("-event__created_at", "-pk")
    )


class OverdueReminder(models.Model):
    issue = models.ForeignKey("issues.Issue", on_delete=models.CASCADE)
    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    due_at = models.DateTimeField()
    # 1 = first reminder at the deadline, 2/3 = later escalations.
    level = models.PositiveSmallIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = (
            models.UniqueConstraint(
                fields=["issue", "recipient", "due_at", "level"],
                name="one_deadline_reminder",
            ),
            models.CheckConstraint(
                condition=models.Q(level__range=(1, 3)),
                name="known_escalation_level",
            ),
        )
