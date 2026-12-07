from django.db import migrations, models


class Migration(migrations.Migration):
    """Additive only. Every existing branch config gets 'working_days' (the
    original calculation) and LOP deduction on (as before); lop_rules_from is
    empty (new rules off)."""

    dependencies = [
        ("payroll", "0022_payroll_approval_rules_and_access"),
    ]

    operations = [
        migrations.AddField(
            model_name="branchpayrollconfig",
            name="salary_days_basis",
            field=models.CharField(
                choices=[("working_days", "Working days"), ("calendar_days", "Calendar days"),
                         ("fixed_30", "Fixed 30 days")],
                default="working_days",
                help_text="Divisor of the per-day salary for LOP. Working days keeps the original calculation.",
                max_length=15,
            ),
        ),
        migrations.AddField(
            model_name="branchpayrollconfig",
            name="lop_deduction_enabled",
            field=models.BooleanField(
                default=True,
                help_text="Deduct salary for LOP days. Off: LOP is recorded but not deducted.",
            ),
        ),
        migrations.AddField(
            model_name="payrollsettings",
            name="lop_rules_from",
            field=models.DateField(
                blank=True, null=True,
                help_text="Cycles starting on/after this date use leave LOP and joining / last-day proration.",
            ),
        ),
    ]
