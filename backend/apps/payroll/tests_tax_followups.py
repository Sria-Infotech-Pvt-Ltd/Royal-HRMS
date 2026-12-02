"""Phase 4 follow-ups: the regime lock override, rebate and surcharge cases on real slips, and the shadow comparison keeping income tax apart.
Hand-worked figures use the fictional slabs of tests_slip_tax (new regime: 75,000 standard deduction, rebate up to taxable 700,000 of at most 20,000, 4% cess)."""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import AuditLog
from apps.payroll.models import EmployeeTaxDeclaration
from apps.payroll.models_tax_declaration import TaxDeclarationWindow
from apps.payroll.models_tax_year import TaxYearConfig
from apps.payroll.services_shadow_compare import compare_amounts
from apps.payroll.services_slip_tax import year_position
from apps.payroll.services_tax_inputs import MastersError, override_regime
from apps.payroll.tests_slip_tax import TaxBase

D = Decimal


class RegimeOverrideTests(TaxBase):
    def setUp(self):
        super().setUp()
        today = timezone.localdate()
        self.fy = year_position(today).financial_year_start
        TaxDeclarationWindow.objects.create(financial_year_start=self.fy, declaration_open_from=today - timedelta(days=90), declaration_open_to=today - timedelta(days=60),
                                            proof_open_from=today, proof_open_to=today, regime_lock_date=today - timedelta(days=30))
        self.approver = make_user('rg-appr@test.com', role=make_role('rg_appr', permission_codenames=['payroll.view', 'payroll.approve']))
        self.editor = make_user('rg-edit@test.com', role=make_role('rg_edit', permission_codenames=['payroll.view', 'payroll.edit']))

    def api(self, user):
        client = APIClient()
        client.force_authenticate(user)
        return client

    def body(self, **extra):
        return {'employee': str(self.employee.pk), 'financial_year_start': self.fy, 'tax_regime': 'old', 'reason': 'Employee filed late with HR approval', **extra}

    def test_after_the_lock_the_employee_is_refused_but_an_approver_can_override_with_a_reason(self):
        EmployeeTaxDeclaration.objects.create(employee=self.employee, financial_year_start=self.fy, tax_regime='new')
        refused = self.api(self.employee).patch('/api/payroll/tax-declarations/me/', {'tax_regime': 'old'}, format='json')
        self.assertEqual(refused.status_code, 409)
        done = self.api(self.approver).post('/api/payroll/setup/tax-regime-override/', self.body(), format='json')
        self.assertEqual((done.status_code, done.json()['data']['tax_regime']), (200, 'old'))
        self.assertEqual(EmployeeTaxDeclaration.objects.get(employee=self.employee, financial_year_start=self.fy).tax_regime, 'old')

    def test_the_override_is_audited_with_who_why_and_from_to(self):
        override_regime(self.employee, self.fy, 'old', 'Medical case reviewed by HR', self.approver)
        log = AuditLog.objects.get(action='tax_regime_override')
        self.assertEqual(log.user_id, self.approver.pk)
        self.assertEqual((log.changes['from'], log.changes['to'], log.changes['reason'], log.changes['locked']), ('new', 'old', 'Medical case reviewed by HR', True))

    def test_a_reason_is_mandatory_and_only_payroll_approve_may_do_it(self):
        for reason in ('', '   ', 'no'):
            response = self.api(self.approver).post('/api/payroll/setup/tax-regime-override/', self.body(reason=reason), format='json')
            self.assertEqual(response.status_code, 400, reason)
        with self.assertRaises(MastersError):
            override_regime(self.employee, self.fy, 'sideways', 'A valid reason here', self.approver)
        self.assertEqual(self.api(self.editor).post('/api/payroll/setup/tax-regime-override/', self.body(), format='json').status_code, 403)
        self.assertEqual(self.api(self.employee).post('/api/payroll/setup/tax-regime-override/', self.body(), format='json').status_code, 403)
        self.assertFalse(AuditLog.objects.filter(action='tax_regime_override').exists())


