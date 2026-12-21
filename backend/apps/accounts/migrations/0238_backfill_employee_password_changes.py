"""
Organization > Admin Changed Employee Passwords starts with the administrator password changes made before it existed: one row
for every "password_changed_by_admin" audit entry (written by Change Password since 14 Dec 2026), taken from that entry and
the people it names. Keyed on the audit entry (get_or_create), so running it again adds nothing. No password exists in either
record.

Also describes what employees.reset_password now covers in Roles & Permissions: the permission is reused for this page instead
of adding codenames, which would grow the sign-in cookie past the browser's 4 KB limit.
"""
from django.db import migrations

AUDIT_ACTION = 'password_changed_by_admin'
CODENAME = 'employees.reset_password'
DESCRIPTION = (
    "Change employees' passwords directly (Employees > Actions > Change Password) and open Organization > "
    "Admin Changed Employee Passwords: each employee's latest administrator password change and their password change "
    'history. Works only together with Employees: edit, and only for the employees the holder may manage.'
)


def _user(User, object_id):
    """The employee the audit entry names (its object_id is the user's UUID), or None when it is missing or malformed."""
    import uuid

    try:
        return User.objects.filter(pk=uuid.UUID(str(object_id))).first()
    except (TypeError, ValueError):
        return None


def backfill(apps, schema_editor):
    AuditLog = apps.get_model('accounts', 'AuditLog')
    User = apps.get_model('accounts', 'User')
    EmployeePasswordChange = apps.get_model('accounts', 'EmployeePasswordChange')
    for entry in AuditLog.objects.filter(action=AUDIT_ACTION).select_related('user').order_by('created_at'):
        employee = _user(User, entry.object_id)
        changes = entry.changes or {}
        actor = entry.user
        EmployeePasswordChange.objects.get_or_create(
            audit_log=entry,
            defaults={
                'employee': employee, 'changed_by': actor, 'changed_at': entry.created_at,
                'employee_code': (changes.get('employee_id') or getattr(employee, 'employee_id', '') or '')[:20],
                'employee_name': (changes.get('employee_name') or getattr(employee, 'full_name', '') or '')[:150],
                'branch': (entry.branch or getattr(employee, 'branch', '') or '')[:100],
                'department': (getattr(employee, 'department', '') or '')[:100],
                'designation': (getattr(employee, 'designation', '') or '')[:100],
                'changed_by_name': (changes.get('changed_by') or getattr(actor, 'full_name', '') or '')[:150],
                'ip_address': entry.ip_address,
            },
        )


def describe_permission(apps, schema_editor):
    Permission = apps.get_model('accounts', 'Permission')
    Permission.objects.filter(codename=CODENAME).update(description=DESCRIPTION)


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0237_employee_password_change'),
    ]

    # Reversing leaves the rows alone: they cannot be told apart from ones written since, and reversing 0237 drops the table.
    operations = [
        migrations.RunPython(backfill, migrations.RunPython.noop),
        migrations.RunPython(describe_permission, migrations.RunPython.noop),
    ]
