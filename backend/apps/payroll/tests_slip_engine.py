"""The pure salary slip calculator (no database): proration, statistical and conditional components, additional salary,
mid-period revision, net rounding, words, and failures that name the employee and component."""
from datetime import date
from decimal import Decimal

from django.test import SimpleTestCase

from apps.payroll.amount_words import amount_in_words
from apps.payroll.slip_engine import AdditionalItem, ComponentSpec, Segment, SlipCalculationError, SlipInput, calculate

D = Decimal
BASIC = ComponentSpec('BASIC', 'Basic', 'earning', formula='base * 0.5', depends_on_payment_days=True)
HRA = ComponentSpec('HRA', 'HRA', 'earning', formula='BASIC * 0.4')          # reads the prorated BASIC
SPECIAL = ComponentSpec('SPECIAL', 'Special', 'earning', formula='base - base * 0.5 - base * 0.2', depends_on_payment_days=True)
PF = ComponentSpec('PF', 'Provident fund', 'deduction', formula='round(min(BASIC, 15000) * 0.12)')
ROWS = (BASIC, HRA, SPECIAL, PF)


def slip(*segments, total=D('30'), **extra):
    return SlipInput(employee_code='FX001', total_working_days=total, employee_fields={'grade': 'L3', 'branch': 'Hyderabad'},
                     segments=tuple(segments), **extra)


def seg(payment_days, base=D('30000'), rows=ROWS, start=date(2026, 4, 1), end=date(2026, 4, 30)):
    return Segment(start=start, end=end, base=base, variable=D('0'), payment_days=D(payment_days), rows=rows)


def amounts(result):
    return {line.abbreviation: line.amount for line in result.lines}


class FullMonthTests(SimpleTestCase):
    def test_full_month_totals_and_words(self):
        result = calculate(slip(seg('30')))
        self.assertEqual(amounts(result), {'BASIC': D('15000.00'), 'HRA': D('6000.00'), 'SPECIAL': D('9000.00'), 'PF': D('1800.00')})
        self.assertEqual((result.gross_pay, result.total_deduction, result.net_pay), (D('30000.00'), D('1800.00'), D('28200.00')))
        self.assertEqual(result.net_pay_in_words, 'Rupees Twenty Eight Thousand Two Hundred Only')

    def test_default_amount_is_before_proration(self):
        line = next(line for line in calculate(slip(seg('15'))).lines if line.abbreviation == 'BASIC')
        self.assertEqual((line.default_amount, line.amount), (D('15000.00'), D('7500.00')))


class ProrationTests(SimpleTestCase):
    def test_partial_month_prorates_only_payment_day_components(self):
        result = amounts(calculate(slip(seg('20'))))
        self.assertEqual(result['BASIC'], D('10000.00'))
        self.assertEqual(result['HRA'], D('4000.00'))       # not prorated itself, but reads the prorated BASIC
        self.assertEqual(result['SPECIAL'], D('6000.00'))

    def test_zero_payment_days_pays_nothing_prorated(self):
        result = calculate(slip(seg('0')))
        self.assertEqual(amounts(result)['BASIC'], D('0.00'))
        self.assertEqual(result.gross_pay, D('0.00'))

    def test_dividing_by_zero_payment_days_fails_naming_employee_component_and_formula(self):
        per_day = ComponentSpec('PERDAY', 'Per day check', 'earning', formula='base / payment_days')
        with self.assertRaises(SlipCalculationError) as caught:
            calculate(slip(seg('0', rows=(BASIC, per_day))))
        message = caught.exception.problems[0]
        self.assertEqual(message, 'FX001: Per day check (PERDAY) formula "base / payment_days" - It divides by zero.')
        self.assertNotIn('30000', message)   # never an amount

    def test_a_period_without_working_days_is_refused(self):
        with self.assertRaises(SlipCalculationError):
            calculate(slip(seg('0'), total=D('0')))


class ComponentRuleTests(SimpleTestCase):
    def test_statistical_component_is_calculated_but_not_in_totals(self):
        ctc = ComponentSpec('CTC_STAT', 'CTC (statistical)', 'earning', formula='base * 12', is_statistical=True)
        result = calculate(slip(seg('30', rows=ROWS + (ctc,))))
        self.assertEqual(amounts(result)['CTC_STAT'], D('360000.00'))
        self.assertEqual(result.gross_pay, D('30000.00'))

    def test_conditional_component_off_is_zero(self):
        pt = ComponentSpec('PT', 'Professional tax', 'deduction', formula='200', condition='branch == "Pune"')
        result = calculate(slip(seg('30', rows=ROWS + (pt,))))
        self.assertEqual(amounts(result)['PT'], D('0.00'))
        self.assertEqual(result.total_deduction, D('1800.00'))

    def test_component_rounding_and_net_pay_rounding(self):
        odd = ComponentSpec('ODD', 'Odd allowance', 'earning', formula='100.5', rounding_mode='round', rounding_step=D('1'))
        cents = ComponentSpec('CENTS', 'Cents', 'earning', formula='0.49')
        result = calculate(slip(seg('30', rows=(odd, cents))))
        self.assertEqual(amounts(result)['ODD'], D('101.00'))                 # half up
        self.assertEqual((result.net_pay, result.rounded_total), (D('101.49'), D('101')))
        self.assertEqual(calculate(slip(seg('30', rows=(odd, cents)), net_pay_rounding='up')).rounded_total, D('102'))
        self.assertEqual(calculate(slip(seg('30', rows=(odd, cents)), net_pay_rounding='none')).rounded_total, D('101.49'))


class AdditionalSalaryTests(SimpleTestCase):
    def test_additional_salary_is_added_or_overwrites(self):
        bonus = AdditionalItem('BONUS', 'Bonus', 'earning', D('5000'))
        extra_hra = AdditionalItem('HRA', 'HRA', 'earning', D('500'))
        replace_pf = AdditionalItem('PF', 'Provident fund', 'deduction', D('1000'), overwrite=True)
        result = calculate(slip(seg('30'), additional=(bonus, extra_hra, replace_pf)))
        values = amounts(result)
        self.assertEqual((values['BONUS'], values['HRA'], values['PF']), (D('5000.00'), D('6500.00'), D('1000.00')))
        hra = next(line for line in result.lines if line.abbreviation == 'HRA')
        self.assertEqual(hra.additional_amount, D('500.00'))
        self.assertEqual(result.gross_pay, D('35500.00'))


class MidPeriodRevisionTests(SimpleTestCase):
    def test_two_assignments_in_one_period(self):
        first = seg('14', base=D('30000'), end=date(2026, 4, 14))
        second = seg('16', base=D('36000'), start=date(2026, 4, 15))
        result = amounts(calculate(slip(first, second)))
        # BASIC is prorated, so each part pays its own days: 15000*14/30 + 18000*16/30 = 7000 + 9600
        self.assertEqual(result['BASIC'], D('16600.00'))
        # HRA is not prorated: it comes from the salary in force at the end (it reads that segment's BASIC: 9600 * 0.4)
        self.assertEqual(result['HRA'], D('3840.00'))


class WordsTests(SimpleTestCase):
    def test_indian_numbering(self):
        self.assertEqual(amount_in_words(D('1234567.50')), 'Rupees Twelve Lakh Thirty Four Thousand Five Hundred Sixty Seven and Fifty Paise Only')
        self.assertEqual(amount_in_words(D('0')), 'Rupees Zero Only')
        self.assertEqual(amount_in_words(D('210000000')), 'Rupees Twenty One Crore Only')
