import django.db.models.deletion
from django.db import migrations, models


def place_existing_staff(apps, schema_editor):
    database = schema_editor.connection.alias
    User = apps.get_model("accounts", "User")
    Department = apps.get_model("departments", "Department")
    staff = User.objects.using(database).filter(
        role__in=["officer", "worker"], department__isnull=True
    )
    if staff.exists():
        # An older account has no routing information. Never guess its team.
        pending, _ = Department.objects.using(database).get_or_create(
            code="pending-placement",
            is_active=False,
            defaults={"name": "Awaiting department"},
        )
        staff.update(department=pending)


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0001_initial'),
        ('auth', '0012_alter_user_first_name_max_length'),
        ('departments', '0001_initial'),
    ]

    operations = [
        migrations.AddField(
            model_name='user',
            name='department',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, to='departments.department'),
        ),
        migrations.RunPython(place_existing_staff, migrations.RunPython.noop),
        migrations.AddConstraint(
            model_name='user',
            constraint=models.CheckConstraint(condition=models.Q(('role__in', ['citizen', 'municipal_admin', 'super_admin']), models.Q(('department__isnull', False), ('role__in', ['officer', 'worker'])), _connector='OR'), name='user_role_and_department'),
        ),
    ]
