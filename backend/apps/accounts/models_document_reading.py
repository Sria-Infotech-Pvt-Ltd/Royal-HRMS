"""
Consent to read a person's documents, and which details of their record came from a document (services_document_reading).

Neither table holds a personal value: a reading stores only the field's name and a one-way hash, enough to tell whether the value on
record is still the one the document showed. A person who is still being hired is known by the hire draft's id; when the hire is
completed both kinds of rows are linked to the employee.
"""
from __future__ import annotations

import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.db.models.constraints import CheckConstraint, UniqueConstraint

from core.optional_tables import cascade_when_present, set_null_when_present


class DocumentConsent(models.Model):
    """One decision about reading documents: given or withdrawn. Rows are only ever added, so the history stays complete."""
    ACTION_GIVEN = 'given'
    ACTION_WITHDRAWN = 'withdrawn'
    ACTION_CHOICES = [(ACTION_GIVEN, 'Given'), (ACTION_WITHDRAWN, 'Withdrawn')]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=cascade_when_present, null=True, blank=True, related_name='document_consents')
    hire_action_id = models.UUIDField(null=True, blank=True, db_index=True)
    action = models.CharField(max_length=10, choices=ACTION_CHOICES)
    text_version = models.CharField(max_length=20)   # which wording of the statement was agreed to
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=set_null_when_present, null=True, blank=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'hrms_document_consents'
        ordering = ['-created_at']
        constraints = [
            CheckConstraint(condition=Q(employee__isnull=False) | Q(hire_action_id__isnull=False), name='document_consent_has_a_person'),
        ]

    def __str__(self) -> str:
        return f'Document consent {self.action}'


class DocumentReading(models.Model):
    """A field of the record that was filled in from a document, and its last correction by hand."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=cascade_when_present, null=True, blank=True, related_name='document_readings')
    hire_action_id = models.UUIDField(null=True, blank=True, db_index=True)
    field = models.CharField(max_length=50)
    document_type = models.CharField(max_length=50)
    value_hash = models.CharField(max_length=64)
    read_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=set_null_when_present, null=True, blank=True, related_name='+')
    read_at = models.DateTimeField()
    corrected_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=set_null_when_present, null=True, blank=True, related_name='+')
    corrected_at = models.DateTimeField(null=True, blank=True)
    correction_reason = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'hrms_document_readings'
        ordering = ['field']
        constraints = [
            UniqueConstraint(fields=['employee', 'field'], condition=Q(employee__isnull=False), name='uniq_document_reading_employee_field'),
            UniqueConstraint(fields=['hire_action_id', 'field'], condition=Q(employee__isnull=True), name='uniq_document_reading_hire_field'),
            CheckConstraint(condition=Q(employee__isnull=False) | Q(hire_action_id__isnull=False), name='document_reading_has_a_person'),
        ]

    def __str__(self) -> str:
        return f'{self.field} read from {self.document_type}'
