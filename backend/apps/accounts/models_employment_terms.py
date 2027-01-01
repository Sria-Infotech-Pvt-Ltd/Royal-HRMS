"""The company's notice period rule. One row, read through services_notice_period.company_rule().

An optional table (core.optional_tables): while its migration is not applied, the numbers in settings.py are used."""
from __future__ import annotations

import uuid

from django.conf import settings
from django.db import models

from core.optional_tables import set_null_when_present


class EmploymentTermsSettings(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    # Always True and unique, so a second row cannot be created.
    is_singleton = models.BooleanField(default=True, unique=True, editable=False)
    probation_notice_days = models.PositiveSmallIntegerField(default=30)
    confirmed_notice_days = models.PositiveSmallIntegerField(default=60)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=set_null_when_present, null=True, blank=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'hrms_employment_terms_settings'
        verbose_name_plural = 'employment terms settings'

    def __str__(self) -> str:
        return f'Notice: {self.probation_notice_days} days on probation, {self.confirmed_notice_days} days after confirmation'
