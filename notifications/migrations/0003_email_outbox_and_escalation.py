import django.utils.timezone
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("notifications", "0002_overdue_reminders"),
    ]

    operations = [
        migrations.AddField(
            model_name="notification",
            name="created_at",
            field=models.DateTimeField(default=django.utils.timezone.now),
        ),
        migrations.AddField(
            model_name="notification",
            name="last_attempt_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="notification",
            name="last_error",
            field=models.CharField(blank=True, default="", max_length=120),
        ),
        migrations.AddField(
            model_name="notification",
            name="locked_until",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="notification",
            name="next_attempt_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="notification",
            name="sent_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddIndex(
            model_name="notification",
            index=models.Index(
                fields=["channel", "state", "next_attempt_at"],
                name="email_outbox_due",
            ),
        ),
        migrations.RemoveConstraint(
            model_name="overduereminder",
            name="one_deadline_reminder",
        ),
        migrations.AddField(
            model_name="overduereminder",
            name="level",
            field=models.PositiveSmallIntegerField(default=1),
        ),
        migrations.AddConstraint(
            model_name="overduereminder",
            constraint=models.UniqueConstraint(
                fields=("issue", "recipient", "due_at", "level"),
                name="one_deadline_reminder",
            ),
        ),
        migrations.AddConstraint(
            model_name="overduereminder",
            constraint=models.CheckConstraint(
                condition=models.Q(("level__range", (1, 3))),
                name="known_escalation_level",
            ),
        ),
    ]
