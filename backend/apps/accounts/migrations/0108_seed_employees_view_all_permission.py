"""Add employees.view_all — explicit company-wide access to employee data
(Employees list, Employee Details, Employee Statistics and the Excel export)
for a user who is not assigned to a branch.

Until now such users got company-wide access implicitly, just by having no
branch. From now on a user without a branch needs this permission (or
settings.edit, or superuser) for that; without it they see no employees.
Users with a branch stay limited to their branch whatever this says.
Onboarding approval keeps its own, unchanged scope.

No access is added or removed by this migration: the permission is granted
only to the roles that already have a user who gets company-wide employee
access today through the old implicit rule — a user with no branch whose
role holds employees.view or employees.export and is not a manager-team role,
a Branch Admin role or a settings.edit role. Every role granted is printed,
per company, so the change is visible in the deploy log. Other roles can be
granted (or have it removed) in Settings > Roles.
"""
from django.db import connection, migrations
from django.db.models import Q

CODENAME = 'employees.view_all'
EMPLOYEE_DATA_PERMS = ('employees.view', 'employees.export')


def _roles_with_implicit_company_wide_access(apps):
    Role = apps.get_model('accounts', 'Role')
    User = apps.get_model('accounts', 'User')
    holders = Role.objects.filter(
        role_permissions__permission__codename__in=EMPLOYEE_DATA_PERMS,
        can_manage_team=False, can_manage_branch=False,
    ).exclude(role_permissions__permission__codename='settings.edit').distinct()
    branchless = (User.objects
                  .filter(Q(branch='') | Q(branch__isnull=True), is_superuser=False, role__in=holders)
                  .values_list('role_id', flat=True).distinct())
    return Role.objects.filter(pk__in=list(branchless)).order_by('name')


def seed_forward(apps, schema_editor):
    Permission = apps.get_model('accounts', 'Permission')
    RolePermission = apps.get_model('accounts', 'RolePermission')
    permission, _ = Permission.objects.get_or_create(
        codename=CODENAME, defaults={'module': 'employees', 'action': 'view_all'},
    )
    granted = []
    for role in _roles_with_implicit_company_wide_access(apps):
        RolePermission.objects.get_or_create(role=role, permission=permission)
        granted.append(role.name)
    schema = getattr(connection, 'schema_name', '')
    print(f'\n  [{schema}] {CODENAME} kept for existing company-wide access on roles: '
          f'{", ".join(granted) if granted else "none"}')


def seed_reverse(apps, schema_editor):
    apps.get_model('accounts', 'Permission').objects.filter(codename=CODENAME).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0107_backfill_employee_experience'),
    ]

    operations = [
        migrations.RunPython(seed_forward, seed_reverse),
    ]
