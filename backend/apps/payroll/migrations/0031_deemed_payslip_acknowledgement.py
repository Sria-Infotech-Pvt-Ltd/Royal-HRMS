"""
Deemed payslip acknowledgement: who acknowledged a payslip and when, and the
company switch (off by default). New fields only — no existing payslip, cycle or
setting is changed.
"""
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('payroll', '0030_statutory_pt_wages_on'),
    ]

    operations = [
        migrations.AddField(
            model_name='employeepayslip',
            name='acknowledged_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='employeepayslip',
            name='acknowledgement_source',
            field=models.CharField(blank=True, choices=[('employee', 'Employee'), ('deemed', 'Deemed (no query in the window)')],
                                   default='', max_length=10),
        ),
        migrations.AddField(
            model_name='payrollsettings',
            name='deemed_ack_enabled',
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name='payrollsettings',
            name='deemed_ack_from',
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
