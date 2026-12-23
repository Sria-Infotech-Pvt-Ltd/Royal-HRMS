"""The EPS wage ceiling setting (services_eps_ceiling, views/settings.py): seeded default, who may change it, the
released-payroll date guard, the audit entry, outdated drafts, and the payroll engine reading the stored value."""
from __future__ import annotations

import datetime
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import AuditLog
from apps.payroll.models import EmployeePayslip, EpsWageCeilingRevision, PayrollCycle, PayrollSettings
from apps.payroll.services_eps_ceiling import eps_wage_ceilings
from apps.payroll.services_pf_calculation import PfSettings, calculate_pf

D = Decimal
URL_NAME = 'payroll-settings'


class EpsWageCeilingSettingTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        PayrollSettings.objects.create()
        self.payroll_admin = make_user('eps-pa@example.com', role=make_role('eps_pa', permission_codenames=['payroll.view', 'payroll.edit']))
        self.settings_admin = make_user('eps-sa@example.com', role=make_role('eps_sa', permission_codenames=['payroll.edit', 'settings.edit']))
        employee = make_user('eps-emp@example.com', role=make_role('eps_emp'), employee_id='EPS001')
        released = self._cycle(datetime.date(2026, 10, 1), PayrollCycle.STATUS_PAID)
        draft = self._cycle(datetime.date(2026, 11, 1), PayrollCycle.STATUS_PAYSLIPS_GENERATED)
        self.released_slip = self._payslip(released, employee, EmployeePayslip.STATUS_PAID)
        self.draft_slip = self._payslip(draft, employee, EmployeePayslip.STATUS_DRAFT)

    def _cycle(self, start, status):
        end = (start.replace(day=28) + datetime.timedelta(days=4)).replace(day=1) - datetime.timedelta(days=1)
        return PayrollCycle.objects.create(
            cycle_start=start, cycle_end=end, pay_date=end, status=status,
            created_by=self.payroll_admin, processed_by=self.payroll_admin,
        )

    @staticmethod
    def _payslip(cycle, employee, status):
        return EmployeePayslip.objects.create(
            cycle=cycle, employee=employee, status=status, annual_ctc=D('240000.00'), monthly_ctc=D('20000.00'),
            gross_earnings=D('20000.00'), total_deductions=D('2190.00'), net_pay=D('17810.00'), total_working_days=26,
        )

    def _put(self, user, payload):
        self.client.force_authenticate(user)
        return self.client.put(reverse(URL_NAME), payload, format='json')

    def test_default_is_15000_from_september_2014(self):
        self.client.force_authenticate(self.payroll_admin)
        data = self.client.get(reverse(URL_NAME)).data['data']
        self.assertEqual((D(data['eps_wage_ceiling']), data['eps_wage_ceiling_from']), (D('15000'), '2014-09-01'))
        self.assertEqual(eps_wage_ceilings()[-1], (datetime.date(2014, 9, 1), D('15000.00')))

    def test_a_payroll_admin_without_settings_edit_is_refused(self):
        response = self._put(self.payroll_admin, {'eps_wage_ceiling': '16000', 'eps_wage_ceiling_from': '2026-12-01'})
        self.assertEqual(response.status_code, 403)
        self.assertFalse(EpsWageCeilingRevision.objects.filter(effective_from=datetime.date(2026, 12, 1)).exists())

    def test_a_date_inside_released_payroll_is_refused(self):
        response = self._put(self.settings_admin, {'eps_wage_ceiling': '16000', 'eps_wage_ceiling_from': '2026-10-15'})
        self.assertEqual(response.status_code, 400)
        self.assertIn('eps_wage_ceiling_from', response.data['data']['errors'])
        self.assertEqual(EpsWageCeilingRevision.objects.count(), 2)   # the two seeded revisions only

    def test_an_amount_that_is_not_positive_is_refused(self):
        response = self._put(self.settings_admin, {'eps_wage_ceiling': '-5', 'eps_wage_ceiling_from': '2026-12-01'})
        self.assertEqual(response.status_code, 400)
        self.assertIn('eps_wage_ceiling', response.data['data']['errors'])

    def test_a_settings_admin_change_is_saved_audited_and_outdates_drafts_only(self):
        response = self._put(self.settings_admin, {'eps_wage_ceiling': '16000', 'eps_wage_ceiling_from': '2026-12-01'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual((D(response.data['data']['eps_wage_ceiling']), response.data['data']['eps_wage_ceiling_from']),
                         (D('16000'), '2026-12-01'))
        audit = AuditLog.objects.get(action='payroll_eps_wage_ceiling_changed')
        self.assertEqual(audit.changes, {'effective_from': '2026-12-01', 'before': '15000.00', 'after': '16000.00'})
        self.assertEqual(audit.user, self.settings_admin)
        self.draft_slip.refresh_from_db()
        self.released_slip.refresh_from_db()
        self.assertTrue(self.draft_slip.is_outdated)
        self.assertFalse(self.released_slip.is_outdated)

    def test_saving_other_settings_leaves_the_ceiling_alone(self):
        response = self._put(self.payroll_admin, {'pay_day': 2, 'eps_wage_ceiling': '15000.00', 'eps_wage_ceiling_from': '2014-09-01'})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(AuditLog.objects.filter(action='payroll_eps_wage_ceiling_changed').exists())

    def test_the_engine_uses_the_stored_ceiling(self):
        EpsWageCeilingRevision.objects.create(effective_from=datetime.date(2027, 1, 1), wage_ceiling=D('10000.00'))
        start, end = datetime.date(2027, 1, 1), datetime.date(2027, 1, 31)
        result = calculate_pf(D('20000'), start, end, start, end, PfSettings(eps_wage_ceilings=eps_wage_ceilings()))
        self.assertEqual((result.employee_pf, result.employer_eps, result.employer_epf), (D('2400'), D('833'), D('1567')))
