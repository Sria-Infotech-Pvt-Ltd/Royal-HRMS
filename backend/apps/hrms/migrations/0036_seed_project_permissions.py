"""
Projects & Timesheets permissions.

Creates the permission rows only — NO role is granted anything. Administrators assign them
in Settings → Permissions. (System Admin already passes every check through settings.edit.)
Employees need no permission to fill their own timesheets; reporting managers approve their
own reportees' timesheets without one.
"""
from django.db import migrations

PERMISSIONS = [
    ('projects', 'view',            'projects.view'),
    ('projects', 'manage',          'projects.manage'),
    ('projects', 'assign',          'projects.assign'),
    ('projects', 'manage_settings', 'projects.manage_settings'),
    ('timesheets', 'approve',       'timesheets.approve'),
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
        ('hrms', '0035_projects_timesheets'),
        ('accounts', '0103_employeecodesettings_id_format'),
    ]

    operations = [migrations.RunPython(seed, unseed)]
