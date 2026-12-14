"""Push-notification backup for the daily face-verification reminder. The token is a delivery address: stored, never logged or returned."""
import uuid

from django.conf import settings
from django.db import models


class AutoPushToken(models.Model):
    """The phone's push address. One per employee (one active device); registering again replaces it."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    token = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'auto_attendance_push_token'

    def __str__(self) -> str:
        return f'Push token for {self.employee_id}'


class AutoPushLog(models.Model):
    """One row per push attempt. It is what keeps the job from sending twice and from sending more than the daily maximum."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    working_date = models.DateField()
    outcome = models.CharField(max_length=16, default='pending')  # pending, sent, failed or invalid_token
    sent_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'auto_attendance_push_log'
        indexes = [models.Index(fields=['employee', 'working_date', 'sent_at'], name='auto_push_emp_day_idx')]

    def __str__(self) -> str:
        return f'Push {self.outcome} {self.employee_id} {self.working_date}'
