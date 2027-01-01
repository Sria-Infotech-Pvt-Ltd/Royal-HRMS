"""Who an administrator allows to change positions directly, without an approval (services_position_editors)."""
from __future__ import annotations

import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.db.models.constraints import UniqueConstraint

from core.optional_tables import cascade_when_present, set_null_when_present


class PositionDirectEditor(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=cascade_when_present, related_name='position_editor_rows')
    branch = models.ForeignKey('branch.Branch', on_delete=cascade_when_present, null=True, blank=True, related_name='+')  # empty: every branch
    granted_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=set_null_when_present, null=True, blank=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'hrms_position_direct_editors'
        ordering = ['created_at']
        constraints = [
            UniqueConstraint(fields=['user', 'branch'], condition=Q(branch__isnull=False), name='uniq_position_editor_per_branch'),
            UniqueConstraint(fields=['user'], condition=Q(branch__isnull=True), name='uniq_position_editor_all_branches'),
        ]

    def __str__(self) -> str:
        return f'{self.user} may change positions directly'
