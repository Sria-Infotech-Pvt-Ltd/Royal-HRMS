"""LIVE bridge bookkeeping (LIVE_MODE_DESIGN.md section 6): which official punch came from which automatic summary."""
import uuid

from django.conf import settings
from django.db import models


class AutoOfficialLink(models.Model):
    """One row per (employee, working date, punch type, sequence) that the bridge wrote. The unique constraint makes the bridge idempotent."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    working_date = models.DateField()
    punch_type = models.CharField(max_length=3)
    # 1 for the first IN and the first (or only) OUT. With break pairs: OUT n is the exit of break n, IN n+1 its return, and the last OUT closes the day.
    sequence = models.PositiveSmallIntegerField(default=1)
    punch = models.OneToOneField('attendance.AttendancePunch', on_delete=models.PROTECT, related_name='+')
    summary_hash = models.CharField(max_length=64, blank=True, default='')  # AutoDailySummary.result_hash when written
    bridge_version = models.PositiveSmallIntegerField()
    # Set when the automatic summary later disagrees with this official punch. Punches are never rewritten; HR resolves it.
    drift_detected_at = models.DateTimeField(null=True, blank=True)
    drift_note = models.CharField(max_length=200, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'auto_attendance_official_link'
        constraints = [
            models.UniqueConstraint(fields=['employee', 'working_date', 'punch_type', 'sequence'], name='auto_official_link_unique'),
        ]

    def __str__(self) -> str:
        return f'Official {self.punch_type} link {self.employee_id} {self.working_date}'
