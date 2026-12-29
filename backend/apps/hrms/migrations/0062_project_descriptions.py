"""The descriptions written in Project Budgeting: of the project (on each assignment) and of each task. Existing rows get an empty one."""
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('hrms', '0061_project_task'),
    ]

    operations = [
        migrations.AddField(model_name='projectassignment', name='project_description', field=models.TextField(blank=True, default='')),
        migrations.AddField(model_name='projecttask', name='task_description', field=models.TextField(blank=True, default='')),
    ]
