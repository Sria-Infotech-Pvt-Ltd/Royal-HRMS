"""
Building blocks of a new-model reference (plan Phase 3, services_face_shadow).

A FaceShadowSample is the new recognition model's descriptor from ONE very confident punch (legacy distance <= 0.45,
liveness passed, inside the geofence). Once an employee has enough consistent samples over different days, they are
averaged into a FaceTemplate (source "shadow_enrolment") and the samples are deleted - they exist only until then.
Tied to the approved registration they were confirmed against (CASCADE), like every other face reference.
"""
from __future__ import annotations

import uuid

from django.conf import settings
from django.db import models

from core.encrypted_fields import EncryptedJSONField


class FaceShadowSample(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='face_shadow_samples')
    registration = models.ForeignKey(
        'attendance.FaceRegistrationRequest', on_delete=models.CASCADE, related_name='shadow_samples',
    )
    model_version = models.CharField(max_length=50, db_index=True)
    embedding = EncryptedJSONField()
    legacy_distance = models.FloatField(help_text='face-api.js distance to the registration for this punch.')
    capture_session_id = models.CharField(max_length=64, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'attendance_face_shadow_sample'
        ordering = ['created_at']
        indexes = [models.Index(fields=['employee', 'model_version'], name='afss_emp_model_idx')]

    def __str__(self) -> str:
        return f'FaceShadowSample {self.model_version} for {self.employee_id}'
