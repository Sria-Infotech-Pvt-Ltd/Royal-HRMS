"""The compensation table on offer and appointment letters."""
from datetime import date
from decimal import Decimal

from django.test import TestCase

from apps.accounts.factories import make_role, make_user
from apps.accounts.services_letter import employee_context
from apps.payroll.models_pay_component import PayComponent
from apps.payroll.models_pay_structure import PayStructure, PayStructureComponent
from apps.payroll.services_compensation import create_compensation
from apps.payroll.services_letter_salary import TOTAL_LABEL, salary_rows_for_letter


def _employee():
    return make_user('letter.salary@example.com', role=make_role('letter_salary_role'), password='TestPass123!')


def _component(code, name, category, order):
    PayComponent.objects.update_or_create(
        code=code, defaults={'name': name, 'category': category, 'calculation_method': 'fixed', 'display_order': order})


def _structure():
    _component('BASIC', 'Basic', PayComponent.CATEGORY_EARNING, 1)
    _component('HRA', 'HRA', PayComponent.CATEGORY_EARNING, 2)
    _component('PF_EE', 'Provident fund', PayComponent.CATEGORY_DEDUCTION, 3)
    structure = PayStructure.objects.create(code='LETTER_SAL', name='Letter salary', status=PayStructure.STATUS_PUBLISHED)
    for code, pct in (('BASIC', 40), ('HRA', 20), ('PF_EE', 5)):
        PayStructureComponent.objects.create(structure=structure, component_code=code, calculation_method='percentage',
                                             base_component_code='CTC_MONTHLY', value=Decimal(pct))
    return structure


class SalaryRowsTests(TestCase):
    def test_earnings_only_in_order_with_a_total(self):
        employee = _employee()
        create_compensation(employee, Decimal('1200000'), date(2026, 1, 1), pay_structure=_structure())
        rows = salary_rows_for_letter(employee, date(2026, 6, 1))
        self.assertEqual([row[0] for row in rows], ['Basic', 'HRA', TOTAL_LABEL])
        self.assertEqual(rows[0][1:], ('INR 40,000.00', 'INR 4,80,000.00'))
        self.assertEqual(rows[-1][1], 'INR 60,000.00')

    def test_no_compensation_means_no_table(self):
        self.assertEqual(salary_rows_for_letter(_employee(), date(2026, 6, 1)), [])

    def test_the_letter_context_carries_the_rows(self):
        employee = _employee()
        create_compensation(employee, Decimal('1200000'), date(2026, 1, 1), pay_structure=_structure())
        self.assertEqual(employee_context(employee, letter_date=date(2026, 6, 1))['salary_rows'][-1][0], TOTAL_LABEL)
