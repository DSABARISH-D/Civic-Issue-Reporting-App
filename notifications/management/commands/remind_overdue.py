from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from accounts.models import User
from audit.models import AuditLog
from issues.models import OPEN_STATUSES, Issue
from notifications.models import OverdueReminder
from notifications.policy import escalation_level


def recipients(issue, now, level=1):
    """Who is flagged at each escalation level.

    Level 1 (deadline passed): assigned worker and department officers,
    or administrators when nobody is assigned. Level 2 (24h overdue)
    adds administrators. Level 3 (72h overdue) also adds the
    department officers even when no worker is assigned. Escalation
    only widens who sees the flag; it never changes priority, status
    or assignment by itself.
    """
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
    officers = Q(role=User.Role.OFFICER, department_id=issue.department_id)
    admins = Q(role=User.Role.ADMIN)
    if worker:
        scope = Q(pk=worker.worker_id) | officers
    else:
        scope = admins
    if level >= 2:
        scope |= admins
    if level >= 3 and issue.department_id:
        scope |= officers
    return active.filter(scope)


class Command(BaseCommand):
    help = (
        "Flag overdue tickets in the responsible staff queues, "
        "escalating at 24 and 72 hours overdue. Idempotent: running it "
        "again creates no duplicate reminders for the same deadline "
        "and level, so it is safe on any schedule."
    )

    def handle(self, *args, **options):
        now = timezone.now()
        overdue = Issue.objects.filter(status__in=OPEN_STATUSES, due_at__lt=now)
        count = 0
        escalations = 0
        for pk in overdue.values_list("pk", flat=True).iterator():
            with transaction.atomic():
                # Recheck status and deadline if a repair finished during this run.
                issue = overdue.select_for_update().filter(pk=pk).first()
                if issue is None:
                    continue
                # Only the current level is recorded. If the job did not
                # run for days, the ticket goes straight to its current
                # escalation instead of replaying every missed level.
                level = escalation_level(issue.due_at, now)
                if level == 0:
                    continue
                for user in recipients(issue, now, level):
                    reminder, created = OverdueReminder.objects.get_or_create(
                        issue=issue,
                        recipient=user,
                        due_at=issue.due_at,
                        level=level,
                    )
                    if created:
                        AuditLog.objects.create(
                            issue=issue,
                            action=(
                                "overdue_reminder"
                                if level == 1
                                else "overdue_escalation"
                            ),
                            target_id=str(reminder.pk),
                            reason=f"level={level}",
                        )
                        count += 1
                        if level > 1:
                            escalations += 1
        self.stdout.write(
            f"New overdue reminders: {count} (escalations: {escalations})"
        )
