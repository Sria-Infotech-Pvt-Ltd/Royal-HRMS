"""
Salary Setup is for permanent employees only (services_salary_setup_eligibility).

The list, search, counts and paging show permanent employees only (a permanent employee on probation included; Contract, Intern,
Part-Time and the other types not), applied on the server before paging. A new or changed salary record for anyone else is refused
even through the API, while the records non-permanent employees already hold stay exactly as they are. Branch scoping is unchanged.
"""
from __future__ import annotations

import datetime
from decimal import Decimal

from django.urls import reverse

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import User
from apps.payroll.models import EmployeeSalaryConfig
from apps.payroll.tests_salary_setup import SalarySetupBase, _api

PERMANENT, CONTRACT = User.EMPLOYMENT_TYPE_PERMANENT, User.EMPLOYMENT_TYPE_CONTRACT


class PermanentOnlyListTests(SalarySetupBase):
    def setUp(self):
        super().setUp()
        self.permanent = self.employee(1, ctc=600000)
        self.on_probation = self.employee(2, employment_status=User.EMPLOYMENT_STATUS_PROBATION)
        self.others = [
            self.employee(n, employee_type=kind, ctc=300000 if n == 3 else None)
            for n, kind in ((3, CONTRACT), (4, User.EMPLOYMENT_TYPE_INTERN), (5, User.EMPLOYMENT_TYPE_PART_TIME),
                            (6, User.EMPLOYMENT_TYPE_TEMPORARY), (7, User.EMPLOYMENT_TYPE_CONSULTANT))
        ]

    def _codes(self, **params) -> set[str]:
        response = self.get('salary-setup-list', **params)
        self.assertEqual(response.status_code, 200, response.data)
        return {row['employee_id'] for row in response.data['data']['results']}

    def test_only_permanent_employees_are_listed_probation_included(self):
        self.assertEqual(self._codes(), {'SS001', 'SS002'})

    def test_search_never_finds_a_non_permanent_employee(self):
        self.assertEqual(self._codes(search='Employee 003'), set())
        self.assertEqual(self._codes(search='Employee 001'), {'SS001'})

    def test_counts_and_pages_cover_permanent_employees_only(self):
        for n in range(10, 35):
            self.employee(n)
        response = self.get('salary-setup-list', page_size=10, page=3)
        self.assertEqual((response.data['data']['count'], response.data['data']['total_pages']), (27, 3))
        self.assertEqual(self.summary()['total'], 27)

    def test_a_non_permanent_employee_payroll_status_is_not_changed_through_salary_setup(self):
        response = self.client.post(reverse('salary-setup-payroll-status', args=[self.others[0].pk]), {'is_active': False},
                                    format='json')
        self.assertEqual(response.status_code, 404, response.data)


class SalaryAssignmentTests(SalarySetupBase):
    def _assign(self, employee, ctc='720000'):
        return self.client.post(reverse('employee-salary-list'), {
            'employee': str(employee.pk), 'annual_ctc': ctc, 'effective_from': '2026-12-01',
        }, format='json')

    def test_a_salary_is_assigned_to_a_permanent_employee_and_refused_for_anyone_else(self):
        self.assertEqual(self._assign(self.employee(1)).status_code, 201)
        for n, kind in ((2, CONTRACT), (3, User.EMPLOYMENT_TYPE_INTERN), (4, User.EMPLOYMENT_TYPE_PART_TIME)):
            with self.subTest(employment_type=kind):
                response = self._assign(self.employee(n, employee_type=kind))
                self.assertEqual(response.status_code, 400, response.data)
                self.assertIn('permanent employees only', response.data['message'])
        self.assertEqual(EmployeeSalaryConfig.objects.count(), 1)

    def test_existing_records_of_a_non_permanent_employee_are_kept_and_not_changed(self):
        contractor = self.employee(5, employee_type=CONTRACT, ctc=300000)
        record = EmployeeSalaryConfig.objects.get(employee=contractor)
        response = self.client.put(reverse('employee-salary-detail', args=[record.pk]), {'annual_ctc': '900000'},
                                   format='json')
        self.assertEqual(response.status_code, 400, response.data)
        record.refresh_from_db()
        self.assertEqual((record.annual_ctc, record.is_active), (Decimal('300000'), True))
        history = self.client.get(reverse('employee-salary-history', args=[contractor.pk]))
        self.assertEqual(history.status_code, 200, history.data)

    def test_branch_scoping_still_applies(self):
        branch_hr = make_user('ss-branch-hr@test.com', role=make_role(
            'ss_branch_hr', permission_codenames=['payroll.view', 'payroll.edit']), branch='Branch One')
        own = self.employee(6, branch='Branch One')
        other = self.employee(7, branch='Branch Two')
        self.client = _api(branch_hr)
        rows = self.get('salary-setup-list').data['data']['results']
        self.assertEqual({row['employee_id'] for row in rows}, {own.employee_id})
        self.assertEqual(self._assign(other).status_code, 403)

    def test_a_permanent_employee_on_probation_gets_a_salary(self):
        on_probation = self.employee(8, employment_status=User.EMPLOYMENT_STATUS_PROBATION,
                                     date_of_joining=datetime.date(2026, 10, 1))
        self.assertEqual(self._assign(on_probation).status_code, 201)
