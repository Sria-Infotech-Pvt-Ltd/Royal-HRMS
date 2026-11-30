"""The payroll formula language and the structure order checks (pure code, no database)."""
from decimal import Decimal

from django.test import SimpleTestCase

from apps.payroll.formula_engine import FormulaError, evaluate_amount, evaluate_condition, referenced_names
from apps.payroll.structure_rules import StructureRow, check_rows

CONTEXT = {'base': Decimal('30000'), 'payment_days': Decimal('28'), 'total_working_days': Decimal('30'),
           'BASIC': Decimal('15000'), 'branch': 'Hyderabad', 'grade': 'L3'}


class ArithmeticTests(SimpleTestCase):
    def test_arithmetic_is_decimal_and_follows_precedence(self):
        self.assertEqual(evaluate_amount('base * 0.4 + 1000', CONTEXT), Decimal('13000.0'))
        self.assertEqual(evaluate_amount('(base - BASIC) / 2', CONTEXT), Decimal('7500'))
        self.assertEqual(evaluate_amount('-BASIC + 20000', CONTEXT), Decimal('5000'))
        self.assertIsInstance(evaluate_amount('0.1 + 0.2', CONTEXT), Decimal)
        self.assertEqual(evaluate_amount('0.1 + 0.2', CONTEXT), Decimal('0.3'))   # no binary-float drift

    def test_whitelisted_functions(self):
        self.assertEqual(evaluate_amount('min(BASIC * 0.12, 1800)', CONTEXT), Decimal('1800'))
        self.assertEqual(evaluate_amount('max(base, 50000)', CONTEXT), Decimal('50000'))
        self.assertEqual(evaluate_amount('round(base * payment_days / total_working_days)', CONTEXT), Decimal('28000'))
        self.assertEqual(evaluate_amount('round(10.555, 2)', CONTEXT), Decimal('10.56'))
        self.assertEqual(evaluate_amount('floor(10.9) + ceil(10.1) + abs(-3)', CONTEXT), Decimal('24'))

    def test_conditional_expression(self):
        self.assertEqual(evaluate_amount('2000 if branch == "Hyderabad" else 1500', CONTEXT), Decimal('2000'))
        self.assertEqual(evaluate_amount('0 if base > 50000 else base * 0.0075', CONTEXT), Decimal('225.0000'))


class ConditionTests(SimpleTestCase):
    def test_blank_condition_always_holds(self):
        self.assertTrue(evaluate_condition('', CONTEXT))
        self.assertTrue(evaluate_condition('   ', CONTEXT))

    def test_comparisons_and_logic(self):
        self.assertTrue(evaluate_condition('base > 21000 and grade == "L3"', CONTEXT))
        self.assertFalse(evaluate_condition('not (base > 21000)', CONTEXT))
        self.assertTrue(evaluate_condition('base < 10000 or branch != "Pune"', CONTEXT))
        self.assertTrue(evaluate_condition('20000 < base <= 30000', CONTEXT))   # chained comparison

    def test_comparing_text_with_a_number_is_a_clear_error(self):
        with self.assertRaisesMessage(FormulaError, 'compares text with a number'):
            evaluate_condition('branch > 5', CONTEXT)


class SafetyTests(SimpleTestCase):
    def test_anything_outside_the_language_is_refused_before_it_runs(self):
        for source in ('__import__("os")', 'base.__class__', 'CONTEXT["x"]', '[1, 2]', 'lambda: 1',
                       'open("x")', 'eval("1")', 'base ** 2', 'f"{base}"', 'sum(1, 2)'):
            with self.subTest(source=source), self.assertRaises(FormulaError):
                evaluate_amount(source, CONTEXT)

    def test_unknown_names_divide_by_zero_and_bad_syntax_give_readable_messages(self):
        with self.assertRaisesMessage(FormulaError, '"HRA" is not known here'):
            evaluate_amount('HRA * 2', CONTEXT)
        with self.assertRaisesMessage(FormulaError, 'divides by zero'):
            evaluate_amount('base / (payment_days - 28)', CONTEXT)
        with self.assertRaisesMessage(FormulaError, 'could not be read'):
            evaluate_amount('base * (0.4', CONTEXT)
        with self.assertRaisesMessage(FormulaError, 'empty'):
            evaluate_amount('', CONTEXT)

    def test_function_names_are_not_counted_as_references(self):
        self.assertEqual(referenced_names('round(min(BASIC, base) * 0.5)'), frozenset({'BASIC', 'base'}))
        self.assertEqual(referenced_names(''), frozenset())


