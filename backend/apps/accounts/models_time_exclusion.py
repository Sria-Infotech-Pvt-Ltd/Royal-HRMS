"""Employees who are left out of Time Management (attendance, Face ID, leave balances and their reminders), with the history of it.

One row is one period. A row without an end date is in force. Rows are never deleted: switching the setting off ends the row.
An optional table (core.optional_tables): while its migration is not applied, nobody is left out. Read it only through
services_time_exclusion."""
from __future__ import annotations

import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q, UniqueConstraint

from core.optional_tables import cascade_when_present, set_null_when_present


class TimeManagementExclusion(models.Model):
    MAX_REASON_LENGTH = 300

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=cascade_when_present, related_name='time_exclusions')
    reason = models.CharField(max_length=MAX_REASON_LENGTH)
    starts_on = models.DateField(help_text='First day the employee is left out.')
    # Before `starts_on` when it was switched on and off on the same day: such a row covers no day.
    ends_on = models.DateField(null=True, blank=True, help_text='Last day the employee is left out; blank while in force.')
    started_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=set_null_when_present, null=True, blank=True, related_name='+')
    ended_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=set_null_when_present, null=True, blank=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'hrms_time_management_exclusions'
        ordering = ['-starts_on', '-created_at']
        constraints = [
            UniqueConstraint(fields=['employee'], condition=Q(ends_on__isnull=True), name='time_exclusion_one_open_row'),
        ]
        indexes = [models.Index(fields=['employee', 'starts_on'], name='time_exclusion_employee_idx')]

    def __str__(self) -> str:
        return f'{self.employee_id} from {self.starts_on} to {self.ends_on or "open"}'
