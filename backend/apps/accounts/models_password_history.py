"""
Admin Changed Employee Passwords (Organization): one row for every password an administrator set for an employee
through Change Password (views_admin_change_password). Written in the same transaction as the change itself, so a failed change
leaves no row.

Never holds a password in any form, plain, encrypted or hashed: only who changed whose password, from where and when. The
employee's ID, name, company code, department and designation are copied at the time of the change, so the history still
reads correctly after a transfer, a rename or an exit.
"""
import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone


class EmployeePasswordChange(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='admin_password_changes',
    )
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='+',
    )
    changed_at = models.DateTimeField(default=timezone.now, db_index=True)

    # Copied when the change is made (see the module docstring).
    employee_code = models.CharField(max_length=20, blank=True)
    employee_name = models.CharField(max_length=150, blank=True)
    branch = models.CharField(max_length=100, blank=True)
    department = models.CharField(max_length=100, blank=True)
    designation = models.CharField(max_length=100, blank=True)
    changed_by_name = models.CharField(max_length=150, blank=True)

    ip_address = models.GenericIPAddressField(null=True, blank=True)
    # The audit entry written with the change: ties the two records together and lets the backfill run more than once.
    audit_log = models.OneToOneField(
        'accounts.AuditLog', on_delete=models.SET_NULL, null=True, blank=True, related_name='password_change_record',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'accounts_employee_password_changes'
        ordering = ['-changed_at']
        indexes = [models.Index(fields=['employee', '-changed_at'], name='emp_pwd_change_emp_idx')]

    def __str__(self):
        return f'Password of {self.employee_code or self.employee_id} changed by {self.changed_by_name} at {self.changed_at:%Y-%m-%d %H:%M}'
