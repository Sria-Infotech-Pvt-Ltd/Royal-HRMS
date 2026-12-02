"""Opening balances (go-live in the middle of a year): CSV import and validation, pull from live payroll, maker-checker, and the tax projection
using approved balances. Fictional people and figures. Hand-worked go-live case in test_go_live_in_december."""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from django.core.cache import cache
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import AuditLog
from apps.payroll.models import EmployeePayslip, EmployeeTaxDeclaration, PayrollCycle
from apps.payroll.models_opening_balance import OpeningBalanceBatch
from apps.payroll.services_opening_balance import (
    BalanceError, BalanceSeparationError, approve_batch, cancel_batch, import_csv, opening_for,
)
from apps.payroll.services_opening_live import opening_from_live
from apps.payroll.tests_slip_tax import TaxBase, half_up

D = Decimal
FY, DEC = 2026, date(2026, 12, 1)
HEADER = 'employee_code,taxable_earnings,tds_deducted,exemptions,previous_employer_income,previous_employer_tax\n'


class OpeningBase(TaxBase):
    def setUp(self):
        super().setUp()
        self.preparer = make_user('ob-prep@test.com', role=make_role('ob_prep', permission_codenames=['payroll.view', 'payroll.edit']))
        self.approver = make_user('ob-appr@test.com', role=make_role('ob_appr', permission_codenames=['payroll.view', 'payroll.approve']))

    def csv(self, *lines: str) -> str:
        return HEADER + '\n'.join(lines) + '\n'

    def approved_batch(self, taxable='800000', tds='47001'):
        batch = import_csv(self.preparer, FY, DEC, self.csv(f'TX001,{taxable},{tds},0,0,0'))
        return approve_batch(batch.pk, self.approver)


class ImportAndValidationTests(OpeningBase):
    def test_a_clean_file_makes_a_draft_batch_with_no_errors(self):
        batch = import_csv(self.preparer, FY, DEC, self.csv('TX001,800000,47001,0,0,0'), 'balances.csv')
        self.assertEqual((batch.status, batch.row_count, batch.validation['errors']), ('draft', 1, []))
        self.assertEqual(batch.rows.get().tds_deducted, D('47001.00'))

    def test_every_problem_is_listed_by_employee_code_without_amounts(self):
        text = self.csv('NOBODY,1000,0,0,0,0', 'TX001,abc,0,0,0,0', 'TX001,100,0,0,0,0', 'TX002,-5,0,0,0,0', ',1,1,0,0,0')
        make_user('ob-two@test.com', employee_id='TX002', date_of_joining=date(2025, 1, 1))
        report = import_csv(self.preparer, FY, DEC, text).validation
        problems = {(item['employee_code'], item['problem']) for item in report['errors']}
        self.assertIn(('NOBODY', 'No employee has this code.'), problems)
        self.assertIn(('TX001', 'Taxable earnings is not a number.'), problems)
        self.assertIn(('TX002', 'Taxable earnings cannot be negative.'), problems)
        self.assertIn(('row 6', 'The employee code is blank.'), problems)
        self.assertNotIn('1000', str(report))                              # never an amount in the report

    def test_tax_more_than_earnings_and_a_duplicate_are_errors(self):
        report = import_csv(self.preparer, FY, DEC, self.csv('TX001,100,500,0,0,0', 'TX001,100,0,0,0,0')).validation
        self.assertEqual({item['problem'] for item in report['errors']},
                         {'Tax deducted is more than the taxable earnings.', 'The employee appears more than once.'})

    def test_blank_optional_columns_and_missing_active_employees_are_warnings(self):
        make_user('ob-miss@test.com', employee_id='TX009', date_of_joining=date(2025, 1, 1))
        report = import_csv(self.preparer, FY, DEC, self.csv('TX001,800000,47001,,,')).validation
        warned = {(item['employee_code'], item['problem']) for item in report['warnings']}
        self.assertIn(('TX001', 'Exemptions is blank and taken as 0.'), warned)
        self.assertTrue(any(code == 'TX009' and 'no opening balance row' in problem for code, problem in warned))
        self.assertEqual(report['errors'], [])

    def test_missing_columns_and_empty_file_and_bad_cutover_are_refused(self):
        with self.assertRaises(BalanceError):
            import_csv(self.preparer, FY, DEC, 'employee_code\nTX001\n')
        with self.assertRaises(BalanceError):
            import_csv(self.preparer, FY, DEC, HEADER)
        for bad in (date(2026, 4, 1), date(2026, 12, 15), date(2027, 4, 1)):       # the year start, not a first-of-month, the next year
            with self.assertRaises(BalanceError):
                import_csv(self.preparer, FY, bad, self.csv('TX001,1,0,0,0,0'))


