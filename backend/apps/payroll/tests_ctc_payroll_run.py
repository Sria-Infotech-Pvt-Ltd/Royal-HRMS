"""CTC preview, payroll run, recompute, outdated results, dispatch gate, cycle totals, ECR and payslip PDF: one engine.

Expected figures are worked out by hand in testing_ctc_fixtures (EXPECTED_6L), not taken from the code under test."""
import datetime
from decimal import Decimal

from django.urls import reverse

from apps.payroll.engine.legacy import _run_payroll_processing
from apps.payroll.models import EmployeePayslip, EmployeeSalaryConfig, PayrollCycle, PayrollSettings, SalaryComponent
from apps.payroll.services_payslip_pdf_data import build_payslip_document
from apps.payroll.testing_ctc_fixtures import CYCLE_START, EXPECTED_6L, CtcFixture
from apps.payroll.views.ecr import _compute_ecr_rows

D = Decimal


class PreviewAndRunTests(CtcFixture):
    def _preview(self, **extra):
        body = {'annual_ctc': '600000', 'employee': str(self.employee.pk), 'effective_from': CYCLE_START.isoformat()}
        response = self.client.post(reverse('salary-preview'), {**body, **extra}, format='json')
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()['data']

    def test_preview_shows_the_hand_calculated_breakdown(self):
        data = self._preview()
        summary = data['summary']
        self.assertEqual(D(summary['monthly_ctc']), D('50000'))
        self.assertEqual(D(summary['gross_monthly']), D('47000'))
        self.assertEqual(D(summary['included_employer_contributions_monthly']), D('3000'))
        self.assertEqual(D(summary['employee_deductions_monthly']), D('3200'))
        self.assertEqual(D(summary['net_monthly']), D('43800'))
        self.assertEqual(D(summary['gross_annual']), D('564000'))
        self.assertTrue(summary['net_is_estimated'])   # no tax declaration for the year
        earnings = {row['label']: D(row['monthly']) for row in data['earnings']}
        self.assertEqual(earnings, {'Basic': D('20000'), 'HRA': D('8000'), 'Special Allowance': D('19000')})
        employer = {row['key']: (D(row['monthly']), row['included_in_ctc']) for row in data['employer_contributions']}
        self.assertEqual(employer['pf_eps'], (D('2083'), True))
        self.assertEqual(employer['pf_epf'], (D('917'), True))
        self.assertEqual(employer['gratuity'], (D('1876'), False))
        self.assertTrue(data['calculation_details']['ctc']['reconciled'])

    def test_a_record_that_started_long_ago_is_previewed_under_todays_rules(self):
        # Under its 2019 start date's rules PF would be basic only on the 15,000 ceiling (1,800); today it is 3,000.
        old = self._preview(effective_from='2019-04-01')
        self.assertEqual(old['summary'], self._preview(effective_from=datetime.date.today().isoformat())['summary'])
        pf = next(row for row in old['employee_deductions'] if row['key'] == 'pf')
        self.assertEqual(D(pf['monthly']), D('3000'))

    def test_preview_and_payroll_run_store_the_same_figures(self):
        preview = self._preview()
        cycle = self._cycle()
        _run_payroll_processing(cycle)
        slip = EmployeePayslip.objects.get(cycle=cycle, employee=self.employee)
        self.assertFields(slip, EXPECTED_6L)
        self.assertEqual(slip.gross_earnings, D(preview['summary']['gross_monthly']))
        self.assertEqual(slip.net_pay, D(preview['summary']['net_monthly']))
        self.assertEqual(slip.monthly_ctc, D('50000'))
        self.assertNotEqual(slip.gross_earnings, slip.monthly_ctc)   # monthly CTC is not paid as gross
        self.assertEqual(slip.calculation_details['pf']['contribution_base'], '25000.00')

    def test_variable_pay_is_not_spread_into_monthly_pay(self):
        # Fixed CTC 5,40,000 -> 45,000 a month; P + 3,000 = 45,000 -> gross 42,000 (wages 35,280, above the ceiling).
        data = self._preview(annual_variable_pay='60000')
        self.assertEqual(D(data['summary']['monthly_fixed_ctc']), D('45000'))
        self.assertEqual(D(data['summary']['gross_monthly']), D('42000'))
        self.assertEqual(D(data['summary']['annual_variable_pay']), D('60000'))

    def test_preview_refuses_variable_pay_above_the_ctc(self):
        response = self.client.post(reverse('salary-preview'), {
            'annual_ctc': '600000', 'annual_variable_pay': '700000', 'branch': str(self.branch_a.pk),
        }, format='json')
        self.assertEqual(response.status_code, 400)
        self.assertIn('variable pay', response.json()['message'])

    def test_recompute_is_idempotent(self):
        cycle = self._cycle()
        _run_payroll_processing(cycle)
        first = EmployeePayslip.objects.get(cycle=cycle)
        cycle.refresh_from_db()
        self.assertEqual(cycle.status, PayrollCycle.STATUS_PAYSLIPS_GENERATED)
        _run_payroll_processing(cycle)
        self.assertEqual(EmployeePayslip.objects.filter(cycle=cycle).count(), 1)
        again = EmployeePayslip.objects.get(cycle=cycle)
        self.assertEqual(again.pk, first.pk)
        self.assertFields(again, EXPECTED_6L)


