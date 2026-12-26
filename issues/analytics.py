"""Ward and department analytics for municipal staff.

Aggregates only: this module never returns report text, reporter details,
addresses or coordinates. A municipal administrator sees every report. A
department officer sees only reports routed to their own active department,
including in the ward breakdown, so a ward total can never leak another
department's workload to an officer. Workers and citizens get no access:
a worker's visibility is limited to current assignments, which is narrower
than a department summary.
"""

from datetime import datetime, time, timedelta

from django.db.models import Avg, Count, F, Q
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied

from accounts.models import User
from departments.models import Category, Department, Ward

from .analytics_core import merge_groups, shape_metrics
from .models import OPEN_STATUSES, Issue, Priority, Status

RESOLVED_STATUSES = (Status.RESOLVED, Status.CLOSED)
MAX_RANGE_DAYS = 366


def can_view_analytics(user):
    if not user.is_authenticated or not user.is_active:
        return False
    if user.role == User.Role.ADMIN:
        return True
    return (
        user.role == User.Role.OFFICER
        and user.department_id is not None
        and user.department.is_active
    )


def scoped_issues(user, *, department=None, ward=None, date_from=None, date_to=None):
    """Reports the user may aggregate, with optional filters applied.

    ``department``/``ward`` are codes; ``department="unrouted"`` and
    ``ward="unknown"`` select reports without one. An officer asking for
    any department other than their own is refused outright instead of
    silently receiving a different scope than they asked for.
    """
    reports = Issue.objects.all()
    if user.role == User.Role.OFFICER:
        if department and department != user.department.code:
            raise PermissionDenied(
                "Officers can only view analytics for their own department."
            )
        reports = reports.filter(
            department_id=user.department_id, department__is_active=True
        )
    elif department == "unrouted":
        reports = reports.filter(department__isnull=True)
    elif department:
        reports = reports.filter(department__code=department)
    if ward == "unknown":
        reports = reports.filter(ward__isnull=True)
    elif ward:
        reports = reports.filter(ward__code=ward)
    tz = timezone.get_current_timezone()
    if date_from:
        start = datetime.combine(date_from, time.min, tzinfo=tz)
        reports = reports.filter(created_at__gte=start)
    if date_to:
        # Inclusive end date: everything before the next local midnight.
        end = datetime.combine(date_to + timedelta(days=1), time.min, tzinfo=tz)
        reports = reports.filter(created_at__lt=end)
    return reports


def _metrics(now):
    """Aggregate expressions shared by the overall and grouped summaries."""
    return {
        "total": Count("id"),
        "open": Count("id", filter=Q(status__in=OPEN_STATUSES)),
        "resolved": Count("id", filter=Q(status__in=RESOLVED_STATUSES)),
        "rejected": Count("id", filter=Q(status=Status.REJECTED)),
        "duplicate": Count("id", filter=Q(status=Status.DUPLICATE)),
        "overdue": Count(
            "id",
            filter=Q(status__in=OPEN_STATUSES, due_at__isnull=False, due_at__lt=now),
        ),
        "feedback_count": Count("feedback"),
        "avg_rating": Avg("feedback__rating"),
        "avg_resolution": Avg(
            F("resolved_at") - F("created_at"),
            filter=Q(resolved_at__isnull=False, resolved_at__gte=F("created_at")),
        ),
    }


def _grouped(reports, now, *fields):
    return list(reports.values(*fields).annotate(**_metrics(now)))


def build_summary(user, *, department=None, ward=None, date_from=None, date_to=None):
    """Full analytics payload for one user and filter set."""
    now = timezone.now()
    reports = scoped_issues(
        user, department=department, ward=ward, date_from=date_from, date_to=date_to
    )
    if user.role == User.Role.OFFICER:
        departments = [{"code": user.department.code, "name": user.department.name}]
    else:
        departments = [
            {"code": team.code, "name": team.name}
            for team in Department.objects.order_by("name")
        ]
        departments.append({"code": "unrouted", "name": "Unrouted"})
    department_rows = [
        {
            **row,
            "code": row["department__code"] or "unrouted",
        }
        for row in _grouped(reports, now, "department__code")
    ]
    wards = [
        {"code": area.code, "name": area.name} for area in Ward.objects.order_by("name")
    ]
    wards.append({"code": "unknown", "name": "Unknown ward"})
    ward_rows = [
        {**row, "code": row["ward__code"] or "unknown"}
        for row in _grouped(reports, now, "ward__code")
    ]
    categories = [
        {"code": category.slug, "name": category.name_en}
        for category in Category.objects.order_by("slug")
    ]
    category_rows = [
        {**row, "code": row["category__slug"]}
        for row in _grouped(reports, now, "category__slug")
    ]
    return {
        "generated_at": now.isoformat(),
        "scope": {
            "role": user.role,
            "department": user.department.code
            if user.role == User.Role.OFFICER
            else department,
            "ward": ward,
            "date_from": date_from.isoformat() if date_from else None,
            "date_to": date_to.isoformat() if date_to else None,
        },
        "overall": shape_metrics(reports.aggregate(**_metrics(now))),
        "by_department": merge_groups(departments, department_rows, key="code"),
        "by_ward": merge_groups(wards, ward_rows, key="code"),
        "by_category": merge_groups(categories, category_rows, key="code"),
        "by_status": merge_groups(
            [{"code": value, "name": label} for value, label in Status.choices],
            [
                {**row, "code": row["status"]}
                for row in _grouped(reports, now, "status")
            ],
            key="code",
        ),
        "by_priority": merge_groups(
            [{"code": value, "name": label} for value, label in Priority.choices],
            [
                {**row, "code": row["priority"]}
                for row in _grouped(reports, now, "priority")
            ],
            key="code",
        ),
    }


