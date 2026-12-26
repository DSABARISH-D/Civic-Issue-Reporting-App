from django.db import migrations, models
from django.db.models import Q


class Migration(migrations.Migration):
    dependencies = [("issues", "0004_check_issue_records")]

    operations = [
        migrations.AddIndex(
            model_name="issue",
            index=models.Index(fields=["status", "-created_at"], name="status_recent"),
        ),
        migrations.AddIndex(
            model_name="issue",
            index=models.Index(fields=["category", "status"], name="category_status"),
        ),
        migrations.AddIndex(
            model_name="issue",
            index=models.Index(fields=["ward", "status"], name="ward_status"),
        ),
        migrations.AddIndex(
            model_name="issue",
            index=models.Index(
                condition=Q(resolved_at__isnull=False),
                fields=["resolved_at"],
                name="resolved_recent",
            ),
        ),
    ]