class MakerCheckerTests(OpeningBase):
    def test_the_preparer_cannot_approve_and_errors_block_approval(self):
        batch = import_csv(self.preparer, FY, DEC, self.csv('TX001,800000,47001,0,0,0'))
        with self.assertRaises(BalanceSeparationError):
            approve_batch(batch.pk, self.preparer)
        bad = import_csv(self.preparer, 2027, date(2027, 12, 1), self.csv('TX001,10,50,0,0,0'))
        with self.assertRaises(BalanceError):
            approve_batch(bad.pk, self.approver)
        self.assertEqual(approve_batch(batch.pk, self.approver).status, 'approved')
        self.assertTrue(AuditLog.objects.filter(action='opening_balances_approved', user=self.approver).exists())

    def test_one_approved_batch_per_year_and_cancel_needs_a_reason(self):
        first = self.approved_batch()
        second = import_csv(self.preparer, FY, DEC, self.csv('TX001,1,0,0,0,0'))
        with self.assertRaises(BalanceError):
            approve_batch(second.pk, self.approver)
        with self.assertRaises(BalanceError):
            cancel_batch(first.pk, self.approver, '  ')
        cancel_batch(first.pk, self.approver, 'Wrong month')
        self.assertEqual(approve_batch(second.pk, self.approver).status, 'approved')
        self.assertEqual(OpeningBalanceBatch.objects.get(pk=first.pk).status, 'cancelled')

    def test_the_api_enforces_the_permissions(self):
        client = APIClient()
        client.force_authenticate(self.preparer)
        batch = import_csv(self.preparer, FY, DEC, self.csv('TX001,800000,47001,0,0,0'))
        self.assertEqual(client.post(f'/api/payroll/setup/opening-balances/{batch.pk}/approve/').status_code, 403)       # payroll.edit is not approve
        client.force_authenticate(self.approver)
        self.assertEqual(client.post(f'/api/payroll/setup/opening-balances/{batch.pk}/approve/').status_code, 200)
        client.force_authenticate(make_user('ob-none@test.com', role=make_role('ob_none', permission_codenames=['attendance.view'])))
        self.assertEqual(client.get('/api/payroll/setup/opening-balances/').status_code, 403)

    def test_csv_upload_over_the_api(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        client = APIClient()
        client.force_authenticate(self.preparer)
        upload = SimpleUploadedFile('opening.csv', self.csv('TX001,800000,47001,0,0,0').encode(), content_type='text/csv')
        response = client.post('/api/payroll/setup/opening-balances/', {'file': upload, 'financial_year_start': FY, 'cutover_month': '2026-12'}, format='multipart')
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(response.json()['data']['row_count'], 1)
        notcsv = SimpleUploadedFile('opening.txt', b'x', content_type='text/plain')
        self.assertEqual(client.post('/api/payroll/setup/opening-balances/', {'file': notcsv, 'financial_year_start': FY, 'cutover_month': '2026-12'}, format='multipart').status_code, 400)


class GoLiveTests(OpeningBase):
    def test_go_live_in_december_the_year_reconciles_to_the_exact_annual_tax(self):
        self.assign(100000)
        # Before approval the opening balances are not used: December would see an empty year.
        draft = import_csv(self.preparer, FY, DEC, self.csv('TX001,800000,47001,0,0,0'))
        self.assertFalse(self.slip(2026, 12).tax_sheet['opening_balance_used'])
        approve_batch(draft.pk, self.approver)
        # April-November from the balances: 800,000 taxable, 47,001 tax. Projection 800,000 + 4 x 100,000 = 1,200,000 -> annual tax 71,500.
        december = self.slip(2026, 12)
        sheet = december.tax_sheet
        self.assertEqual((sheet['opening_balance_used'], sheet['earned_so_far'], sheet['projected_income'], sheet['annual_tax']), (True, '800000.00', '1200000.00', '71500.00'))
        self.assertEqual((sheet['tax_already_deducted'], sheet['remaining_months']), ('47001.00', 4))
        months = [december, self.slip(2027, 1), self.slip(2027, 2), self.slip(2027, 3)]
        deducted, expected = D('47001'), []
        for left in range(4, 0, -1):
            part = half_up((D('71500') - deducted) / left)
            expected.append(part)
            deducted += part
        self.assertEqual([self.tds(slip) for slip in months], expected)
        self.assertEqual(expected, [D('6125'), D('6125'), D('6125'), D('6124')])         # 24,499 / 4, then / 3, / 2, and the exact remainder
        self.assertEqual(D('47001') + sum(expected, D('0')), D('71500'))                 # the year adds up to the exact annual tax

    def test_slips_for_months_before_the_cutover_are_not_counted_twice(self):
        self.assign(100000)
        self.slip(2026, 4)                                                                 # a shadow slip made for an earlier month
        self.approved_batch()
        self.assertEqual(self.slip(2026, 12).tax_sheet['earned_so_far'], '800000.00')     # opening only: April's slip is not added again

    def test_opening_previous_employer_figures_and_exemptions_are_used_when_nothing_else_is_recorded(self):
        batch = import_csv(self.preparer, FY, DEC, self.csv('TX001,700000,30000,100000,100000,5000'))
        approve_batch(batch.pk, self.approver)
        EmployeeTaxDeclaration.objects.create(employee=self.employee, financial_year_start=FY, tax_regime='old')
        self.assign(100000)
        sheet = self.slip(2026, 12).tax_sheet
        self.assertEqual((sheet['previous_employer_income'], sheet['previous_employer_tax']), ('100000.00', '5000.00'))
        self.assertEqual((sheet['exemption_basis'], sheet['exemptions_total']), ('opening_balance', '100000.00'))
        self.assertEqual(sheet['tax_already_deducted'], '35000.00')                       # 30,000 opening + 5,000 previous employer

    def test_lookup_returns_nothing_for_a_cancelled_or_missing_batch(self):
        self.assertEqual(opening_for(self.employee, FY), (None, None))
        batch = self.approved_batch()
        cancel_batch(batch.pk, self.approver, 'Redo')
        self.assertEqual(opening_for(self.employee, FY), (None, None))


class FromLiveTests(OpeningBase):
    def make_live(self, months, employee=None):
        for number in months:
            cycle = PayrollCycle.objects.create(cycle_start=date(2026, number, 1), cycle_end=date(2026, number, 28), pay_date=date(2026, number, 28), created_by=self.admin)
            EmployeePayslip.objects.create(cycle=cycle, employee=employee or self.employee, annual_ctc=D('1200000'), monthly_ctc=D('100000'),
                                           gross_earnings=D('100000'), income_tax=D('5000'), total_deductions=D('5000'), net_pay=D('95000'))

    def test_balances_are_added_up_from_the_live_payslips_before_the_cutover(self):
        self.make_live([4, 5, 6, 7, 8, 9, 10, 11])
        batch = opening_from_live(self.preparer, FY, DEC)
        row = batch.rows.get()
        self.assertEqual((batch.source, row.taxable_earnings, row.tds_deducted), ('live', D('800000.00'), D('40000.00')))
        self.assertEqual([item for item in batch.validation['warnings'] if item['employee_code'] == 'TX001'], [])

    def test_a_missing_month_is_a_warning_and_live_payslips_are_only_read(self):
        self.make_live([4, 5, 7, 8])
        before = list(EmployeePayslip.objects.values_list('pk', 'income_tax'))
        batch = opening_from_live(self.preparer, FY, DEC)
        self.assertIn('Live payslips found for 4 of 8 months before the cut-over.', [item['problem'] for item in batch.validation['warnings']])
        self.assertEqual(list(EmployeePayslip.objects.values_list('pk', 'income_tax')), before)

    def test_no_live_payslips_is_an_error(self):
        batch = opening_from_live(self.preparer, FY, DEC)
        self.assertTrue(batch.validation['errors'])
        with self.assertRaises(BalanceError):
            approve_batch(batch.pk, self.approver)
