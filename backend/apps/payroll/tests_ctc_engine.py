"""CTC -> gross -> net with the calculation engine. Expected values are solved by hand (shown per test).

Structure "Earning" (the company default): Basic 40% of CTC, HRA 16% of CTC (excluded allowance), and Special Allowance
balancing earnings to CTC. % of CTC is a share of the monthly CTC itself (40% of 50,000 = 20,000); the balancing component
absorbs the employer contributions paid out of CTC.
"""
from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

from django.test import SimpleTestCase

from apps.branch.models import State
from apps.payroll.models import StatutoryConfig
from apps.payroll.services_ctc_breakdown import CompanyPolicy, EngineInputs
from apps.payroll.services_payroll_engine import PeriodExtras, calculate_payslip
from apps.payroll.services_pf_calculation import PfSettings

OCT = (date(2026, 10, 1), date(2026, 10, 31))


def component(name, calc, value, ctype='earning', order=0):
    return SimpleNamespace(
        id=uuid4(), code=name.upper().replace(' ', '_'), name=name, component_type=ctype, calculation_type=calc,
        value=Decimal(str(value)), is_taxable=True, order=order, wage_treatment='',
        effective_from=date(1900, 1, 1), reset_override=False,
    )


EARNING_STRUCTURE = [
    component('Basic', 'percentage_of_ctc', 40, order=0),
    component('HRA', 'percentage_of_ctc', 16, order=1),
    component('Special Allowance', 'balance_to_ctc', 0, order=2),
]
ALL_PERCENT_OF_CTC = [   # the same shape with Special Allowance a plain 44% of CTC: nothing left for contributions
    component('Basic', 'percentage_of_ctc', 40, order=0),
    component('HRA', 'percentage_of_ctc', 16, order=1),
    component('Special Allowance', 'percentage_of_ctc', 44, order=2),
]
BALANCED_STRUCTURE = [
    component('Basic', 'percentage_of_ctc', 50, order=0),
    component('HRA', 'percentage_of_basic', 50, order=1),
    component('Special Allowance', 'balance_to_ctc', 0, order=2),
]


def run(annual_ctc, structure=EARNING_STRUCTURE, policy=None, statutory=None, variable=0, period=OCT,
        employed=None, pf=None):
    start, end = employed or period
    inputs = EngineInputs(
        annual_ctc=Decimal(annual_ctc), annual_variable_pay=Decimal(variable), components=structure,
        policy=policy or CompanyPolicy(employer_pf=True, employer_esi=True, gratuity=False, edli_admin=False),
        pf=pf or PfSettings(), period_start=period[0], period_end=period[1], employed_start=start, employed_end=end,
        statutory=statutory,
    )
    return calculate_payslip(inputs, PeriodExtras(cycle_month=period[0].month), structure=None, annual_ctc=annual_ctc)


def state_config(name='Karnataka', **values):
    defaults = dict(esi_applicable=False, pt_applicable=False, pt_slabs=[], deduction_free_gross_limit=Decimal('0'))
    defaults.update(values)
    return StatutoryConfig(state=State(name=name), **defaults)


class EmployerPfInCtcTests(SimpleTestCase):
    def test_employer_pf_is_carved_out_of_ctc(self):
        # 6,00,000 a year = 50,000 a month. Basic 40% = 20,000, HRA 16% = 8,000. PF wages = Basic + Special, about
        # 39,000 (> 25,000) -> employer PF 3,000, so Special = 50,000 - 28,000 - 3,000 = 19,000 and gross = 47,000.
        slip = run(600000)
        self.assertEqual((slip['basic'], slip['hra'], slip['special_allowance']),
                         (Decimal('20000.00'), Decimal('8000.00'), Decimal('19000.00')))
        self.assertEqual(slip['gross_earnings'], Decimal('47000.00'))
        self.assertEqual((slip['pf_employee'], slip['pf_employer']), (Decimal('3000'), Decimal('3000')))
        self.assertEqual((slip['pf_eps_employer'], slip['pf_epf_employer']), (Decimal('2083'), Decimal('917')))
        self.assertTrue(slip['calculation_details']['ctc']['reconciled'])
        # Employer PF is never deducted from take-home pay.
        self.assertEqual(slip['net_pay'], slip['gross_earnings'] - slip['total_deductions'])
        self.assertEqual(slip['total_deductions'], slip['pf_employee'] + slip['income_tax'])

    def test_employer_pf_outside_ctc(self):
        # Paid over and above: gross = the full 50,000; the employer's 3,000 is additional cost.
        slip = run(600000, policy=CompanyPolicy(employer_pf=False, employer_esi=False, gratuity=False))
        self.assertEqual(slip['gross_earnings'], Decimal('50000.00'))
        self.assertEqual((slip['basic'], slip['special_allowance']), (Decimal('20000.00'), Decimal('22000.00')))
        self.assertEqual(slip['pf_employer'], Decimal('3000'))
        # Employer total = PF 3,000 + gratuity (4.81% of 42,000 = 2,020). EDLI and admin charges are switched off in this
        # policy, so they are not charged to the employee (the company pays them with the PF challan).
        self.assertEqual(slip['gratuity_provision'], Decimal('2020'))
        self.assertEqual(slip['employer_contributions_total'], Decimal('5020'))

    def test_ctc_with_gratuity_included(self):
        # Special S = 50,000 - 28,000 - 3,000 PF - gratuity, gratuity = 4.81% of (20,000 + S):
        # S = 19,000 - 0.0481 (20,000 + S) -> wages 39,000 / 1.0481 = 37,210.19, gratuity 1,790, S = 17,210.
        # Check: wages 37,210 -> gratuity 1,789.80 -> 1,790; 45,210 + 3,000 + 1,790 = 50,000.
        slip = run(600000, policy=CompanyPolicy(employer_pf=True, employer_esi=True, gratuity=True))
        self.assertEqual(slip['gross_earnings'], Decimal('45210.00'))
        self.assertEqual(slip['gratuity_provision'], Decimal('1790'))
        self.assertEqual((slip['basic'], slip['hra'], slip['special_allowance']),
                         (Decimal('20000.00'), Decimal('8000.00'), Decimal('17210.00')))
        self.assertEqual(slip['gross_earnings'] + slip['pf_employer'] + slip['gratuity_provision'], Decimal('50000'))


