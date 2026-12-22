"""
Leave-type labels on leave request / balance lists are read from the existing
tenant-scoped leave-policy list cache (core.cache_service.LeavePolicyCacheService)
instead of one LeavePolicy query per list. Pins down: same labels as before,
no query once cached, saving or deleting a LeavePolicy is seen at once, and
the cache entry is per tenant (schema-prefixed key).
"""
from __future__ import annotations

from types import SimpleNamespace
from unittest import mock

from django.core.cache import cache
from django.db import connection
from django.test import TestCase

from apps.hrms.models import LeavePolicy
from apps.hrms.serializers import LeaveRequestSerializer


def _label(leave_type: str) -> str:
    return LeaveRequestSerializer().get_leave_type_display(SimpleNamespace(leave_type=leave_type))


class LeaveTypeLabelCacheTests(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        LeavePolicy.objects.update_or_create(leave_type='llc_custom', defaults={'leave_type_label': 'Pink Leave'})
        LeavePolicy.objects.update_or_create(leave_type='llc_plain', defaults={'leave_type_label': ''})

    def test_labels_match_the_policy_table(self):
        self.assertEqual(_label('llc_custom'), 'Pink Leave')
        self.assertEqual(_label('llc_plain'), 'Llc Plain')          # empty label -> fallback, as before

    def test_cached_after_first_list(self):
        _label('llc_custom')
        with self.assertNumQueries(0):
            self.assertEqual(_label('llc_custom'), 'Pink Leave')

    def test_save_and_delete_invalidate(self):
        _label('llc_custom')
        policy = LeavePolicy.objects.get(leave_type='llc_custom')
        policy.leave_type_label = 'Wellness Leave'
        policy.save()
        self.assertEqual(_label('llc_custom'), 'Wellness Leave')
        policy.delete()
        self.assertEqual(_label('llc_custom'), 'Llc Custom')

    def test_cache_entry_is_per_tenant(self):
        _label('llc_custom')
        other = 'tenant_some_other_company'
        with mock.patch.object(connection, 'schema_name', other):
            self.assertIsNone(cache.get('leave_policy:all'))         # another tenant never sees this entry
        self.assertIsNotNone(cache.get('leave_policy:all'))
