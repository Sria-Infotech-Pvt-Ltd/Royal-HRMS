"""
"Requirements before marking attendance": HR's checklist of things an employee must have done before they can punch.

AttendanceRequirement      one row per requirement key (created lazily from the registry in services_requirements_registry.py)
                           with its mode (off / warn / block), an optional deadline (shown in warn mode) and an optional
                           block_from date (blocking only starts on that day).
AttendanceRequirementWaiver  HR excuses one employee from one requirement (reason required, optional expiry, revocable).
AttendanceBlockedAttempt   a punch that was refused because of a requirement, kept so HR can restore the attendance through
                           the normal corrections flow. Holds NO location and NO face data.

No `choices=` on purpose (scripts/check_no_new_choices.py): modes are validated in services_requirements.py.
"""
from __future__ import annotations

import uuid

from django.conf import settings
from django.db import models


class AttendanceRequirement(models.Model):
    MODE_OFF = 'off'
    MODE_WARN = 'warn'
    MODE_BLOCK = 'block'
    MODES = (MODE_OFF, MODE_WARN, MODE_BLOCK)

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    key = models.CharField(max_length=40, unique=True)
    mode = models.CharField(max_length=10, default=MODE_OFF)
    block_from = models.DateField(null=True, blank=True, help_text='Blocking starts on this day; empty = immediately.')
    deadline = models.DateField(null=True, blank=True, help_text='Shown to employees in warn mode.')
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'attendance_requirement'

    def __str__(self) -> str:
        return f'{self.key}: {self.mode}'


class AttendanceRequirementWaiver(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='attendance_requirement_waivers')
    key = models.CharField(max_length=40)
    reason = models.CharField(max_length=500)
    waived_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    expires_on = models.DateField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    revoked_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    revoke_reason = models.CharField(max_length=300, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'attendance_requirement_waiver'
        indexes = [models.Index(fields=['employee', 'key'], name='att_req_waiver_emp_key_idx')]
        constraints = [
            # One un-revoked waiver per person per requirement; an expired one must be revoked before a new one is made.
            models.UniqueConstraint(
                fields=['employee', 'key'], condition=models.Q(revoked_at__isnull=True), name='att_req_waiver_one_live',
            ),
        ]

    def __str__(self) -> str:
        return f'{self.key} waiver for {self.employee_id}'


class AttendanceBlockedAttempt(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='attendance_blocked_attempts')
    attempted_at = models.DateTimeField()
    punch_type = models.CharField(max_length=10)
    source = models.CharField(max_length=20, blank=True)
    missing_keys = models.JSONField(default=list)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'attendance_blocked_attempt'
        ordering = ['-attempted_at']
        indexes = [models.Index(fields=['employee', 'attempted_at'], name='att_blocked_emp_at_idx')]

    def __str__(self) -> str:
        return f'{self.punch_type} blocked for {self.employee_id} at {self.attempted_at}'


class AttendanceCustomRequirement(models.Model):
    """A requirement HR created (as opposed to the built-in ones in the registry): the employee confirms a statement HR wrote.
    Its mode / deadline / block date live in an AttendanceRequirement row with the same key, like every other requirement.
    `scope` narrows who it applies to: {"branches": [branch ids], "orgUnits": [org unit ids], "designations": [names]};
    an empty or missing list means "no narrowing on that"; all empty = everyone. Archived ones stop applying but keep their history."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    key = models.CharField(max_length=40, unique=True)
    label = models.CharField(max_length=120)
    statement = models.TextField(max_length=1000)
    scope = models.JSONField(default=dict, blank=True)
    is_archived = models.BooleanField(default=False)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'attendance_custom_requirement'
        ordering = ['created_at']

    def __str__(self) -> str:
        return self.label


class AttendanceRequirementConfirmation(models.Model):
    """An employee's confirmation of one custom requirement's statement (one per person per requirement)."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='attendance_requirement_confirmations')
    requirement = models.ForeignKey(AttendanceCustomRequirement, on_delete=models.CASCADE, related_name='confirmations')
    confirmed_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'attendance_requirement_confirmation'
        constraints = [models.UniqueConstraint(fields=['employee', 'requirement'], name='att_req_confirm_one_per_person')]

    def __str__(self) -> str:
        return f'{self.requirement_id} confirmed by {self.employee_id}'
