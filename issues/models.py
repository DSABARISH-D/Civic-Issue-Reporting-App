import uuid

from django.conf import settings
from django.contrib.gis.db import models
from django.contrib.gis.measure import D
from django.db.models import F, Q
from django.utils import timezone

from accounts.models import User
from departments.models import Category, Department, Ward


class Status(models.TextChoices):
    SUBMITTED = "submitted", "Submitted"
    UNDER_REVIEW = "under_review", "Under review"
    VERIFIED = "verified", "Verified"
    ASSIGNED = "assigned", "Assigned"
    IN_PROGRESS = "in_progress", "In progress"
    RESOLVED = "resolved", "Resolved"
    CLOSED = "closed", "Closed"
    REJECTED = "rejected", "Rejected"
    DUPLICATE = "duplicate", "Duplicate"


OPEN_STATUSES = (
    Status.SUBMITTED,
    Status.UNDER_REVIEW,
    Status.VERIFIED,
    Status.ASSIGNED,
    Status.IN_PROGRESS,
)


class Priority(models.TextChoices):
    LOW = "low", "Low"
    MEDIUM = "medium", "Medium"
    HIGH = "high", "High"
    CRITICAL = "critical", "Critical"


class IssueQuerySet(models.QuerySet):
    def visible_to(self, user):
        """Limit private records. Public summaries use a separate, redacted view."""
        if not user.is_authenticated or not user.is_active:
            return self.none()
        if user.role == User.Role.CITIZEN:
            return self.filter(reported_by=user)
        if user.role == User.Role.ADMIN:
            return self
        if user.role not in (User.Role.OFFICER, User.Role.WORKER):
            return self.none()

        team = self.filter(department_id=user.department_id, department__is_active=True)
        if user.role == User.Role.OFFICER:
            return team
        return team.filter(
            assignments__worker=user,
            assignments__department_id=user.department_id,
            assignments__started_at__lte=timezone.now(),
            assignments__ended_at__isnull=True,
        )

    def nearby(self, point, radius_m):
        """Filter the current queryset by distance. Callers control visibility."""
        return self.filter(location__dwithin=(point, D(m=radius_m)))


class Issue(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    ticket_number = models.CharField(
        max_length=28,
        unique=True,
        editable=False,
        db_default=models.Func(
            function="next_civic_ticket", output_field=models.CharField()
        ),
    )
    reported_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    category = models.ForeignKey(Category, on_delete=models.PROTECT)
    title = models.CharField(max_length=120)
    description = models.CharField(max_length=2000)
    location = models.PointField(srid=4326, geography=True)
    address = models.CharField(max_length=500, blank=True)
    accuracy_m = models.FloatField(null=True, blank=True)
    ward = models.ForeignKey(Ward, on_delete=models.PROTECT, null=True, blank=True)
    department = models.ForeignKey(
        Department, on_delete=models.PROTECT, null=True, blank=True
    )
    priority = models.CharField(max_length=8, choices=Priority, default=Priority.MEDIUM)
    status = models.CharField(max_length=16, choices=Status, default=Status.SUBMITTED)
    duplicate_of = models.ForeignKey(
        "self",
        on_delete=models.PROTECT,
        related_name="duplicates",
        null=True,
        blank=True,
    )
    is_public = models.BooleanField(default=False)
    submission_key = models.UUIDField()
    request_hash = models.CharField(max_length=64)
    version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)
    due_at = models.DateTimeField(null=True, blank=True)
    resolved_at = models.DateTimeField(null=True, blank=True)

    objects = IssueQuerySet.as_manager()

    class Meta:
        indexes = (
            models.Index(
                fields=["reported_by", "-created_at", "-id"], name="reporter_tickets"
            ),
            models.Index(fields=["department", "status"], name="department_queue"),
            models.Index(
                fields=["due_at"],
                name="open_deadlines",
                condition=Q(status__in=OPEN_STATUSES, due_at__isnull=False),
            ),
            # Analytics and queue filters group/filter by these pairs;
            # without them every summary is a sequential scan as data grows.
            models.Index(fields=["status", "-created_at"], name="status_recent"),
            models.Index(fields=["category", "status"], name="category_status"),
            models.Index(fields=["ward", "status"], name="ward_status"),
            models.Index(
                fields=["resolved_at"],
                name="resolved_recent",
                condition=Q(resolved_at__isnull=False),
            ),
        )
        constraints = (
            models.UniqueConstraint(
                fields=["reported_by", "submission_key"], name="unique_submission"
            ),
            models.CheckConstraint(
                condition=Q(version__gte=1), name="positive_ticket_version"
            ),
            models.CheckConstraint(
                condition=Q(status__in=Status.values), name="known_status"
            ),
            models.CheckConstraint(
                condition=Q(priority__in=Priority.values), name="known_priority"
            ),
            models.CheckConstraint(
                condition=Q(accuracy_m__gte=0), name="nonnegative_accuracy"
            ),
            models.CheckConstraint(
                condition=~Q(title__regex=r"^\s|\s$|^$")
                & ~Q(description__regex=r"^\s|\s$|^$"),
                name="trimmed_ticket_text",
            ),
            models.CheckConstraint(
                condition=Q(request_hash__regex="^[0-9a-f]{64}$"),
                name="valid_request_hash",
            ),
            models.CheckConstraint(
                condition=Q(ticket_number__regex="^CIV-[0-9]{4}-[0-9]{6,}$"),
                name="valid_ticket_number",
            ),
            models.CheckConstraint(
                condition=Q(status=Status.DUPLICATE, duplicate_of__isnull=False)
                | (~Q(status=Status.DUPLICATE) & Q(duplicate_of__isnull=True)),
                name="duplicate_requires_original",
            ),
            models.CheckConstraint(
                condition=~Q(duplicate_of=F("pk")), name="no_self_duplicate"
            ),
        )

    def __str__(self):
        return str(self.ticket_number)


