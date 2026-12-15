from django.conf import settings
from django.http import Http404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied, ValidationError

from accounts.models import User

from .models import OPEN_STATUSES, Feedback, ResolutionEvidence, Status
from .photos import store_photo
from .routing import Conflict, TicketChange, active_team
from .serializers import PhotoInput, ReportText

REPAIR_ROLES = (User.Role.ADMIN, User.Role.OFFICER, User.Role.WORKER)


def current_assignment(issue, actor):
    active_team(issue.department_id)
    assignment = (
        issue.assignments.select_for_update(of=("self",))
        .filter(
            department_id=issue.department_id,
            ended_at=None,
            started_at__lte=timezone.now(),
            worker__role=User.Role.WORKER,
            worker__department_id=issue.department_id,
            worker__is_active=True,
        )
        .first()
    )
    if not assignment:
        raise Conflict("Assign an active worker before recording repairs.")
    if actor.role == User.Role.WORKER and assignment.worker_id != actor.pk:
        raise Http404
    return assignment


def end_assignment(issue):
    issue.assignments.filter(ended_at=None).update(ended_at=timezone.now())


class ChangeStatus(TicketChange):
    status = serializers.ChoiceField(choices=Status.choices)
    reason = ReportText(max_length=500, required=False)

    @property
    def roles(self):
        target = self.validated_data["status"]
        if target == Status.IN_PROGRESS:
            return REPAIR_ROLES
        if target == Status.CLOSED:
            return (User.Role.CITIZEN, User.Role.ADMIN)
        return (User.Role.ADMIN,)

    def apply(self, issue, actor):
        target = self.validated_data["status"]
        reason = self.validated_data.get("reason")
        if target == Status.CLOSED and actor.role == User.Role.ADMIN:
            if not settings.ALLOW_ADMIN_CLOSURE:
                raise PermissionDenied("The reporter must confirm this repair.")
            if not reason:
                raise ValidationError({"reason": "Explain the closure."})

        match issue.status, target:
            case Status.SUBMITTED, Status.UNDER_REVIEW:
                action = "review_started"
            case Status.UNDER_REVIEW, Status.REJECTED:
                if not reason:
                    raise ValidationError({"reason": "Give the reporter a reason."})
                self.public_note = reason
                action = "issue_rejected"
            case Status.ASSIGNED, Status.IN_PROGRESS:
                current_assignment(issue, actor)
                action = "work_started"
            case Status.RESOLVED, Status.CLOSED:
                end_assignment(issue)
                self.public_note = reason or ""
                action = "issue_closed"
            case _:
                raise Conflict("This status change is not allowed.")
        issue.status = target
        return {action: issue.pk}


class Resolve(TicketChange, PhotoInput):
    roles = REPAIR_ROLES
    repair_note = ReportText(max_length=2000)
    images = serializers.ListField(
        child=serializers.FileField(), allow_empty=False, max_length=3
    )

    def apply(self, issue, actor):
        if issue.status != Status.IN_PROGRESS:
            raise Conflict("Start work before submitting a repair.")
        self.assignment = current_assignment(issue, actor)
        self.public_note = self.validated_data["repair_note"]
        issue.status = Status.RESOLVED
        issue.resolved_at = timezone.now()
        return {"issue_resolved": issue.pk}

    def save_evidence(self, event, cleanup):
        for photo in self.validated_data["images"]:
            ResolutionEvidence.objects.create(
                event=event,
                worker_id=self.assignment.worker_id,
                repair_note=self.public_note,
                object_key=store_photo(photo, "repairs", cleanup),
            )


class Reopen(TicketChange):
    roles = (User.Role.CITIZEN, User.Role.ADMIN)
    reason = ReportText(max_length=500)

    def apply(self, issue, actor):
        if issue.status not in (Status.RESOLVED, Status.CLOSED):
            raise Conflict("Only resolved or closed repairs can be reopened.")
        end_assignment(issue)
        issue.resolved_at = None
        issue.status = Status.UNDER_REVIEW
        self.public_note = self.validated_data["reason"]
        return {"issue_reopened": issue.pk}


class Duplicate(TicketChange):
    original_id = serializers.UUIDField()
    reason = ReportText(max_length=500)

    def lock_ticket(self, reports, pk):
        original_id = self.validated_data["original_id"]
        # Opposite links must lock the same two rows in the same order.
        tickets = {
            row.pk: row
            for row in reports.filter(pk__in=[pk, original_id]).order_by("pk")
        }
        if pk not in tickets:
            raise Http404
        if original_id == pk or original_id not in tickets:
            raise ValidationError({"original_id": "Select another open ticket."})
        self.original = tickets[original_id]
        return tickets[pk]

    def apply(self, issue, actor):
        if issue.status != Status.UNDER_REVIEW:
            raise Conflict("Only reports under review can be marked as duplicates.")
        if self.original.status not in OPEN_STATUSES or issue.duplicates.exists():
            raise Conflict(
                "Link directly to an open original without creating a chain."
            )
        issue.status = Status.DUPLICATE
        issue.duplicate_of = self.original
        self.public_note = "Work is tracked on a matching report."
        return {"duplicate_linked": self.original.pk}


class RateRepair(TicketChange):
    roles = (User.Role.CITIZEN,)
    rating = serializers.IntegerField(min_value=1, max_value=5)
    comment = ReportText(max_length=1000, allow_blank=True, required=False)

    def apply(self, issue, actor):
        if issue.status != Status.CLOSED:
            raise Conflict("Close the repair before rating it.")
        if Feedback.objects.filter(issue=issue).exists():
            raise Conflict("This ticket already has feedback.")
        feedback = Feedback.objects.create(
            issue=issue,
            reporter=actor,
            rating=self.validated_data["rating"],
            comment=self.validated_data.get("comment", ""),
        )
        return {"repair_rated": feedback.pk}