class RebateAndSurchargeOnSlipsTests(TaxBase):
    def one_month(self, base, employee=None):
        self.assign(base, employee=employee)
        return self.slip(2026, 4, employee).tax_sheet

    def test_income_where_the_rebate_brings_the_tax_to_zero(self):
        sheet = self.one_month(64000)                                         # 768,000 a year: taxable 693,000, inside the rebate limit
        self.assertEqual((sheet['taxable_income'], sheet['slab_tax'], sheet['rebate']), ('693000.00', '19650.00', '19650.00'))   # (693,000 - 300,000) x 5%
        self.assertEqual((sheet['annual_tax'], sheet['this_month_tax']), ('0.00', '0.00'))

    def test_income_just_above_the_threshold_gets_marginal_relief(self):
        sheet = self.one_month(65000)                                         # 780,000: taxable 705,000; slab tax 20,500 but only 5,000 above the limit
        self.assertEqual((sheet['slab_tax'], sheet['rebate'], sheet['annual_tax']), ('20500.00', '15500.00', '5200.00'))      # 5,000 + 4% cess

    def test_surcharge_with_marginal_relief_on_a_real_slip(self):
        TaxYearConfig.objects.filter(regime__code='new').update(surcharge_bands=[{'from': '5000000', 'rate': '0.1'}])
        sheet = self.one_month(D('423750'))                                   # 5,085,000: taxable 5,010,000, slab tax 1,193,000
        self.assertEqual(sheet['surcharge'], '7000.00')                       # 10% would be 119,300; capped by the 10,000 of income above 5,000,000
        self.assertEqual((sheet['cess'], sheet['annual_tax']), ('48000.00', '1248000.00'))   # (1,193,000 + 7,000) x 4% = 48,000

    def test_surcharge_far_above_the_band_is_the_full_rate(self):
        TaxYearConfig.objects.filter(regime__code='new').update(surcharge_bands=[{'from': '5000000', 'rate': '0.1'}])
        sheet = self.one_month(D('506250'))                                   # 6,075,000: taxable 6,000,000, slab tax 1,490,000
        self.assertEqual((sheet['surcharge'], sheet['cess'], sheet['annual_tax']), ('149000.00', '65560.00', '1704560.00'))


class ShadowTaxSeparationTests(TaxBase):
    def test_tax_rows_are_marked_so_the_screen_can_keep_them_apart(self):
        rows = compare_amounts('TX001', {'income_tax': D('5000'), 'pf_employee': D('1800'), 'net_pay': D('90000')},
                               {'TDS': D('5958'), 'PF': D('1800'), 'net_pay': D('89000')}, {'income_tax': 'TDS', 'pf_employee': 'PF'}, D('1'))
        by_name = {row['component']: row for row in rows}
        self.assertTrue(by_name['TDS']['is_tax'] and by_name['TDS']['flagged'])
        self.assertFalse(by_name['PF']['is_tax'])
        self.assertFalse(by_name['NET PAY']['is_tax'])

    def test_the_cycle_summary_counts_tax_differences_apart_from_the_rest(self):
        from apps.payroll.models import EmployeePayslip, PayrollCycle
        from apps.payroll.models_salary_slip import SalarySlip  # noqa: F401
        from apps.payroll.services_shadow_compare import compare_cycle
        self.assign(100000)
        cycle = PayrollCycle.objects.create(cycle_start=date(2026, 4, 1), cycle_end=date(2026, 4, 30), pay_date=date(2026, 4, 30), created_by=self.admin)
        EmployeePayslip.objects.create(cycle=cycle, employee=self.employee, annual_ctc=D('1200000'), monthly_ctc=D('100000'), gross_earnings=D('100000'),
                                       income_tax=D('5000'), total_deductions=D('5000'), net_pay=D('95000'))
        self.slip(2026, 4)
        summary = compare_cycle(cycle)['summary']
        self.assertEqual(summary['tax_differences_flagged'], 1)                       # 5,000 live against 5,958 new
        self.assertEqual(summary['employees_with_tax_differences'], 1)
        self.assertNotIn('TDS', {row['component'] for row in compare_cycle(cycle)['rows'] if row['flagged'] and not row['is_tax']})


class TaxExplainsTotalsTests(TaxBase):
    def test_totals_that_differ_only_because_of_tax_are_not_flagged(self):
        live = {'income_tax': D('5000'), 'pf_employee': D('1800'), 'gross_earnings': D('100000'), 'total_deductions': D('6800'), 'net_pay': D('93200')}
        new = {'TDS': D('5958'), 'PF': D('1800'), 'gross_pay': D('100000'), 'total_deduction': D('7758'), 'net_pay': D('92242')}
        rows = {row['component']: row for row in compare_amounts('TX001', live, new, {'income_tax': 'TDS', 'pf_employee': 'PF'}, D('1'))}
        self.assertTrue(rows['TDS']['flagged'])
        self.assertEqual((rows['TOTAL DEDUCTIONS']['flagged'], rows['TOTAL DEDUCTIONS']['explained_by_tax']), (False, True))
        self.assertEqual((rows['NET PAY']['flagged'], rows['NET PAY']['explained_by_tax']), (False, True))

    def test_a_difference_from_something_else_still_shows(self):
        live = {'income_tax': D('5000'), 'pf_employee': D('1500'), 'total_deductions': D('6500'), 'net_pay': D('93500')}
        new = {'TDS': D('5958'), 'PF': D('1800'), 'total_deduction': D('7758'), 'net_pay': D('92242')}
        rows = {row['component']: row for row in compare_amounts('TX001', live, new, {'income_tax': 'TDS', 'pf_employee': 'PF'}, D('1'))}
        self.assertTrue(rows['PF']['flagged'])
        self.assertTrue(rows['TOTAL DEDUCTIONS']['flagged'])          # 1,258 apart, but tax explains only 958
