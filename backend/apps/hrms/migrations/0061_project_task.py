"""ProjectTask: the tasks inside a project assignment, as Project Budgeting sends them. A new, empty table; nothing existing changes."""
import uuid

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('hrms', '0060_expense_remarks'),
    ]

    operations = [
        migrations.CreateModel(
            name='ProjectTask',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('task_id', models.CharField(help_text="Project Budget tool's task id.", max_length=64)),
                ('task_name', models.CharField(max_length=255)),
                ('task_status', models.CharField(blank=True, max_length=50)),
                ('task_status_display', models.CharField(blank=True, max_length=50)),
                ('progress_percent', models.DecimalField(blank=True, decimal_places=2, max_digits=5, null=True)),
                ('due_date', models.DateField(blank=True, null=True)),
                ('is_removed', models.BooleanField(default=False)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('assignment', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='tasks', to='hrms.projectassignment')),
            ],
            options={
                'db_table': 'hrms_project_tasks',
                'ordering': ['due_date', 'task_id'],
                'constraints': [models.UniqueConstraint(fields=('assignment', 'task_id'), name='uniq_project_task_per_assignment')],
            },
        ),
    ]
