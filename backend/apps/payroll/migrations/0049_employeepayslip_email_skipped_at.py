# A nullable column: existing payslips keep NULL (their email was sent, failed or is still tracked in the email log as before).

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("payroll", "0048_statutory_deduction_free_limit"),
    ]

    operations = [
        migrations.AddField(
            model_name="employeepayslip",
            name="email_skipped_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
