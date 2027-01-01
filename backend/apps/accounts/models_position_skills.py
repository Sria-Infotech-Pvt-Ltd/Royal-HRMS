"""The skills a position needs, kept on the organisation chart. An employee's skill gaps come from the position they hold."""
from __future__ import annotations

import uuid

from django.conf import settings
from django.db import models
from django.db.models.constraints import UniqueConstraint
from django.db.models.functions import Lower

from core.optional_tables import cascade_when_present, set_null_when_present


class PositionSkill(models.Model):
    REQUIRED = 'required'
    HELPFUL = 'helpful'
    IMPORTANCE_CHOICES = [(REQUIRED, 'Required'), (HELPFUL, 'Helpful')]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    position = models.ForeignKey('Position', on_delete=cascade_when_present, related_name='needed_skills')
    skill_name = models.CharField(max_length=150)
    importance = models.CharField(max_length=10, choices=IMPORTANCE_CHOICES, default=REQUIRED)
    responsibility = models.CharField(max_length=200, blank=True)   # the part of the work it is needed for
    order = models.PositiveSmallIntegerField(default=0)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=set_null_when_present, null=True, blank=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'hrms_position_skills'
        ordering = ['order', 'skill_name']
        constraints = [UniqueConstraint('position', Lower('skill_name'), name='uniq_position_skill_name')]

    def __str__(self) -> str:
        return f'{self.position}: {self.skill_name}'
