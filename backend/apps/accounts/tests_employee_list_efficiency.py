"""
Employees list — each row's HR and reporting approver are loaded with the
page (select_related) instead of one query each per row. The payload is
unchanged; only the number of queries stops growing with the page size.
"""
from __future__ import annotations

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.tests import _login


def _data_queries(ctx) -> int:
    """Captured statements other than django-tenants' per-cursor `SET search_path`
    (how often that runs depends on cursor reuse, not on the code under test)."""
    return sum(1 for q in ctx.captured_queries if not q['sql'].lstrip().upper().startswith('SET '))


class EmployeeListEfficiencyTests(TestCase):
    def setUp(self):
        admin_role = make_role('ele_admin', permission_codenames=['employees.view', 'settings.edit'])
        self.emp_role = make_role('ele_emp', permission_codenames=['attendance.view'])
        self.admin = make_user('ele.admin@test.com', role=admin_role, employee_id='ELEA', full_name='ELE Admin')
        self.hr = make_user('ele.hr@test.com', role=self.emp_role, employee_id='ELEH', full_name='ELE HR')
        self.approver = make_user('ele.ap@test.com', role=self.emp_role, employee_id='ELEP', full_name='ELE Ap')
        self.client = APIClient()
        _login(self.client, self.admin.email)
        self.n = 0

    def _seed(self, count):
        for _ in range(count):
            self.n += 1
            make_user(f'ele.{self.n}@test.com', role=self.emp_role, employee_id=f'ELE{self.n:03d}',
                      full_name=f'ELE Employee {self.n}', hr=self.hr, reporting_approver=self.approver,
                      reporting_manager=self.approver)

    def _get(self):
        self.client.get(reverse('employee-list-create'), {'page_size': 50})        # warm-up
        with CaptureQueriesContext(connection) as ctx:
            resp = self.client.get(reverse('employee-list-create'), {'page_size': 50})
        self.assertEqual(resp.status_code, 200)
        return resp.data['data'], _data_queries(ctx)

    def test_query_count_does_not_grow_with_rows(self):
        self._seed(3)
        _, small = self._get()
        self._seed(15)
        data, large = self._get()
        self.assertEqual(large, small)
        row = next(r for r in data['results'] if r['employee_id'] == 'ELE001')
        self.assertEqual(row['hr'], {'id': 'ELEH', 'uuid': str(self.hr.pk), 'name': 'ELE HR'})
        self.assertEqual(row['reporting_approver'], {'id': 'ELEP', 'uuid': str(self.approver.pk), 'name': 'ELE Ap'})
        no_hr = next(r for r in data['results'] if r['employee_id'] == 'ELEA')
        self.assertEqual(no_hr['hr'], {'id': None, 'uuid': None, 'name': None})
