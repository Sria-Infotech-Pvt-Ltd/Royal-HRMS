"""Immutable evidence: device events and daily face-verified authorizations."""
import uuid

from django.conf import settings
from django.db import models


class AutoAttendanceEvent(models.Model):
    """One device-detected office transition. Immutable (a database trigger refuses UPDATE and DELETE).

    `id` is the client-generated event id. `detected_at` is the device's detection time and is never
    replaced by `received_at`.
    """

    id = models.UUIDField(primary_key=True, editable=False)
    employee = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    device = models.ForeignKey('auto_attendance.AutoDevice', on_delete=models.PROTECT, related_name='+')
    branch = models.ForeignKey('branch.Branch', on_delete=models.PROTECT, related_name='+')
    geofence_version = models.ForeignKey('auto_attendance.BranchGeofenceVersion', on_delete=models.PROTECT, related_name='+')
    registration_generation = models.PositiveIntegerField()
    event_type = models.CharField(max_length=10)
    source = models.CharField(max_length=30)
    classification = models.CharField(max_length=30)
    detected_at = models.DateTimeField(db_index=True)
    received_at = models.DateTimeField()
    working_date = models.DateField()
    latitude = models.FloatField(null=True, blank=True)
    longitude = models.FloatField(null=True, blank=True)
    accuracy_meters = models.FloatField(null=True, blank=True)
    validation_status = models.CharField(max_length=10)
    validation_flags = models.JSONField(default=list)
    location_check = models.CharField(max_length=20)
    content_hash = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'auto_attendance_event'
        indexes = [models.Index(fields=['employee', 'working_date', 'detected_at'], name='auto_event_emp_day_idx')]

    def __str__(self) -> str:
        return f'{self.event_type} {self.id}'


class AutoDailyAuthorization(models.Model):
    """The employee's face-verified activation for one working day. Immutable; one per employee per day."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    working_date = models.DateField()
    device = models.ForeignKey('auto_attendance.AutoDevice', on_delete=models.PROTECT, related_name='+')
    device_auth_version = models.PositiveIntegerField()
    authorization_epoch = models.PositiveIntegerField()
    branch = models.ForeignKey('branch.Branch', on_delete=models.PROTECT, related_name='+')
    geofence_version = models.ForeignKey('auto_attendance.BranchGeofenceVersion', on_delete=models.PROTECT, related_name='+')
    verified_at = models.DateTimeField()  # trusted server time of the successful face verification
    face_verified = models.BooleanField()
    identity_assurance = models.CharField(max_length=30)
    distance_meters = models.FloatField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'auto_attendance_daily_authorization'
        constraints = [
            models.UniqueConstraint(fields=['employee', 'working_date'], name='auto_daily_auth_unique_day'),
        ]

    def __str__(self) -> str:
        return f'Daily authorization {self.employee_id} {self.working_date}'
