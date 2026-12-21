"""Expense.remarks: the approver's reason or note, saved with the approve / reject decision.

Schema only: existing expenses get an empty value (no reason was ever stored for them).
"""
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('hrms', '0059_sync_policy_note_numbers'),
    ]

    operations = [
        migrations.AddField(
            model_name='expense',
            name='remarks',
            field=models.TextField(blank=True, default=''),
        ),
    ]
