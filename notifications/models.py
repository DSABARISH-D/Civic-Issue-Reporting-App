from django.conf import settings
from django.db import models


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

    class Meta:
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
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = (
            models.UniqueConstraint(
                fields=["issue", "recipient", "due_at"], name="one_deadline_reminder"
            ),
        )
