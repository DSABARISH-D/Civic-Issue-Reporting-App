"""Creating notifications.

Callers run inside the transaction that writes the status event, so the
in-app row and the email outbox row commit or roll back together with
the event. Email itself is sent later by the delivery worker; a mail
provider outage can never fail a resident's submission or a staff
action.
"""

from django.conf import settings

from .models import Channel, Notification


def notify_reporter(event, recipient_id):
    """Record an in-app update and, if enabled, queue an email copy."""
    Notification.objects.create(
        event=event, recipient_id=recipient_id, channel=Channel.IN_APP
    )
    if getattr(settings, "NOTIFICATION_EMAIL_ENABLED", False):
        # get_or_create plus the unique constraint keep retries of the
        # surrounding action from queueing a second email for one event.
        Notification.objects.get_or_create(
            event=event, recipient_id=recipient_id, channel=Channel.EMAIL
        )
