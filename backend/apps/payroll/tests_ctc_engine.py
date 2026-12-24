"""CTC -> gross -> net with the calculation engine. Expected values are solved by hand (shown per test).

Structure "Earning" (the company default): Basic 40% of CTC, HRA 16% of CTC (excluded allowance), and Special Allowance
balancing earnings to CTC. % of CTC is a share of the monthly CTC itself (40% of 50,000 = 20,000). As in Frappe HR,
employer contributions (PF, ESI, gratuity) are paid on top of CTC, so gross earnings = the monthly fixed CTC.
"""
from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

from django.test import SimpleTestCase

from apps.branch.models import State
from apps.payroll.models import StatutoryConfig
from apps.payroll.services_ctc_breakdown import EMPLOYER_COSTS_ON_TOP, EngineInputs
from apps.payroll.services_ctc_preview import _summary
from apps.payroll.services_payroll_engine import PeriodExtras, calculate_payslip
from apps.payroll.services_pf_calculation import PfSettings

OCT = (date(2026, 10, 1), date(2026, 10, 31))
OCT_2025 = (date(2025, 10, 1), date(2025, 10, 31))   # before the Labour Codes (21 Nov 2025)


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
ALL_PERCENT_OF_CTC = [   # the same shape with Special Allowance a plain 44% of CTC: earnings use the whole CTC
    component('Basic', 'percentage_of_ctc', 40, order=0),
    component('HRA', 'percentage_of_ctc', 16, order=1),
    component('Special Allowance', 'percentage_of_ctc', 44, order=2),
]
BALANCED_STRUCTURE = [
    component('Basic', 'percentage_of_ctc', 50, order=0),
    component('HRA', 'percentage_of_basic', 50, order=1),
    component('Special Allowance', 'balance_to_ctc', 0, order=2),
]
FRAPPE_STRUCTURE = [   # the Frappe HR salary structure the figures were compared with
    component('Basic', 'percentage_of_ctc', 50, order=0),
    component('HRA', 'percentage_of_ctc', 20, order=1),
    component('Special Allowance', 'balance_to_ctc', 0, order=2),
]
TELANGANA_PT = [{'min': 0, 'max': 15000, 'amount': 0}, {'min': 15001, 'max': 20000, 'amount': 150},
                {'min': 20001, 'max': None, 'amount': 200}]


def engine_inputs(annual_ctc, structure=EARNING_STRUCTURE, statutory=None, variable=0, period=OCT, employed=None,
                  pf=None, esi_covered_earlier=False):
    start, end = employed or period
    return EngineInputs(
        annual_ctc=Decimal(annual_ctc), annual_variable_pay=Decimal(variable), components=structure,
        policy=EMPLOYER_COSTS_ON_TOP, pf=pf or PfSettings(), period_start=period[0], period_end=period[1],
        employed_start=start, employed_end=end, statutory=statutory, esi_covered_earlier=esi_covered_earlier,
    )


def run(annual_ctc, **options):
    inputs = engine_inputs(annual_ctc, **options)
    extras = PeriodExtras(cycle_month=inputs.period_start.month)
    return calculate_payslip(inputs, extras, structure=None, annual_ctc=annual_ctc)


def state_config(name='Karnataka', **values):
    defaults = dict(esi_applicable=False, pt_applicable=False, pt_slabs=[], deduction_free_gross_limit=Decimal('0'))
    defaults.update(values)
    return StatutoryConfig(state=State(name=name), **defaults)


class EmployerContributionsOnTopTests(SimpleTestCase):
    def test_employer_contributions_are_paid_on_top_of_ctc(self):
        # 6,00,000 a year = 50,000 a month = gross. Basic 40% = 20,000, HRA 16% = 8,000, Special = 22,000.
        # Statutory wages = Basic + Special = 42,000 (> 25,000): PF 12% of 25,000 = 3,000 each side; EPS on the 15,000
        # EPS ceiling = 1,250, EPF 1,750; gratuity 4.81% of 42,000 = 2,020.20 -> 2,020; employer total 5,020, on top.
        slip = run(600000)
        self.assertEqual((slip['basic'], slip['hra'], slip['special_allowance']),
                         (Decimal('20000.00'), Decimal('8000.00'), Decimal('22000.00')))
        self.assertEqual(slip['gross_earnings'], Decimal('50000.00'))
        self.assertEqual((slip['pf_employee'], slip['pf_employer']), (Decimal('3000'), Decimal('3000')))
        self.assertEqual((slip['pf_eps_employer'], slip['pf_epf_employer']), (Decimal('1250'), Decimal('1750')))
        self.assertEqual(slip['gratuity_provision'], Decimal('2020'))
        self.assertEqual(slip['employer_contributions_total'], Decimal('5020'))
        ctc = slip['calculation_details']['ctc']
        self.assertTrue(ctc['reconciled'])
        self.assertEqual(Decimal(ctc['included_employer_contributions']), Decimal('0'))
        # Employer contributions are never deducted from take-home pay.
        self.assertEqual(slip['net_pay'], slip['gross_earnings'] - slip['total_deductions'])
        self.assertEqual(slip['total_deductions'], slip['pf_employee'] + slip['income_tax'])

    def test_edli_and_admin_charges_are_not_charged_per_employee(self):
        # The company pays them with the monthly PF challan; the EDLI wages are still reported for the ECR.
        slip = run(600000)
        self.assertEqual((slip['edli_employer'], slip['pf_admin_employer']), (Decimal('0'), Decimal('0')))
        self.assertEqual(slip['employer_contributions_total'], slip['pf_employer'] + slip['gratuity_provision'])
        self.assertEqual(slip['calculation_details']['pf']['edli_wages'], '25000.00')