class IssueImage(models.Model):
    issue = models.ForeignKey(Issue, related_name="images", on_delete=models.CASCADE)
    object_key = models.CharField(max_length=512, unique=True)
    content_type = models.CharField(max_length=32)
    byte_count = models.PositiveIntegerField()
    checksum = models.CharField(max_length=64)
    position = models.PositiveSmallIntegerField()

    class Meta:
        ordering = ("position",)
        constraints = (
            models.UniqueConstraint(
                fields=["issue", "position"], name="unique_image_position"
            ),
            models.CheckConstraint(
                condition=Q(position__range=(1, 3)), name="three_image_slots"
            ),
            models.CheckConstraint(
                condition=Q(byte_count__range=(1, 5 * 1024 * 1024)),
                name="image_size_limit",
            ),
            models.CheckConstraint(
                condition=Q(content_type__in=["image/jpeg", "image/png", "image/webp"]),
                name="allowed_image_type",
            ),
        )


class Assignment(models.Model):
    issue = models.ForeignKey(
        Issue, related_name="assignments", on_delete=models.PROTECT
    )
    department = models.ForeignKey(Department, on_delete=models.PROTECT)
    worker = models.ForeignKey(
        settings.AUTH_USER_MODEL, related_name="jobs", on_delete=models.PROTECT
    )
    assigned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="assignments_made",
        on_delete=models.PROTECT,
    )
    started_at = models.DateTimeField(default=timezone.now)
    ended_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = (
            models.UniqueConstraint(
                fields=["issue"],
                condition=Q(ended_at__isnull=True),
                name="one_open_assignment",
            ),
            models.CheckConstraint(
                condition=Q(ended_at__gte=F("started_at")), name="assignment_time_order"
            ),
        )


class StatusHistory(models.Model):
    issue = models.ForeignKey(Issue, related_name="history", on_delete=models.PROTECT)
    version = models.PositiveIntegerField()
    previous_status = models.CharField(
        max_length=16, choices=Status, null=True, blank=True
    )
    status = models.CharField(max_length=16, choices=Status)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    public_note = models.TextField(blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ("version",)
        constraints = (
            models.UniqueConstraint(
                fields=["issue", "version"], name="unique_history_version"
            ),
            models.CheckConstraint(
                condition=Q(
                    version=1, previous_status__isnull=True, status=Status.SUBMITTED
                )
                | Q(
                    version__gt=1,
                    previous_status__isnull=False,
                    previous_status__in=Status.values,
                    status__in=Status.values,
                ),
                name="valid_history_event",
            ),
        )


class ResolutionEvidence(models.Model):
    event = models.ForeignKey(
        StatusHistory, related_name="evidence", on_delete=models.PROTECT
    )
    worker = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    repair_note = models.TextField()
    object_key = models.CharField(max_length=512, unique=True)
    uploaded_at = models.DateTimeField(default=timezone.now)


class Comment(models.Model):
    issue = models.ForeignKey(Issue, related_name="comments", on_delete=models.PROTECT)
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    text = models.TextField()
    staff_only = models.BooleanField(default=True)
    created_at = models.DateTimeField(default=timezone.now)


class IssueVote(models.Model):
    issue = models.ForeignKey(Issue, related_name="votes", on_delete=models.CASCADE)
    citizen = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = (
            models.UniqueConstraint(
                fields=["issue", "citizen"], name="one_vote_per_citizen"
            ),
        )


class Feedback(models.Model):
    issue = models.OneToOneField(Issue, on_delete=models.PROTECT)
    reporter = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    rating = models.PositiveSmallIntegerField()
    comment = models.TextField(blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = (
            models.CheckConstraint(
                condition=Q(rating__range=(1, 5)), name="rating_one_to_five"
            ),
        )
