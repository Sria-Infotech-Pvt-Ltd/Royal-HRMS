"""Appraisal activity history (one row per workflow step, never edited) and evidence attachments."""
import os
import uuid

from django.conf import settings
from django.db import models

from core.storage import AuthenticatedImageKitStorage


def appraisal_evidence_upload_path(instance, filename) -> str:
    """A server-generated name; the uploaded name is kept only as `original_name` for display."""
    extension = os.path.splitext(filename)[1].lower()[:10]
    return f'performance/evidence/{uuid.uuid4().hex}{extension}'


class ReviewEvent(models.Model):
    """Who did what to an appraisal, when, with which remarks, and the ratings as they stood at that moment. Rows are
    only ever added, so a value later changed (a rating re-entered after a return, an adjusted HR rating) stays on
    record. `is_internal` events and remarks are never shown to the employee."""
    id          = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    review      = models.ForeignKey('performance.PerformanceReview', on_delete=models.CASCADE, related_name='events')
    action      = models.CharField(max_length=40)
    actor       = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='appraisal_events',
    )
    remarks     = models.TextField(blank=True, default='')
    from_status = models.CharField(max_length=20, blank=True, default='')
    to_status   = models.CharField(max_length=20, blank=True, default='')
    snapshot    = models.JSONField(default=dict, blank=True)
    is_internal = models.BooleanField(default=False)
    created_at  = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at  = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'performance_review_events'
        ordering = ['-created_at']

    def __str__(self) -> str:
        return f'{self.review_id}: {self.action}'


class ReviewAttachment(models.Model):
    """Supporting evidence the employee attaches to their self-review (optionally to one goal)."""
    id            = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    review        = models.ForeignKey('performance.PerformanceReview', on_delete=models.CASCADE, related_name='attachments')
    goal          = models.ForeignKey(
        'performance.Goal', on_delete=models.SET_NULL, null=True, blank=True, related_name='attachments',
    )
    file          = models.FileField(upload_to=appraisal_evidence_upload_path, storage=AuthenticatedImageKitStorage())
    original_name = models.CharField(max_length=255)
    uploaded_by   = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='appraisal_attachments',
    )
    created_at    = models.DateTimeField(auto_now_add=True)
    updated_at    = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'performance_review_attachments'
        ordering = ['created_at']

    def __str__(self) -> str:
        return self.original_name
