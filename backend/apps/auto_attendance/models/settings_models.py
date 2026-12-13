"""Feature switch, branch geofence history and per-employee eligibility history for Smart Geo Attendance."""
import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q


class AutoAttendanceSettings(models.Model):
    """Singleton row (pk=1). The feature is OFF until an authorised administrator turns it on."""

    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    is_enabled = models.BooleanField(default=False)
    # LIVE bridge master switch (LIVE_MODE_DESIGN.md). Separate from is_enabled; OFF until the owner decides. Nothing reads it yet except live_bridge.
    live_enabled = models.BooleanField(default=False)
    arrival_reminder_lead_minutes = models.PositiveSmallIntegerField(default=10)
    shift_start_reminder_enabled = models.BooleanField(default=True)
    repeat_interval_minutes = models.PositiveSmallIntegerField(default=5)
    max_repeat_count = models.PositiveSmallIntegerField(default=2)
    escalation_after_minutes = models.PositiveSmallIntegerField(default=15)
    follow_up_interval_minutes = models.PositiveSmallIntegerField(default=30)
    daily_reminder_limit = models.PositiveSmallIntegerField(default=8)
    snooze_minutes = models.PositiveSmallIntegerField(default=5)
    allow_sound = models.BooleanField(default=True)
    allow_vibration = models.BooleanField(default=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'auto_attendance_settings'

    def __str__(self) -> str:
        return f'Smart Geo Attendance settings (enabled={self.is_enabled})'

    @classmethod
    def load(cls) -> 'AutoAttendanceSettings':
        """The singleton, created disabled on first use."""
        row, _ = cls.objects.get_or_create(pk=1)
        return row


class BranchGeofenceVersion(models.Model):
    """An immutable snapshot of one branch's geofence. Its id is the globally unique `officeConfigVersion`.

    The branch's live geofence stays on `Branch`; this table only records what it was, so delayed evidence is
    judged against the geometry that applied when it was detected. Only `valid_to` is ever updated (to close it).
    """

    id = models.BigAutoField(primary_key=True)
    branch = models.ForeignKey('branch.Branch', on_delete=models.PROTECT, related_name='+')
    latitude = models.DecimalField(max_digits=10, decimal_places=7)
    longitude = models.DecimalField(max_digits=10, decimal_places=7)
    radius_meters = models.PositiveIntegerField()
    is_active = models.BooleanField(default=True)
    timezone = models.CharField(max_length=64, default='Asia/Kolkata')
    effective_from = models.DateTimeField()
    valid_to = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'auto_attendance_branch_geofence_version'
        indexes = [models.Index(fields=['branch', '-effective_from'], name='auto_geo_ver_branch_idx')]
        constraints = [
            models.UniqueConstraint(
                fields=['branch'], condition=Q(valid_to__isnull=True), name='auto_geo_ver_one_open_per_branch',
            ),
        ]

    def __str__(self) -> str:
        return f'Geofence v{self.pk} of branch {self.branch_id}'


class EmployeeAutoEligibility(models.Model):
    """Effective-dated eligibility history. The open row (effective_to is null) is the current state.

    SHADOW is the only mode any API can set. LIVE can be set only through the service function and only while the LIVE
    master switch and the organisation's face flag are both on (see services/eligibility.py).
    """

    MODE_SHADOW = 'shadow'
    MODE_LIVE = 'live'   # accepted by services.eligibility.set_eligibility only when the LIVE switches are on; no API sets it yet
    MODE_CHOICES = [(MODE_SHADOW, 'Shadow (evidence only)'), (MODE_LIVE, 'Live (writes official punches)')]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    is_enabled = models.BooleanField(default=False)
    mode = models.CharField(max_length=10, choices=MODE_CHOICES, default=MODE_SHADOW)
    monitoring_branch = models.ForeignKey('branch.Branch', on_delete=models.PROTECT, related_name='+')
    effective_from = models.DateTimeField()
    effective_to = models.DateTimeField(null=True, blank=True)
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+',
    )
    reason = models.CharField(max_length=300, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'auto_attendance_employee_eligibility'
        indexes = [models.Index(fields=['employee', '-effective_from'], name='auto_elig_emp_idx')]
        constraints = [
            models.UniqueConstraint(
                fields=['employee'], condition=Q(effective_to__isnull=True), name='auto_elig_one_open_per_employee',
            ),
        ]

    def __str__(self) -> str:
        return f'Eligibility of {self.employee_id} (enabled={self.is_enabled})'
