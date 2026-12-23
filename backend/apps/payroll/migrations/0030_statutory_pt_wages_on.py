"""
Statutory config: which gross Professional Tax is looked up on (pt_wages_on).
New field only; every existing state keeps 'earned' (the current calculation).
"""
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('payroll', '0029_branch_salary_excluded_weekdays'),
    ]

    operations = [
        migrations.AddField(
            model_name='statutoryconfig',
            name='pt_wages_on',
            field=models.CharField(
                choices=[('earned', 'Earned gross (after LOP)'), ('monthly', 'Monthly gross (before LOP)')],
                default='earned', max_length=10,
            ),
        ),
    ]
