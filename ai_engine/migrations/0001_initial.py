import django.db.models.deletion
import django.utils.timezone
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        ('issues', '0002_initial'),
    ]

    operations = [
        migrations.CreateModel(
            name='AIAnalysis',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('task', models.CharField(choices=[('category', 'Category'), ('duplicate', 'Duplicate'), ('priority', 'Priority')], max_length=16)),
                ('model_version', models.CharField(max_length=100)),
                ('suggestion', models.JSONField()),
                ('confidence', models.DecimalField(blank=True, decimal_places=5, max_digits=6, null=True)),
                ('decision', models.CharField(choices=[('pending', 'Pending'), ('accepted', 'Accepted'), ('rejected', 'Rejected')], default='pending', max_length=10)),
                ('created_at', models.DateTimeField(default=django.utils.timezone.now)),
                ('issue', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='analyses', to='issues.issue')),
            ],
            options={
                'constraints': [models.CheckConstraint(condition=models.Q(('confidence__range', (0, 1))), name='confidence_zero_to_one')],
            },
        ),
    ]