class BalancingComponentTests(SimpleTestCase):
    def test_special_allowance_balances_to_the_exact_ctc(self):
        # 3,60,000 = 30,000 a month; Basic 50% of CTC = 15,000, HRA 50% of Basic = 7,500, Special balances.
        # PF wages W = 15,000 + S (< 25,000); S = 7,500 - 12% W - 4.81% W -> W = 22,500 / 1.1681 = 19,262.05:
        # PF 2,311, gratuity 927, S = 7,500 - 2,311 - 927 = 4,262. Check: W 19,262 -> PF 2,311.44 -> 2,311,
        # gratuity 926.50 -> 927 (half up); 26,762 + 2,311 + 927 = 30,000.
        slip = run(360000, structure=BALANCED_STRUCTURE,
                   policy=CompanyPolicy(employer_pf=True, employer_esi=True, gratuity=True))
        self.assertEqual(slip['gross_earnings'], Decimal('26762.00'))
        self.assertEqual((slip['basic'], slip['hra'], slip['special_allowance']),
                         (Decimal('15000.00'), Decimal('7500.00'), Decimal('4262.00')))
        self.assertEqual((slip['pf_employer'], slip['gratuity_provision']), (Decimal('2311'), Decimal('927')))
        self.assertEqual(slip['calculation_details']['ctc']['difference'], '0.00')

    def test_a_ctc_not_divisible_by_twelve_balances_to_the_paisa_shown(self):
        # 11,00,000 / 12 = 91,666.666... is shown as 91,666.67; gross + included contributions reach it exactly (they
        # stopped one paisa short when the balance was fitted under the unrounded figure).
        slip = run(1100000, structure=BALANCED_STRUCTURE,
                   policy=CompanyPolicy(employer_pf=True, employer_esi=True, gratuity=True))
        ctc = slip['calculation_details']['ctc']
        self.assertEqual((ctc['monthly_fixed_ctc'], ctc['difference']), ('91666.67', '0.00'))
        total = Decimal(ctc['gross_earnings']) + Decimal(ctc['included_employer_contributions'])
        self.assertEqual(total, Decimal('91666.67'))

    def test_negative_balancing_amount_is_an_error_not_a_negative_pay_line(self):
        structure = [component('Basic', 'fixed', 40000), component('Special Allowance', 'balance_to_ctc', 0, order=1)]
        slip = run(360000, structure=structure)
        self.assertEqual(slip['special_allowance'], Decimal('0.00'))
        codes = {issue['code'] for issue in slip['calculation_details']['issues']}
        self.assertIn('negative_balancing', codes)

    def test_circular_formula_is_reported(self):
        structure = [component('Basic', 'percentage_of_basic', 50)]
        codes = {issue['code'] for issue in run(360000, structure=structure)['calculation_details']['issues']}
        self.assertIn('circular_formula', codes)


class CtcAmountsTests(SimpleTestCase):
    def test_variable_pay_is_not_paid_monthly(self):
        slip = run(600000, variable=60000, policy=CompanyPolicy(employer_pf=False, employer_esi=False, gratuity=False))
        self.assertEqual(slip['gross_earnings'], Decimal('45000.00'))
        self.assertEqual(slip['monthly_ctc'], Decimal('50000.00'))

    def test_monthly_and_annual_ctc_reconcile_within_rounding(self):
        policy = CompanyPolicy(employer_pf=False, employer_esi=False, gratuity=False)
        slip = run(500000, policy=policy)   # 41,666.666... a month
        annual = slip['gross_earnings'] * 12
        self.assertLessEqual(abs(annual - Decimal('500000')), Decimal('0.12'))
        self.assertTrue(slip['calculation_details']['ctc']['reconciled'])

    def test_full_month_is_paid_without_attendance(self):
        # No attendance input exists: a full month pays the full amounts, with no loss of pay.
        slip = run(600000)
        self.assertEqual((slip['lop_days'], slip['lop_deduction']), (Decimal('0'), Decimal('0')))

    def test_mid_month_joiner_is_prorated_from_the_joining_date(self):
        full = run(600000)
        joiner = run(600000, employed=(date(2026, 10, 17), date(2026, 10, 31)))   # 15 of 31 days
        self.assertEqual(joiner['basic'], (full['basic'] * 15 / 31).quantize(Decimal('0.01')))


