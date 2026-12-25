# Payslip components that can be switched off: company default and per-branch override.
# Additive only — existing payslips, amounts and branch configs are unchanged
# (empty company list = everything shown; branch None = company setting).

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("payroll", "0032_payslip_tabular_layout"),
    ]

    operations = [
        migrations.AddField(
            model_name="payrollsettings",
            name="payslip_hidden",
            field=models.JSONField(blank=True, default=list),
        ),
        migrations.AddField(
            model_name="branchpayrollconfig",
            name="payslip_hidden",
            field=models.JSONField(blank=True, default=None, null=True),
        ),
    ]
