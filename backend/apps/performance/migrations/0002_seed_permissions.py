"""
Performance Management / Appraisal Cycles permissions.

Creates the permission rows only — NO role is granted anything. Administrators assign them
in Settings → Permissions. (System Admin already passes every check through settings.edit.)
Employees need no permission for their own goals, feedback, self-review and acknowledgement;
managers act on their own reportees' goals and on the appraisals assigned to them.
"""
from django.db import migrations

PERMISSIONS = [
    ('performance', 'view',             'performance.view'),
    ('performance', 'manage_goals',     'performance.manage_goals'),
    ('performance', 'manage_feedback',  'performance.manage_feedback'),
    ('performance', 'manage_templates', 'performance.manage_templates'),
    ('performance', 'manage_cycles',    'performance.manage_cycles'),
    ('performance', 'finalize',         'performance.finalize'),
    ('performance', 'view_reports',     'performance.view_reports'),
]


def seed(apps, schema_editor):
    Permission = apps.get_model('accounts', 'Permission')
    for module, action, codename in PERMISSIONS:
        Permission.objects.get_or_create(codename=codename, defaults={'module': module, 'action': action})


def unseed(apps, schema_editor):
    Permission = apps.get_model('accounts', 'Permission')
    Permission.objects.filter(codename__in=[c for _, _, c in PERMISSIONS]).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('performance', '0001_initial'),
        ('accounts', '0103_employeecodesettings_id_format'),
    ]

    operations = [migrations.RunPython(seed, unseed)]
