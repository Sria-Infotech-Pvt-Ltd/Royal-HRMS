"""Employee location consent: an append-only log. The latest row is the current state; nothing is ever edited or deleted."""
import uuid

from django.conf import settings
from django.db import models


class AutoConsent(models.Model):
    ACTION_GRANTED = 'granted'
    ACTION_WITHDRAWN = 'withdrawn'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    action = models.CharField(max_length=10)  # 'granted' or 'withdrawn' (no choices field: the repo's choices check forbids new ones)
    text_version = models.CharField(max_length=20)  # the wording version the employee saw, stamped by the server
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'auto_attendance_consent'
        indexes = [models.Index(fields=['employee', '-created_at'], name='auto_consent_emp_idx')]

    def __str__(self) -> str:
        return f'{self.action} {self.text_version} ({self.created_at:%Y-%m-%d})'