class StructureOrderTests(SimpleTestCase):
    def rows(self, *specs):
        return [StructureRow(abbreviation=a, label=a.title(), formula=f, condition=c) for a, f, c in specs]

    def test_a_valid_structure_has_no_problems(self):
        rows = self.rows(('BASIC', 'base * 0.5', ''), ('HRA', 'BASIC * 0.4', ''), ('PF', 'min(BASIC, 15000) * 0.12', 'base > 0'))
        self.assertEqual(check_rows(rows), [])

    def test_forward_reference_is_refused_and_names_both_components(self):
        problems = check_rows(self.rows(('HRA', 'BASIC * 0.4', ''), ('BASIC', 'base * 0.5', '')))
        self.assertEqual(len(problems), 1)
        self.assertIn('Hra (HRA)', problems[0])
        self.assertIn('"BASIC" is calculated later', problems[0])

    def test_self_reference_unknown_name_bad_formula_and_duplicates_are_each_reported(self):
        problems = check_rows(self.rows(
            ('BASIC', 'BASIC + 1', ''), ('HRA', 'DA * 0.4', ''), ('SPL', 'base *', ''), ('SPL', '0', ''),
            ('BONUS', '1000', 'HRA >'),
        ))
        text = '\n'.join(problems)
        self.assertIn('refers to itself', text)
        self.assertIn('"DA" is not a component', text)
        self.assertIn('Spl (SPL): formula "base *"', text)
        self.assertIn('in the structure twice', text)
        self.assertIn('Bonus (BONUS): condition "HRA >"', text)

    def test_a_cycle_shows_up_as_a_forward_reference(self):
        problems = check_rows(self.rows(('A', 'B + 1', ''), ('B', 'A + 1', '')))
        self.assertTrue(any('"B" is calculated later' in problem for problem in problems))


class RoundingTests(SimpleTestCase):
    """Fix 1: round() and per-component rounding use half-up by default; half-even is the alternative setting."""

    def test_half_up_is_the_default(self):
        from apps.payroll.formula_engine import evaluate_amount
        self.assertEqual(evaluate_amount('round(2.5)', {}), Decimal('3'))
        self.assertEqual(evaluate_amount('round(-2.5)', {}), Decimal('-3'))
        self.assertEqual(evaluate_amount('round(2.45, 1)', {}), Decimal('2.5'))

    def test_half_even_when_chosen(self):
        from apps.payroll.formula_engine import evaluate_amount
        self.assertEqual(evaluate_amount('round(2.5)', {}, rounding='half_even'), Decimal('2'))
        self.assertEqual(evaluate_amount('round(3.5)', {}, rounding='half_even'), Decimal('4'))

    def test_component_rounding_modes_and_steps(self):
        from apps.payroll.formula_engine import round_component
        self.assertEqual(round_component(Decimal('1234.5'), 'round', 1), Decimal('1235'))
        self.assertEqual(round_component(Decimal('-2.5'), 'round', 1), Decimal('-3'))
        self.assertEqual(round_component(Decimal('2.5'), 'round', 1, rounding='half_even'), Decimal('2'))
        self.assertEqual(round_component(Decimal('1234.01'), 'ceiling', 1), Decimal('1235'))
        self.assertEqual(round_component(Decimal('1239.99'), 'floor', 10), Decimal('1230'))
        self.assertEqual(round_component(Decimal('2.45'), 'round', Decimal('0.1')), Decimal('2.5'))
        self.assertEqual(round_component(Decimal('7.777'), 'none', 1), Decimal('7.777'))
