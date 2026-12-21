"""% of CTC, % of Gross and the balancing component (services_ctc_earnings). Expected values are worked by hand per test.

Company policy "over and above" (no employer contribution paid out of CTC) keeps the arithmetic to the earnings alone where
the contribution is not what the test is about.
"""
from decimal import Decimal

from django.test import SimpleTestCase

from apps.payroll.services_ctc_breakdown import CompanyPolicy
from apps.payroll.tests_ctc_engine import ALL_PERCENT_OF_CTC, component, run

OVER_AND_ABOVE = CompanyPolicy(employer_pf=False, employer_esi=False, gratuity=False)


def issue_codes(slip) -> set:
    return {issue['code'] for issue in slip['calculation_details']['issues']}


class PercentOfCtcTests(SimpleTestCase):
    def test_a_percentage_of_ctc_is_of_the_ctc_itself(self):
        # 3,60,000 = 30,000 a month: Basic 40% = 12,000 and HRA 16% = 4,800, whatever the employer contributions are.
        slip = run(360000)
        self.assertEqual((slip['basic'], slip['hra']), (Decimal('12000.00'), Decimal('4800.00')))

    def test_percentages_using_the_whole_ctc_over_allocate_when_pf_is_paid_out_of_ctc(self):
        # 40% + 16% + 44% of 50,000 = 50,000 of earnings, and employer PF 3,000 is also due out of the same CTC.
        slip = run(600000, structure=ALL_PERCENT_OF_CTC)
        self.assertEqual(slip['gross_earnings'], Decimal('50000.00'))
        self.assertEqual(slip['calculation_details']['ctc']['difference'], '-3000.00')
        self.assertIn('ctc_over_allocated', issue_codes(slip))

    def test_the_same_percentages_reconcile_when_contributions_are_paid_over_and_above(self):
        slip = run(600000, structure=ALL_PERCENT_OF_CTC, policy=OVER_AND_ABOVE)
        self.assertEqual(slip['gross_earnings'], Decimal('50000.00'))
        self.assertTrue(slip['calculation_details']['ctc']['reconciled'])
        self.assertNotIn('ctc_over_allocated', issue_codes(slip))


class PercentOfGrossTests(SimpleTestCase):
    def test_with_a_balancing_component_the_gross_is_the_whole_ctc_available(self):
        # 30,000 a month, nothing paid out of CTC: gross = 30,000. Basic 40% of CTC = 12,000; Conveyance 10% of gross =
        # 3,000; Special balances: 30,000 - 12,000 - 3,000 = 15,000.
        structure = [
            component('Basic', 'percentage_of_ctc', 40, order=0),
            component('Conveyance Allowance', 'percentage_of_gross', 10, order=1),
            component('Special Allowance', 'balance_to_ctc', 0, order=2),
        ]
        slip = run(360000, structure=structure, policy=OVER_AND_ABOVE)
        self.assertEqual(slip['gross_earnings'], Decimal('30000.00'))
        self.assertEqual(slip['special_allowance'], Decimal('15000.00'))
        self.assertEqual(slip['other_earnings'], {'Conveyance Allowance': 3000.0})

    def test_without_a_balancing_component_the_other_earnings_are_grossed_up(self):
        # Basic fixed 20,000 and HRA 20% of gross: gross = 20,000 / (1 - 0.20) = 25,000, HRA 5,000. CTC 3,00,000 = 25,000.
        structure = [component('Basic', 'fixed', 20000, order=0), component('HRA', 'percentage_of_gross', 20, order=1)]
        slip = run(300000, structure=structure, policy=OVER_AND_ABOVE)
        self.assertEqual((slip['basic'], slip['hra'], slip['gross_earnings']),
                         (Decimal('20000.00'), Decimal('5000.00'), Decimal('25000.00')))
        self.assertTrue(slip['calculation_details']['ctc']['reconciled'])

    def test_percentages_of_gross_reaching_100_without_balancing_are_an_error(self):
        structure = [component('Basic', 'percentage_of_gross', 60, order=0),
                     component('Special Allowance', 'percentage_of_gross', 40, order=1)]
        self.assertIn('percent_of_gross_too_high', issue_codes(run(300000, structure=structure, policy=OVER_AND_ABOVE)))

    def test_basic_as_a_percentage_of_gross_with_hra_as_a_percentage_of_basic_is_circular(self):
        structure = [component('Basic', 'percentage_of_gross', 50, order=0),
                     component('HRA', 'percentage_of_basic', 40, order=1),
                     component('Special Allowance', 'balance_to_ctc', 0, order=2)]
        self.assertIn('circular_formula', issue_codes(run(300000, structure=structure, policy=OVER_AND_ABOVE)))
