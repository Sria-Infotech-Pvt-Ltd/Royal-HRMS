"""
Extra face references ("templates") for an employee, beyond their approved FaceRegistrationRequest.

The approved registration always stays reference #1 and is never copied here: storing the same biometric vector twice
would only widen what has to be protected. A template is always tied to the registration it was learned against
(`registration`, CASCADE): a new approved registration, a deleted one, or the separation purge
(services_face_lifecycle) takes its templates with it, so a reference can never outlive the identity it was checked
against.

Sources:
  * auto_punch        - learned from a very confident punch (services_face_templates.learn_from_verified_punch);
  * shadow_enrolment  - a second recognition model's reference, built silently from confident punches (Phase 3,
                        services_face_shadow); `model_version` says which model produced it.

Embeddings are encrypted at rest exactly like FaceRegistrationRequest.face_embedding. Never exposed over the API.
"""
from __future__ import annotations

import uuid

from django.conf import settings
from django.db import models

from core.encrypted_fields import EncryptedJSONField


class FaceTemplate(models.Model):
    SOURCE_AUTO_PUNCH = 'auto_punch'
    SOURCE_SHADOW_ENROLMENT = 'shadow_enrolment'
    SOURCE_CHOICES = [
        (SOURCE_AUTO_PUNCH, 'Learned from a confident punch'),
        (SOURCE_SHADOW_ENROLMENT, 'New-model reference (silent enrolment)'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='face_templates',
    )
    registration = models.ForeignKey(
        'attendance.FaceRegistrationRequest', on_delete=models.CASCADE, related_name='templates',
        help_text='The approved registration this reference was checked against when it was created.',
    )
    model_version = models.CharField(max_length=50, db_index=True)
    source = models.CharField(max_length=20, choices=SOURCE_CHOICES)
    embedding = EncryptedJSONField()
    # Legacy-model distance to the registration when this template was created (how sure we were it is the same person).
    anchor_distance = models.FloatField(null=True, blank=True)
    # Client capture session the template came from - lets an audit trace it back to the punch attempt.
    capture_session_id = models.CharField(max_length=64, blank=True, default='')
    is_active = models.BooleanField(default=True)
    last_matched_at = models.DateTimeField(null=True, blank=True)
    deactivated_at = models.DateTimeField(null=True, blank=True)
    deactivated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
    )
    deactivation_reason = models.CharField(max_length=200, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'attendance_face_template'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['employee', 'model_version', 'is_active'], name='aft_emp_model_active_idx'),
            models.Index(fields=['registration', 'is_active'], name='aft_reg_active_idx'),
        ]

    def __str__(self) -> str:
        state = 'active' if self.is_active else 'inactive'
        return f'FaceTemplate {self.source} {self.model_version} for {self.employee_id} ({state})'
