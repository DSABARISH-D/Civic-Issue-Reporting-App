import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone


class AuditLog(models.Model):
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True
    )
    issue = models.ForeignKey(
        "issues.Issue", on_delete=models.PROTECT, null=True, blank=True
    )
    action = models.CharField(max_length=80)
    target_id = models.CharField(max_length=100)
    reason = models.TextField(blank=True)
    request_id = models.UUIDField(default=uuid.uuid4, db_index=True)
    created_at = models.DateTimeField(default=timezone.now)