class OutdatedAndValidationTests(CtcFixture):
    def _processed_cycle(self):
        cycle = self._cycle()
        _run_payroll_processing(cycle)
        cycle.refresh_from_db()
        return cycle

    def test_ctc_change_marks_the_payslip_outdated_and_blocks_dispatch_until_recompute(self):
        cycle = self._processed_cycle()
        config = EmployeeSalaryConfig.objects.get(employee=self.employee)
        config.annual_ctc = D('720000')
        config.save()
        slip = EmployeePayslip.objects.get(cycle=cycle)
        self.assertTrue(slip.is_outdated)
        issues = self.client.get(reverse('cycle-calculation-issues', args=[cycle.pk])).json()['data']
        self.assertIn('outdated', [issue['code'] for issue in issues['issues'] if issue['severity'] == 'error'])
        refused = self.client.post(reverse('payslip-dispatch', args=[cycle.pk]), {}, format='json')
        self.assertEqual(refused.status_code, 409)
        self.assertIn('Validation step', refused.json()['message'])
        _run_payroll_processing(cycle)
        slip.refresh_from_db()
        self.assertFalse(slip.is_outdated)
        # 7,20,000: monthly 60,000; P + 3,000 = 60,000 -> gross 57,000.
        self.assertEqual(slip.gross_earnings, D('57000'))

    def test_released_payslips_are_never_marked_outdated(self):
        cycle = self._processed_cycle()
        PayrollCycle.objects.filter(pk=cycle.pk).update(status=PayrollCycle.STATUS_PAID)
        config = EmployeeSalaryConfig.objects.get(employee=self.employee)
        config.annual_ctc = D('720000')
        config.save()
        slip = EmployeePayslip.objects.get(cycle=cycle)
        self.assertFalse(slip.is_outdated)
        self.assertEqual(slip.gross_earnings, D('47000'))

    def test_payslip_from_the_previous_calculation_blocks_dispatch(self):
        cycle = self._processed_cycle()
        EmployeePayslip.objects.filter(cycle=cycle).update(calculation_version='')
        issues = self.client.get(reverse('cycle-calculation-issues', args=[cycle.pk])).json()['data']
        self.assertGreaterEqual(issues['blocking_count'], 1)
        self.assertIn('previous_calculation', [issue['code'] for issue in issues['issues']])

    def test_cycle_totals_cover_every_payslip_not_only_the_page(self):
        self._employee('FX0002')
        self._employee('FX0003')
        cycle = self._processed_cycle()
        data = self.client.get(reverse('cycle-payslip-list', args=[cycle.pk]), {'page_size': 1}).json()['data']
        self.assertEqual(len(data['results']), 1)
        totals = data['totals']
        self.assertEqual(totals['payslip_count'], 3)
        self.assertEqual(D(totals['gross_earnings']), D('141000'))
        self.assertEqual(D(totals['employee_deductions']), D('9600'))
        self.assertEqual(D(totals['employer_contributions']), D('14628'))   # 3 x 4,876 (testing_ctc_fixtures)
        self.assertEqual(D(totals['net_pay']), D('131400'))
        self.assertEqual(D(totals['monthly_ctc']), D('150000'))

    def test_another_company_codes_payroll_user_cannot_read_the_validation(self):
        cycle = self._cycle(branch=self.branch_b)
        self.client.force_authenticate(user=self.payroll_a)
        response = self.client.get(reverse('cycle-calculation-issues', args=[cycle.pk]))
        self.assertEqual(response.status_code, 404)


