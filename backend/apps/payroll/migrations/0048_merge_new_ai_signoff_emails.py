"""Joins the two payroll migration chains that grew apart from 0041: the L1 sign-off email fixes that came from New-AI (0042 and
0043 of that line) and the new payroll engine (0042_salary_masters_phase1 .. 0048_phase4_income_tax). No schema change: the two
chains touch different things, this only gives the graph a single head again."""
from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ('payroll', '0043_l1_signoff_email_direct_link'),
        ('payroll', '0048_phase4_income_tax'),
    ]

    operations = []
