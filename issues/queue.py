from django.db.models import Case, Exists, OuterRef, Q, Subquery, When
from django.utils import timezone
from rest_framework import serializers
from rest_framework.permissions import BasePermission

from accounts.models import User
from config.serializers import InputSerializer
from notifications.models import OverdueReminder

from .models import OPEN_STATUSES, Assignment, Issue, Priority, Status
from .serializers import ReportSummary


def can_view_queue(user):
    if not user.is_authenticated or not user.is_active:
        return False
    if user.role == User.Role.ADMIN:
        return True
    return (
        user.role in (User.Role.OFFICER, User.Role.WORKER)
        and user.department_id is not None
        and user.department.is_active
    )


class QueueAccess(BasePermission):
    def has_permission(self, request, view):
        return can_view_queue(request.user)


class QueueFilters(InputSerializer):
    ticket_number = serializers.CharField(max_length=28, required=False)
    department = serializers.SlugField(max_length=50, required=False)
    ward = serializers.SlugField(max_length=50, required=False)
    category = serializers.SlugField(max_length=50, required=False)
    status = serializers.ChoiceField(choices=Status.choices, required=False)
    priority = serializers.ChoiceField(choices=Priority.choices, required=False)
    overdue = serializers.BooleanField(required=False)
    unassigned = serializers.BooleanField(required=False)
    page = serializers.IntegerField(min_value=1, required=False)
    page_size = serializers.IntegerField(min_value=1, max_value=100, required=False)


def suggested_department(issue):
    team = issue.category.default_department
    if issue.ward_id and team and team.is_active:
        return team
    return None


def queue_items(user):
    now = timezone.now()
    reminders = OverdueReminder.objects.filter(
        issue_id=OuterRef("pk"), recipient_id=user.pk, due_at=OuterRef("due_at")
    )
    current = Assignment.objects.filter(
        issue_id=OuterRef("pk"),
        department_id=OuterRef("department_id"),
        ended_at=None,
        started_at__lte=now,
    )
    return (
        Issue.objects.visible_to(user)
        .select_related("department", "category__default_department", "ward")
        .annotate(
            assigned_to=Subquery(current.values("worker_id")[:1]),
            overdue=Q(status__in=OPEN_STATUSES, due_at__isnull=False, due_at__lt=now),
            reminded=Q(overdue=True) & Exists(reminders),
        )
        .alias(
            urgency=Case(
                When(priority=Priority.CRITICAL, then=0),
                When(priority=Priority.HIGH, then=1),
                When(priority=Priority.MEDIUM, then=2),
                default=3,
            )
        )
        .order_by("-overdue", "urgency", "due_at", "created_at", "id")
    )


def filtered_queue(user, params):
    form = QueueFilters(data=params)
    form.is_valid(raise_exception=True)
    fields = form.validated_data
    reports = queue_items(user)
    department = fields.get("department")
    if department == "unrouted":
        reports = reports.filter(department=None)
    elif department:
        reports = reports.filter(department__code=department)
    if "unassigned" in fields:
        reports = reports.filter(assigned_to__isnull=fields["unassigned"])
    if "ward" in fields:
        reports = reports.filter(ward__code=fields["ward"])
    if "category" in fields:
        reports = reports.filter(category__slug=fields["category"])
    for key in ("ticket_number", "status", "priority", "overdue"):
        if key in fields:
            reports = reports.filter(**{key: fields[key]})
    return reports, fields


class QueueItem(ReportSummary):
    ward = serializers.CharField(source="ward.name", allow_null=True)
    department = serializers.CharField(source="department.name", allow_null=True)
    department_id = serializers.UUIDField(allow_null=True)
    assigned_to = serializers.UUIDField(allow_null=True)
    overdue = serializers.BooleanField()
    reminded = serializers.BooleanField()
    suggested_department_id = serializers.SerializerMethodField()

    class Meta(ReportSummary.Meta):
        fields = (
            *ReportSummary.Meta.fields,
            "ward",
            "department",
            "department_id",
            "assigned_to",
            "overdue",
            "reminded",
            "due_at",
            "suggested_department_id",
        )

    def get_suggested_department_id(self, issue):
        if self.context["user"].role == User.Role.ADMIN:
            team = suggested_department(issue)
            if team:
                return team.pk
        return None
