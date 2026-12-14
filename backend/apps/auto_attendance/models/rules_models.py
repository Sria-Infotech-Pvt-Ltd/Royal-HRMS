"""Editable Smart Geo rules: limits, windows, tolerances and notice texts. One row; only the values that differ from the defaults are stored."""
from django.conf import settings
from django.db import models


class AutoAttendanceRules(models.Model):
    """Singleton row (pk=1). `values` holds overrides by rule name; the catalogue, ranges and defaults live in services/rules.py."""

    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    values = models.JSONField(default=dict, blank=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'auto_attendance_rules'

    def __str__(self) -> str:
        return f'Smart Geo Attendance rules ({len(self.values)} changed)'