class EdliAndAdminChargesTests(SimpleTestCase):
    """What Annual CTC Includes > "EDLI and PF admin charges": on, they are charged to each employee out of CTC; off, the
    company pays them with the monthly PF challan and they are not calculated per employee."""

    def test_switched_off_they_are_not_charged_to_employees(self):
        slip = run(600000, policy=CompanyPolicy(employer_pf=True, employer_esi=True, gratuity=False, edli_admin=False))
        self.assertEqual((slip['edli_employer'], slip['pf_admin_employer']), (Decimal('0'), Decimal('0')))
        self.assertEqual(slip['employer_contributions_total'], slip['pf_employer'] + slip['gratuity_provision'])
        self.assertEqual(slip['calculation_details']['pf']['edli_wages'], '25000.00')   # still reported for the ECR

    def test_switched_on_they_are_charged_and_paid_out_of_ctc(self):
        # 50,000 - Basic 20,000 - HRA 8,000 - employer PF 3,000 - EDLI 125 - admin 125 (0.5% of 25,000 each) = 18,750
        slip = run(600000, policy=CompanyPolicy(employer_pf=True, employer_esi=True, gratuity=False, edli_admin=True))
        self.assertEqual((slip['edli_employer'], slip['pf_admin_employer']), (Decimal('125'), Decimal('125')))
        self.assertEqual(slip['special_allowance'], Decimal('18750.00'))
        self.assertEqual(slip['calculation_details']['ctc']['difference'], '0.00')


class EsiAndPtTests(SimpleTestCase):
    def test_esi_included_in_ctc(self):
        # 2,40,000 = 20,000 a month; ESI and PF in CTC. Basic 8,000, HRA 3,200; S = 8,800 - 12% (8,000 + S)
        # - 3.25% (11,200 + S) -> S = 7,476 / 1.1525 = 6,486.77: PF 1,738, ESI 575 (rounded up), S = 6,487.
        # Check: wages 14,487 -> PF 1,738.44 -> 1,738; gross 17,687 -> ESI 574.83 -> 575; 17,687 + 1,738 + 575 = 20,000.
        # Employee ESI 0.75% of 17,687 = 132.65 -> 133.
        statutory = state_config(esi_applicable=True)
        slip = run(240000, statutory=statutory)
        self.assertEqual(slip['gross_earnings'], Decimal('17687.00'))
        self.assertEqual((slip['pf_employer'], slip['esi_employer'], slip['esi_employee']),
                         (Decimal('1738'), Decimal('575'), Decimal('133')))

    def test_pt_follows_the_state_slabs(self):
        policy = CompanyPolicy(employer_pf=False, employer_esi=False, gratuity=False)
        karnataka = state_config('Karnataka', pt_applicable=True, pt_slabs=[
            {'min': 0, 'max': 24999, 'amount': 0}, {'min': 25000, 'max': None, 'amount': 200}])
        telangana = state_config('Telangana', pt_applicable=True, pt_slabs=[
            {'min': 0, 'max': 15000, 'amount': 0}, {'min': 15001, 'max': 20000, 'amount': 150},
            {'min': 20001, 'max': None, 'amount': 200}])
        self.assertEqual(run(216000, policy=policy, statutory=karnataka)['pt_deduction'], Decimal('0'))     # 18,000
        self.assertEqual(run(216000, policy=policy, statutory=telangana)['pt_deduction'], Decimal('150'))   # 18,000
        self.assertEqual(run(360000, policy=policy, statutory=karnataka)['pt_deduction'], Decimal('200'))   # 30,000

    def test_company_salary_limit_no_longer_removes_pf_or_esi(self):
        statutory = state_config(esi_applicable=True, deduction_free_gross_limit=Decimal('15000'))
        policy = CompanyPolicy(employer_pf=False, employer_esi=False, gratuity=False)
        slip = run(144000, policy=policy, statutory=statutory)   # 12,000 a month
        self.assertEqual(slip['pf_employee'], Decimal('1210'))   # 12% of Basic + Special (84% of 12,000 = 10,080)
        self.assertGreater(slip['esi_employee'], 0)
        codes = {issue['code'] for issue in slip['calculation_details']['issues']}
        self.assertIn('company_salary_limit', codes)

    def test_missing_state_configuration_is_reported(self):
        codes = {issue['code'] for issue in run(600000)['calculation_details']['issues']}
        self.assertIn('no_statutory_config', codes)
