# Every existing run was attendance based (the only method there was), so the default records exactly how each was calculated.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("payroll", "0049_employeepayslip_email_skipped_at"),
    ]

    operations = [
        migrations.AddField(
            model_name="payrollcycle",
            name="payroll_method",
            field=models.CharField(default="attendance_based", max_length=20),
        ),
    ]