class OutputsTests(CtcFixture):
    def test_ecr_uses_the_pf_split_stored_with_the_payslip(self):
        cycle = self._cycle()
        _run_payroll_processing(cycle)
        row = _compute_ecr_rows(cycle, PayrollSettings.objects.first())[0]
        self.assertEqual(
            (row['basic_wages'], row['pension_wages'], row['edli_wages']), (25000, 25000, 25000),
        )
        self.assertEqual(
            (row['epf_contribution'], row['eps_contribution'], row['epf_eps_difference']), (3000, 2083, 917),
        )

    def test_payslip_pdf_lists_employer_epf_and_eps_separately_outside_deductions(self):
        cycle = self._cycle()
        _run_payroll_processing(cycle)
        slip = EmployeePayslip.objects.select_related('employee', 'cycle').get(cycle=cycle)
        document = build_payslip_document(slip, ytd=None, date_format='%d %b %Y')
        employer = {line.label: line.amount for line in document.employer_lines}
        self.assertEqual(employer, {'Employer PF (EPF)': D('917'), 'Employer Pension (EPS)': D('2083')})
        deductions = {line.label for line in document.deductions}
        self.assertNotIn('Employer PF (EPF)', deductions)
        self.assertEqual(document.net_pay, D('43800'))


class StructureFormulaTests(CtcFixture):
    def _add(self, **component):
        body = {'component_type': SalaryComponent.TYPE_EARNING, 'effective_from': CYCLE_START.isoformat(), **component}
        return self.client.post(reverse('salary-component-list', args=[self.structure.pk]), body, format='json')

    def test_percentages_of_ctc_above_100_are_refused(self):
        # Basic 40% + HRA 16% of CTC; Special Allowance balances and has no percentage. 40 + 16 + 45 = 101.
        response = self._add(name='Bonus Allowance', calculation_type=SalaryComponent.CALC_PCT_CTC, value='45')
        self.assertEqual(response.status_code, 400)
        self.assertIn('101', response.json()['message'])
        self.assertIn('calculation_type', response.json()['data']['errors'])

    def _special_as_plain_percentage(self):
        SalaryComponent.objects.filter(structure=self.structure, name='Special Allowance').update(
            calculation_type=SalaryComponent.CALC_PCT_CTC, value=D('34'),
        )

    def test_using_the_whole_ctc_without_a_balancing_component_is_refused_when_contributions_come_out_of_ctc(self):
        self._special_as_plain_percentage()   # 40 + 16 + 34 = 90; adding 10 makes 100, nothing left for employer PF
        response = self._add(name='Bonus Allowance', calculation_type=SalaryComponent.CALC_PCT_CTC, value='10')
        self.assertEqual(response.status_code, 400)
        self.assertIn('Balances earnings to CTC', response.json()['message'])

    def test_using_the_whole_ctc_is_allowed_when_contributions_are_paid_over_and_above(self):
        PayrollSettings.objects.update(ctc_includes_employer_pf=False, ctc_includes_employer_esi=False,
                                       ctc_includes_gratuity=False, ctc_includes_edli_admin=False)
        self._special_as_plain_percentage()
        response = self._add(name='Bonus Allowance', calculation_type=SalaryComponent.CALC_PCT_CTC, value='10')
        self.assertEqual(response.status_code, 201, response.content)

    def test_a_percentage_of_gross_for_basic_with_a_percentage_of_basic_is_refused(self):
        SalaryComponent.objects.filter(structure=self.structure, name='Basic').update(
            calculation_type=SalaryComponent.CALC_PCT_GROSS, value=D('40'),
        )
        response = self._add(name='Conveyance', calculation_type=SalaryComponent.CALC_PCT_BASIC, value='10')
        self.assertEqual(response.status_code, 400)
        self.assertIn('circular', response.json()['message'])

    def test_a_second_balancing_component_is_refused(self):
        SalaryComponent.objects.filter(structure=self.structure, name='Special Allowance').update(
            calculation_type=SalaryComponent.CALC_BALANCE_CTC, value=D('0'),
        )
        response = self._add(name='Flexi Pay', calculation_type=SalaryComponent.CALC_BALANCE_CTC, value='0')
        self.assertEqual(response.status_code, 400)
        self.assertIn('Only one component', response.json()['message'])

    def test_a_percentage_of_basic_needs_a_basic_that_does_not_depend_on_it(self):
        SalaryComponent.objects.filter(structure=self.structure, name='Basic').update(
            calculation_type=SalaryComponent.CALC_BALANCE_CTC, value=D('0'),
        )
        SalaryComponent.objects.filter(structure=self.structure, name='Special Allowance').update(
            calculation_type=SalaryComponent.CALC_PCT_CTC, value=D('10'),
        )
        response = self._add(name='Conveyance', calculation_type=SalaryComponent.CALC_PCT_BASIC, value='10')
        self.assertEqual(response.status_code, 400)
        self.assertIn('circular', response.json()['message'])
