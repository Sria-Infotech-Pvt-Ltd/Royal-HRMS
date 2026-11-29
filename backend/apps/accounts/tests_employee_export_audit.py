"""
Every export-size pull of the employee list (the Employee Directory and Workforce dashboard "Export" buttons) leaves an audit
record: who, how many rows, the page, the filters and the IP. Ordinary list pages do not. Found by the auditor's review.
"""
from __future__ import annotations

from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import AuditLog


class EmployeeExportAuditTests(TestCase):
    def setUp(self):
        cache.clear()
        role = make_role('export_audit_hr', permission_codenames=['employees.view', 'employees.export'])
        self.hr = make_user('export-audit-hr@example.com', role=role, employee_id='EXA1')
        make_user('export-audit-person@example.com', employee_id='EXA2')
        self.client = APIClient()
        self.client.force_authenticate(user=self.hr)

    def test_an_export_size_request_is_recorded_with_its_rows_and_filters(self):
        response = self.client.get('/api/employees/', {'page_size': 1000, 'search': 'export', 'junk': 'x' * 5000})
        self.assertEqual(response.status_code, 200, response.data)
        entry = AuditLog.objects.get(action='employees_exported')
        self.assertEqual((entry.user, entry.module), (self.hr, 'employees'))
        self.assertEqual(entry.changes['rows'], len(response.data['data']['results']))
        # The search text (a name or an email) is not stored, only that a search was used; unknown parameters are dropped.
        self.assertEqual((entry.changes['page'], entry.changes['filters']), (1, {'search': '<given>'}))

    def test_an_ordinary_list_page_is_not_recorded(self):
        self.client.get('/api/employees/', {'page_size': 20})
        self.assertFalse(AuditLog.objects.filter(action='employees_exported').exists())
