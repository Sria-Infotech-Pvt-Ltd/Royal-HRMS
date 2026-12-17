"""Internship period for interns: how many months HR set, and how it ended (converted to employee, or ended). All blank for everyone else."""
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0233_email_design'),
    ]

    operations = [
        migrations.AddField(
            model_name='user',
            name='internship_period_months',
            field=models.PositiveSmallIntegerField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='user',
            name='internship_outcome',
            field=models.CharField(
                blank=True,
                choices=[('converted', 'Converted to employee'), ('ended', 'Internship ended')],
                max_length=20,
            ),
        ),
        migrations.AddField(
            model_name='user',
            name='internship_outcome_date',
            field=models.DateField(blank=True, null=True),
        ),
    ]
