"""The hire wizard asks for the "Personal email" and stored it only as the Login ID, so the personal email on the record stayed empty.
Fill it in for the employees hired that way. A personal email somebody has already entered is kept."""
from django.db import migrations


def fill_personal_email(apps, schema_editor):
    HireAction = apps.get_model('accounts', 'HireAction')
    EmployeeProfile = apps.get_model('accounts', 'EmployeeProfile')
    hired = HireAction.objects.filter(status='completed', created_employee__isnull=False).exclude(created_employee__email='')
    for employee_id, email in hired.values_list('created_employee_id', 'created_employee__email'):
        EmployeeProfile.objects.filter(user_id=employee_id, personal_email='').update(personal_email=email)


class Migration(migrations.Migration):

    dependencies = [('accounts', '0260_notice_rule_and_time_exclusion')]

    operations = [migrations.RunPython(fill_personal_email, migrations.RunPython.noop)]
