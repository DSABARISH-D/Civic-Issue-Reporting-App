from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from accounts.models import User
from audit.models import AuditLog
from issues.models import OPEN_STATUSES, Issue
from notifications.models import OverdueReminder


def recipients(issue, now):
    active = User.objects.filter(is_active=True)
    worker = issue.assignments.filter(
        ended_at=None,
        started_at__lte=now,
        department_id=issue.department_id,
        department__is_active=True,
        worker__department_id=issue.department_id,
        worker__role=User.Role.WORKER,
        worker__is_active=True,
    ).first()
    if not worker:
        return active.filter(role=User.Role.ADMIN)
    return active.filter(
        Q(pk=worker.worker_id)
        | Q(role=User.Role.OFFICER, department_id=issue.department_id)
    )


class Command(BaseCommand):
    help = "Flag overdue tickets in the responsible staff queues."

    def handle(self, *args, **options):
        now = timezone.now()
        overdue = Issue.objects.filter(status__in=OPEN_STATUSES, due_at__lt=now)
        count = 0
        for pk in overdue.values_list("pk", flat=True).iterator():
            with transaction.atomic():
                # Recheck status and deadline if a repair finished during this run.
                issue = overdue.select_for_update().filter(pk=pk).first()
                if issue is None:
                    continue
                for user in recipients(issue, now):
                    reminder, created = OverdueReminder.objects.get_or_create(
                        issue=issue, recipient=user, due_at=issue.due_at
                    )
                    if created:
                        AuditLog.objects.create(
                            issue=issue,
                            action="overdue_reminder",
                            target_id=str(reminder.pk),
                        )
                        count += 1
        self.stdout.write(f"New overdue reminders: {count}")
