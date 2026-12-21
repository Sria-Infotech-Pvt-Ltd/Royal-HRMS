"""
Branch payroll config: non-payable weekdays for the Calendar days basis
(salary_excluded_weekdays). New field only, empty for every existing branch —
no data is changed and every branch keeps its current calculation.
"""
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('payroll', '0028_prepay_reminder'),
    ]

    operations = [
        migrations.AddField(
            model_name='branchpayrollconfig',
            name='salary_excluded_weekdays',
            field=models.JSONField(
                blank=True, default=list,
                help_text='Calendar days basis: weekdays excluded from the salary days (non-payable), e.g. ["sunday"].',
            ),
        ),
    ]