class BalancingComponentTests(SimpleTestCase):
    def test_special_allowance_balances_to_the_exact_ctc(self):
        # 3,60,000 = 30,000 a month; Basic 50% of CTC = 15,000, HRA 50% of Basic = 7,500, Special = 7,500.
        # Wages 22,500 (< 25,000): PF 2,700; gratuity 4.81% of 22,500 = 1,082.25 -> 1,082.
        slip = run(360000, structure=BALANCED_STRUCTURE)
        self.assertEqual(slip['gross_earnings'], Decimal('30000.00'))
        self.assertEqual((slip['basic'], slip['hra'], slip['special_allowance']),
                         (Decimal('15000.00'), Decimal('7500.00'), Decimal('7500.00')))
        self.assertEqual((slip['pf_employer'], slip['gratuity_provision']), (Decimal('2700'), Decimal('1082')))
        self.assertEqual(slip['calculation_details']['ctc']['difference'], '0.00')

    def test_a_ctc_not_divisible_by_twelve_balances_to_the_paisa_shown(self):
        # 11,00,000 / 12 = 91,666.666... is shown as 91,666.67, and the gross reaches it exactly.
        slip = run(1100000, structure=BALANCED_STRUCTURE)
        ctc = slip['calculation_details']['ctc']
        self.assertEqual((ctc['monthly_fixed_ctc'], ctc['difference']), ('91666.67', '0.00'))
        self.assertEqual(Decimal(ctc['gross_earnings']), Decimal('91666.67'))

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
        slip = run(600000, variable=60000)
        self.assertEqual(slip['gross_earnings'], Decimal('45000.00'))
        self.assertEqual(slip['monthly_ctc'], Decimal('50000.00'))

    def test_monthly_and_annual_ctc_reconcile_within_rounding(self):
        slip = run(500000)   # 41,666.666... a month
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


def telangana(**values):
    return state_config('Telangana', **{'esi_applicable': True, 'pt_applicable': True, 'pt_slabs': TELANGANA_PT, **values})


def issue_codes(slip) -> set:
    return {issue['code'] for issue in slip['calculation_details']['issues']}


class FrappeSpecTests(SimpleTestCase):
    """The agreed test: base 20,000, full month, Telangana with ESI on (Basic 50%, HRA 20%, Special Allowance balance)."""

    def test_employee_side(self):
        # Gross 20,000: Basic 10,000, HRA 4,000, Special 6,000. PF 12% of 16,000 = 1,920. ESI wages = Basic + Special =
        # 16,000: employee 0.75% = 120. Telangana PT on 20,000 = 150. Total 2,190; net 17,810.
        slip = run(240000, structure=FRAPPE_STRUCTURE, statutory=telangana())
        self.assertEqual((slip['basic'], slip['hra'], slip['special_allowance']),
                         (Decimal('10000.00'), Decimal('4000.00'), Decimal('6000.00')))
        self.assertEqual(slip['gross_earnings'], Decimal('20000.00'))
        self.assertEqual((slip['pf_employee'], slip['esi_employee'], slip['pt_deduction']),
                         (Decimal('1920'), Decimal('120'), Decimal('150')))
        self.assertEqual((slip['total_deductions'], slip['net_pay']), (Decimal('2190'), Decimal('17810.00')))
        self.assertEqual(slip['calculation_details']['esi']['wage'], '16000.00')

    def test_employer_side(self):
        # Employer PF total = employee PF 1,920: EPS 8.33% of min(16,000, 15,000) = 1,249.50 -> 1,250; EPF 670.
        # ESI 3.25% of 16,000 = 520; gratuity 4.81% of 16,000 = 769.60 -> 770. Total 3,210 (never deducted from net).
        slip = run(240000, structure=FRAPPE_STRUCTURE, statutory=telangana())
        self.assertEqual(slip['pf_employer'], slip['pf_employee'])
        self.assertEqual((slip['pf_eps_employer'], slip['pf_epf_employer']), (Decimal('1250'), Decimal('670')))
        self.assertEqual((slip['esi_employer'], slip['gratuity_provision']), (Decimal('520'), Decimal('770')))
        self.assertEqual(slip['employer_contributions_total'], Decimal('3210'))

    def test_annual_figures(self):
        inputs = engine_inputs(240000, structure=FRAPPE_STRUCTURE, statutory=telangana())
        slip = calculate_payslip(inputs, PeriodExtras(cycle_month=10), structure=None, annual_ctc=240000)
        summary = _summary(slip, inputs, Decimal('0'), has_declaration=False)
        annual = ('employee_deductions_annual', 'net_annual', 'employer_contributions_annual')
        self.assertEqual(tuple(summary[key] for key in annual),
                         (Decimal('26280.00'), Decimal('213720.00'), Decimal('38520.00')))

    def test_no_esi_switched_off_warning_once_esi_applies(self):
        self.assertNotIn('esi_switched_off', issue_codes(run(240000, structure=FRAPPE_STRUCTURE, statutory=telangana())))
        switched_off = run(240000, structure=FRAPPE_STRUCTURE, statutory=telangana(esi_applicable=False))
        self.assertIn('esi_switched_off', issue_codes(switched_off))
        self.assertEqual(switched_off['esi_employee'], Decimal('0'))


