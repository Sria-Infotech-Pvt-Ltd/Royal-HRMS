"""
Employee Directory: the Employee Type filter (?employee_type=) on the employee list and its KPI cards.

Employment type (Permanent, Contract...) is its own field, separate from the status filter (Active, Onboarding...) and from
probation (employment_status). The filter narrows the whole scoped list on the server before paging, combines with search,
department, location and status (every one must match), lists the employees with no recognised type under "unassigned",
refuses any other value, and leaves branch scoping exactly as it was. Without the parameter the list is unchanged.
"""
from __future__ import annotations

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.employment_types import VALID_EMPLOYMENT_TYPES
from apps.accounts.factories import make_role, make_user
from apps.accounts.models import AuditLog, User

ALL_CODES = {'ETP001', 'ETP002', 'ETC001', 'ETC002', 'ETI001', 'ETU001'}


class EmployeeTypeFilterTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        role = make_role('et_viewer', permission_codenames=['employees.view', 'employees.export', 'settings.edit'])
        self.client.force_authenticate(user=make_user('et-viewer@test.com', role=role))   # no employee id: not listed
        self._employee('ETP001', 'Permanent', 'Kondapur', 'Engineering', full_name='Asha Rao')
        self._employee('ETP002', 'Permanent', 'Madhapur', 'Finance', full_name='Ravi Kumar')
        self._employee('ETC001', 'Contract', 'Kondapur', 'Engineering', full_name='Kiran Das')
        self._employee('ETC002', 'Contract', 'Kondapur', 'Engineering', full_name='Meena Iyer', is_active=False)
        self._employee('ETI001', 'Intern', 'Kondapur', 'Finance', full_name='Neha Shah')
        self._employee('ETU001', '', 'Kondapur', 'Engineering', full_name='Omar Khan')

    def _employee(self, code, employee_type, branch, department, **extra) -> User:
        return make_user(
            f'{code.lower()}@test.com', employee_id=code, employee_type=employee_type, branch=branch, department=department,
            onboarding_status=User.ONBOARDING_COMPLETE, must_change_password=False, **extra,
        )

    def _page(self, **params) -> dict:
        response = self.client.get(reverse('employee-list-create'), params)
        self.assertEqual(response.status_code, 200, response.data)
        return response.data['data']

    def _codes(self, **params) -> set[str]:
        return {row['employee_id'] for row in self._page(**params)['results']}

    def test_each_employment_type_lists_only_its_own_employees(self):
        expected = {'Permanent': {'ETP001', 'ETP002'}, 'Contract': {'ETC001', 'ETC002'}, 'Intern': {'ETI001'}}
        for employment_type in VALID_EMPLOYMENT_TYPES:
            with self.subTest(employment_type=employment_type):
                self.assertEqual(self._codes(employee_type=employment_type), expected.get(employment_type, set()))

    def test_unassigned_lists_the_employees_with_no_recognised_type(self):
        self.assertEqual(self._codes(employee_type='unassigned'), {'ETU001'})

    def test_without_the_filter_the_list_is_unchanged(self):
        self.assertEqual(self._codes(), ALL_CODES)

    def test_combines_with_search_department_location_and_status(self):
        self.assertEqual(self._codes(employee_type='Contract', status='active'), {'ETC001'})
        self.assertEqual(self._codes(employee_type='Contract', status='inactive'), {'ETC002'})
        self.assertEqual(self._codes(employee_type='Permanent', branch='Madhapur'), {'ETP002'})
        self.assertEqual(self._codes(employee_type='Permanent', department='Engineering'), {'ETP001'})
        self.assertEqual(self._codes(employee_type='Permanent', search='Ravi'), {'ETP002'})
        self.assertEqual(self._codes(employee_type='Intern', department='Engineering'), set())   # an empty result, not an error

    def test_filters_the_whole_list_before_paging_and_counts_every_match(self):
        for number in range(25):
            self._employee(f'ETX{number:03d}', 'Temporary', 'Kondapur', 'Engineering')
        first, second = self._page(employee_type='Temporary', page=1), self._page(employee_type='Temporary', page=2)
        self.assertEqual((first['count'], first['total_pages'], len(first['results']), len(second['results'])), (25, 2, 20, 5))
        rows = first['results'] + second['results']
        self.assertEqual({row['employee_type'] for row in rows}, {'Temporary'})
        self.assertEqual(len({row['employee_id'] for row in rows}), 25)

    def test_the_kpi_cards_count_what_the_table_lists_and_keep_every_dropdown_option(self):
        self.assertEqual(self._page(employee_type='Contract')['count'], 2)
        response = self.client.get(reverse('employee-stats'), {'employee_type': 'Contract'})
        self.assertEqual(response.status_code, 200, response.data)
        stats = response.data['data']
        self.assertEqual((stats['total'], stats['active'], stats['exited']), (1, 1, 1))
        self.assertEqual(stats['department_names'], ['Engineering', 'Finance'])
        self.assertEqual(stats['branch_names'], ['Kondapur', 'Madhapur'])

    def test_an_unknown_type_is_refused(self):
        for url in (reverse('employee-list-create'), reverse('employee-stats')):
            with self.subTest(url=url):
                response = self.client.get(url, {'employee_type': 'Manager'})
                self.assertEqual(response.status_code, 400, response.data)
                self.assertIn('employee_type must be one of', response.data['message'])

    def test_branch_scope_still_applies(self):
        branch_viewer = make_user(
            'et-branch@test.com', role=make_role('et_branch_viewer', permission_codenames=['employees.view']), branch='Kondapur',
        )
        self.client.force_authenticate(user=branch_viewer)
        self.assertEqual(self._codes(employee_type='Permanent'), {'ETP001'})   # never another branch's

    def test_an_export_records_the_type_filter(self):
        self.assertEqual(self._page(employee_type='Contract', page_size=1000)['count'], 2)
        entry = AuditLog.objects.get(action='employees_exported')
        self.assertEqual(entry.changes['filters']['employee_type'], 'Contract')
