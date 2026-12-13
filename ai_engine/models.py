from django.db import models
from django.utils import timezone


class AIAnalysis(models.Model):
    class Task(models.TextChoices):
        CATEGORY = "category", "Category"
        DUPLICATE = "duplicate", "Duplicate"
        PRIORITY = "priority", "Priority"

    class Decision(models.TextChoices):
        PENDING = "pending", "Pending"
        ACCEPTED = "accepted", "Accepted"
        REJECTED = "rejected", "Rejected"

    issue = models.ForeignKey(
        "issues.Issue", related_name="analyses", on_delete=models.PROTECT
    )
    task = models.CharField(max_length=16, choices=Task)
    model_version = models.CharField(max_length=100)
    suggestion = models.JSONField()
    confidence = models.DecimalField(
        max_digits=6, decimal_places=5, null=True, blank=True
    )
    decision = models.CharField(
        max_length=10, choices=Decision, default=Decision.PENDING
    )
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = (
            models.CheckConstraint(
                condition=models.Q(confidence__range=(0, 1)),
                name="confidence_zero_to_one",
            ),
        )
