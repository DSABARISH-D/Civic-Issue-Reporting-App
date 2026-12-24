from contextlib import ExitStack

from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError

from accounts.models import User
from audit.models import AuditLog
from config.serializers import InputSerializer
from departments.models import Department
from notifications.models import Channel, Notification

from .models import OPEN_STATUSES, Assignment, Issue, Priority, Status, StatusHistory
from .serializers import ReportText
from .urgency import suggest_for_issue


class Conflict(APIException):
    status_code = 409
    default_code = "ticket_conflict"
    default_detail = "This ticket changed. Refresh the queue and try again."


class TicketChange(InputSerializer):
    version = serializers.IntegerField(min_value=1)
    roles = (User.Role.ADMIN,)
    public_note = ""

    def lock_ticket(self, reports, pk):
        return get_object_or_404(reports, pk=pk)


class Route(TicketChange):
    department_id = serializers.UUIDField()
    due_at = serializers.DateTimeField(required=False, allow_null=True)
    reason = ReportText(max_length=500, required=False)

    def apply(self, issue, actor):
        if issue.status not in (Status.SUBMITTED, Status.UNDER_REVIEW, Status.VERIFIED):
            raise Conflict("Route the ticket before assigning a worker.")
        team = active_team(self.validated_data["department_id"])
        due_at = self.validated_data.get("due_at", issue.due_at)
        changes = {}
        if issue.department_id != team.pk:
            issue.department = team
            changes["department_routed"] = team.pk
        if issue.due_at != due_at:
            issue.due_at = due_at
            changes["deadline_changed"] = due_at.isoformat() if due_at else "cleared"
        if not changes:
            raise Conflict("This route and deadline are already set.")
        return changes


class Verify(TicketChange):
    roles = (User.Role.ADMIN, User.Role.OFFICER)
    note = ReportText(max_length=500, required=False)

    def apply(self, issue, actor):
        if issue.status != Status.UNDER_REVIEW or not issue.department_id:
            raise Conflict("Review and route the ticket before verification.")
        active_team(issue.department_id)
        issue.status = Status.VERIFIED
        return {"issue_verified": issue.pk}


class Assign(TicketChange):
    roles = (User.Role.ADMIN, User.Role.OFFICER)
    department_id = serializers.UUIDField()
    worker_id = serializers.UUIDField()
    reason = ReportText(max_length=500, required=False)

    def apply(self, issue, actor):
        if issue.status not in (Status.VERIFIED, Status.ASSIGNED, Status.IN_PROGRESS):
            raise Conflict("Verify the ticket before assigning a worker.")
        if self.validated_data["department_id"] != issue.department_id:
            raise ValidationError({"department_id": "Use the ticket's department."})
        team = active_team(issue.department_id)
        current = issue.assignments.select_for_update().filter(ended_at=None).first()
        if current:
            if actor.role != User.Role.ADMIN:
                raise PermissionDenied("Only an administrator can replace a worker.")
            if not self.validated_data.get("reason"):
                raise ValidationError({"reason": "Explain the reassignment."})
            if current.worker_id == self.validated_data["worker_id"]:
                raise Conflict("This worker already has the ticket.")
        elif issue.status != Status.VERIFIED:
            raise Conflict("This job has no current assignment.")

        worker = (
            User.objects.select_for_update(no_key=True)
            .filter(
                pk=self.validated_data["worker_id"],
                department=team,
                is_active=True,
                role=User.Role.WORKER,
            )
            .first()
        )
        if worker is None:
            raise ValidationError(
                {"worker_id": "Choose an active worker from the department."}
            )

        now = timezone.now()
        if current:
            current.ended_at = now
            current.save(update_fields=["ended_at"])
        else:
            issue.status = Status.ASSIGNED
        assignment = Assignment.objects.create(
            issue=issue,
            department=team,
            worker=worker,
            assigned_by=actor,
            started_at=now,
        )
        action = "worker_reassigned" if current else "worker_assigned"
        return {action: assignment.pk}


class ChangePriority(TicketChange):
    priority = serializers.ChoiceField(choices=Priority.choices)
    reason = ReportText(max_length=500)

    def apply(self, issue, actor):
        if issue.status not in OPEN_STATUSES:
            raise Conflict("Only open tickets can change priority.")
        if issue.priority == self.validated_data["priority"]:
            raise Conflict("This priority is already set.")
        # Recompute the suggestion server-side so the audit trail shows
        # what was suggested at decision time, whatever the client sent.
        suggestion = suggest_for_issue(issue)
        issue.priority = self.validated_data["priority"]
        outcome = (
            "priority_suggestion_accepted"
            if issue.priority == suggestion["suggested_priority"]
            else "priority_suggestion_overridden"
        )
        return {
            "priority_changed": issue.priority,
            outcome: (
                f"suggested={suggestion['suggested_priority']}"
                f";score={suggestion['score']};chosen={issue.priority}"
            ),
        }


def active_team(pk):
    team = Department.objects.select_for_update().filter(pk=pk, is_active=True).first()
    if team is None:
        raise ValidationError({"department_id": "Choose an active department."})
    return team


def change_ticket(*, pk, user, form, request_id):
    with ExitStack() as cleanup:
        with transaction.atomic(durable=True):
            issue = apply_change(pk, user, form, request_id, cleanup)
        cleanup.pop_all()
    return issue


def apply_change(pk, user, form, request_id, cleanup):
    # Recheck the current role and scope after acquiring the locks.
    actor = User.objects.select_for_update(no_key=True).get(pk=user.pk)
    if not actor.is_active or actor.role not in form.roles:
        raise PermissionDenied()
    reports = Issue.objects.visible_to(actor).select_for_update(of=("self",))
    issue = form.lock_ticket(reports, pk)
    data = form.validated_data
    if data["version"] != issue.version:
        raise Conflict()

    previous = issue.status
    changes = form.apply(issue, actor)
    issue.version += 1
    issue.save(
        update_fields=[
            "department",
            "status",
            "priority",
            "due_at",
            "duplicate_of",
            "resolved_at",
            "version",
            "updated_at",
        ]
    )
    for action, target in changes.items():
        AuditLog.objects.create(
            issue=issue,
            actor=actor,
            action=action,
            target_id=str(target),
            reason=data.get("reason", data.get("note", "")),
            request_id=request_id,
        )
    # Internal changes have an audit entry but no public progress event.
    if previous != issue.status:
        event = StatusHistory.objects.create(
            issue=issue,
            actor=actor,
            version=issue.version,
            previous_status=previous,
            status=issue.status,
            public_note=form.public_note,
        )
        if issue.status == Status.RESOLVED:
            form.save_evidence(event, cleanup)
        Notification.objects.create(
            event=event,
            recipient_id=issue.reported_by_id,
            channel=Channel.IN_APP,
        )
    return issue