class EsiCoverageTests(SimpleTestCase):
    def test_gross_above_21000_is_not_covered(self):
        slip = run(264000, structure=FRAPPE_STRUCTURE, statutory=telangana())   # gross 22,000
        self.assertEqual((slip['esi_employee'], slip['esi_employer']), (Decimal('0'), Decimal('0')))

    def test_covered_earlier_in_the_contribution_period_continues_to_its_end(self):
        # Gross rose to 22,000 after being covered earlier in Oct-Mar: ESI continues. ESI wages 17,600:
        # employee 0.75% = 132; employer 3.25% = 572.
        slip = run(264000, structure=FRAPPE_STRUCTURE, statutory=telangana(), esi_covered_earlier=True)
        self.assertEqual((slip['esi_employee'], slip['esi_employer']), (Decimal('132'), Decimal('572')))

    def test_esi_is_rounded_up_to_the_next_rupee(self):
        # 2,10,000 = 17,500: ESI wages 14,000 -> 0.75% = 105 exactly; 2,10,600 = 17,550: wages 14,040 -> 105.30 -> 106.
        self.assertEqual(run(210000, structure=FRAPPE_STRUCTURE, statutory=telangana())['esi_employee'], Decimal('105'))
        self.assertEqual(run(210600, structure=FRAPPE_STRUCTURE, statutory=telangana())['esi_employee'], Decimal('106'))


class EsiAndPtTests(SimpleTestCase):

    def test_before_the_labour_codes_esi_is_on_gross_pay(self):
        # October 2025: ESI wages are the gross 20,000: employee 0.75% = 150, employer 3.25% = 650.
        slip = run(240000, structure=FRAPPE_STRUCTURE, statutory=state_config(esi_applicable=True), period=OCT_2025)
        self.assertEqual((slip['esi_employee'], slip['esi_employer']), (Decimal('150'), Decimal('650')))
        self.assertEqual(slip['calculation_details']['esi']['wage'], '20000.00')

    def test_pt_follows_the_state_slabs(self):
        karnataka = state_config('Karnataka', pt_applicable=True, pt_slabs=[
            {'min': 0, 'max': 24999, 'amount': 0}, {'min': 25000, 'max': None, 'amount': 200}])
        telangana = state_config('Telangana', pt_applicable=True, pt_slabs=TELANGANA_PT)
        self.assertEqual(run(216000, statutory=karnataka)['pt_deduction'], Decimal('0'))     # 18,000
        self.assertEqual(run(216000, statutory=telangana)['pt_deduction'], Decimal('150'))   # 18,000
        self.assertEqual(run(360000, statutory=karnataka)['pt_deduction'], Decimal('200'))   # 30,000

    def test_company_salary_limit_no_longer_removes_pf_or_esi(self):
        statutory = state_config(esi_applicable=True, deduction_free_gross_limit=Decimal('15000'))
        slip = run(144000, statutory=statutory)   # 12,000 a month
        self.assertEqual(slip['pf_employee'], Decimal('1210'))   # 12% of Basic + Special (84% of 12,000 = 10,080)
        self.assertGreater(slip['esi_employee'], 0)
        codes = {issue['code'] for issue in slip['calculation_details']['issues']}
        self.assertIn('company_salary_limit', codes)

    def test_missing_state_configuration_is_reported(self):
        codes = {issue['code'] for issue in run(600000)['calculation_details']['issues']}
        self.assertIn('no_statutory_config', codes)
