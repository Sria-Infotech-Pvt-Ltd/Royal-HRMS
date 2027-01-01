"""% of CTC, % of Gross and the balancing component (services_ctc_earnings). Expected values are worked by hand per test.

Employer contributions are paid on top of CTC (as in Frappe HR), so the arithmetic is the earnings alone.
"""
from decimal import Decimal

from django.test import SimpleTestCase

from apps.payroll.services_ctc_breakdown import unrounded_earnings
from apps.payroll.services_ctc_preview import _annual_earning, _earnings, _summary
from apps.payroll.services_payroll_engine import PeriodExtras, calculate_payslip
from apps.payroll.tests_ctc_engine import ALL_PERCENT_OF_CTC, FRAPPE_STRUCTURE, component, engine_inputs, run


def issue_codes(slip) -> set:
    return {issue['code'] for issue in slip['calculation_details']['issues']}


class PercentOfCtcTests(SimpleTestCase):
    def test_a_percentage_of_ctc_is_of_the_ctc_itself(self):
        # 3,60,000 = 30,000 a month: Basic 40% = 12,000 and HRA 16% = 4,800, whatever the employer contributions are.
        slip = run(360000)
        self.assertEqual((slip['basic'], slip['hra']), (Decimal('12000.00'), Decimal('4800.00')))

    def test_percentages_using_the_whole_ctc_reconcile(self):
        # 40% + 16% + 44% of 50,000 = 50,000 of earnings; employer PF 3,000 is paid on top, not out of the same CTC.
        slip = run(600000, structure=ALL_PERCENT_OF_CTC)
        self.assertEqual(slip['gross_earnings'], Decimal('50000.00'))
        self.assertTrue(slip['calculation_details']['ctc']['reconciled'])
        self.assertNotIn('ctc_over_allocated', issue_codes(slip))


class AnnualFigureTests(SimpleTestCase):
    """1,00,000 a year is 8,333.33 a month: the year must still read 50% = 50,000, not 12 x 4,166.67 = 50,000.04."""

    def preview(self, annual_ctc, structure):
        inputs = engine_inputs(annual_ctc, structure=structure)
        slip = calculate_payslip(inputs, PeriodExtras(cycle_month=10), structure=None, annual_ctc=annual_ctc)
        rows = _earnings(slip, inputs.components, unrounded_earnings(inputs))
        return rows, _summary(slip, inputs, Decimal('0'), False, rows)

    def test_the_year_follows_the_percentages_and_the_month_is_what_payroll_pays(self):
        rows, summary = self.preview(100000, FRAPPE_STRUCTURE)
        self.assertEqual([row['monthly'] for row in rows], [Decimal('4166.67'), Decimal('1666.67'), Decimal('2499.99')])
        self.assertEqual([row['annual'] for row in rows], [Decimal('50000.00'), Decimal('20000.00'), Decimal('30000.00')])
        self.assertEqual((summary['gross_monthly'], summary['gross_annual']), (Decimal('8333.33'), Decimal('100000.00')))
        self.assertEqual(summary['net_annual'], summary['gross_annual'] - summary['employee_deductions_annual'])

    def test_percentages_without_a_balancing_component(self):
        rows, summary = self.preview(100000, ALL_PERCENT_OF_CTC)
        self.assertEqual([row['annual'] for row in rows], [Decimal('40000.00'), Decimal('16000.00'), Decimal('44000.00')])
        self.assertEqual(summary['gross_annual'], Decimal('100000.00'))

    def test_a_real_difference_is_never_hidden(self):
        self.assertEqual(_annual_earning(Decimal('5000'), Decimal('4000')), Decimal('48000.00'))
        self.assertEqual(_annual_earning(None, Decimal('4166.67')), Decimal('50000.04'))


class PercentOfGrossTests(SimpleTestCase):
    def test_with_a_balancing_component_the_gross_is_the_whole_ctc_available(self):
        # 30,000 a month, nothing paid out of CTC: gross = 30,000. Basic 40% of CTC = 12,000; Conveyance 10% of gross =
        # 3,000; Special balances: 30,000 - 12,000 - 3,000 = 15,000.
        structure = [
            component('Basic', 'percentage_of_ctc', 40, order=0),
            component('Conveyance Allowance', 'percentage_of_gross', 10, order=1),
            component('Special Allowance', 'balance_to_ctc', 0, order=2),
        ]
        slip = run(360000, structure=structure)
        self.assertEqual(slip['gross_earnings'], Decimal('30000.00'))
        self.assertEqual(slip['special_allowance'], Decimal('15000.00'))
        self.assertEqual(slip['other_earnings'], {'Conveyance Allowance': 3000.0})

    def test_without_a_balancing_component_the_other_earnings_are_grossed_up(self):
        # Basic fixed 20,000 and HRA 20% of gross: gross = 20,000 / (1 - 0.20) = 25,000, HRA 5,000. CTC 3,00,000 = 25,000.
        structure = [component('Basic', 'fixed', 20000, order=0), component('HRA', 'percentage_of_gross', 20, order=1)]
        slip = run(300000, structure=structure)
        self.assertEqual((slip['basic'], slip['hra'], slip['gross_earnings']),
                         (Decimal('20000.00'), Decimal('5000.00'), Decimal('25000.00')))
        self.assertTrue(slip['calculation_details']['ctc']['reconciled'])

    def test_percentages_of_gross_reaching_100_without_balancing_are_an_error(self):
        structure = [component('Basic', 'percentage_of_gross', 60, order=0),
                     component('Special Allowance', 'percentage_of_gross', 40, order=1)]
        self.assertIn('percent_of_gross_too_high', issue_codes(run(300000, structure=structure)))

    def test_basic_as_a_percentage_of_gross_with_hra_as_a_percentage_of_basic_is_circular(self):
        structure = [component('Basic', 'percentage_of_gross', 50, order=0),
                     component('HRA', 'percentage_of_basic', 40, order=1),
                     component('Special Allowance', 'balance_to_ctc', 0, order=2)]
        self.assertIn('circular_formula', issue_codes(run(300000, structure=structure)))
