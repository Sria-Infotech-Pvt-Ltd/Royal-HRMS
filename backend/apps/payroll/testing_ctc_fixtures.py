"""Shared synthetic set-up for the CTC / PF integration tests (no real employee data).

The structure is the company's default "Earning" shape: Basic 40% of CTC, HRA 16% of CTC, and Special Allowance as the
component that balances earnings to CTC. Employer contributions are paid on top of CTC (as in Frappe HR), so gross
earnings = CTC. EDLI and PF admin charges are paid by the company with the monthly PF challan, not per employee.
ESI is switched off in the fixture state and PT is a flat 200.

Hand calculation for Annual CTC 6,00,000 in November 2026 (PF wage ceiling 25,000 since 17 Sep 2026):
    monthly CTC                         50,000
    Basic 40% of 50,000 = 20,000; HRA 16% of 50,000 = 8,000; Special Allowance = 50,000 - 28,000 = 22,000
    gross = 50,000; statutory wages = Basic + Special = 42,000 (HRA is excluded and is 8,000 of 50,000, under the
        50% limit, so nothing is added back)
    PF base 25,000: employee PF 3,000; employer 3,000 = EPS 1,250 (8.33% of the 15,000 EPS wage ceiling = 1,249.50,
        rounded half up) + EPF 1,750
    gratuity provision 4.81% x 42,000 = 2,020.20 -> 2,020
    employer contributions 3,000 + 2,020 = 5,020 (on top of CTC; cost to company 55,020)
    PT 200; TDS 0 (new regime: 6,00,000 - 75,000 standard deduction is within the section 87A rebate)
    total deductions 3,200; net pay 46,800
"""
import datetime
from decimal import Decimal

from django.core.management import call_command
from django.test import TestCase
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import User
from apps.branch.models import Branch, City, State
from apps.payroll.models import (
    EmployeeSalaryConfig, PayrollCycle, PayrollSettings, SalaryComponent, SalaryStructure, StatutoryConfig,
)

CYCLE_START, CYCLE_END, PAY_DATE = datetime.date(2026, 11, 1), datetime.date(2026, 11, 30), datetime.date(2026, 12, 5)
D = Decimal

EXPECTED_6L = {
    'basic': D('20000'), 'hra': D('8000'), 'special_allowance': D('22000'), 'gross_earnings': D('50000'),
    'pf_wage_base': D('25000'), 'pf_employee': D('3000'), 'pf_employer': D('3000'), 'pf_eps_employer': D('1250'),
    'pf_epf_employer': D('1750'), 'edli_employer': D('0'), 'pf_admin_employer': D('0'),
    'gratuity_provision': D('2020'), 'employer_contributions_total': D('5020'), 'esi_employee': D('0'),
    'pt_deduction': D('200'), 'income_tax': D('0'), 'total_deductions': D('3200'), 'net_pay': D('46800'),
}


class CtcFixture(TestCase):
    def setUp(self):
        call_command('seed_statutory_schemes')
        call_command('seed_tax_year_config')
        PayrollSettings.objects.first() or PayrollSettings.objects.create()
        SalaryStructure.objects.update(is_default=False)
        self.structure = SalaryStructure.objects.create(name='Earning (fixture)', is_default=True)
        shape = (('Basic', SalaryComponent.CALC_PCT_CTC, 40), ('HRA', SalaryComponent.CALC_PCT_CTC, 16),
                 ('Special Allowance', SalaryComponent.CALC_BALANCE_CTC, 0))
        for order, (name, calculation_type, value) in enumerate(shape):
            SalaryComponent.objects.create(
                structure=self.structure, name=name, component_type=SalaryComponent.TYPE_EARNING,
                calculation_type=calculation_type, value=D(value), order=order * 10,
            )
        state = State.objects.create(name='Fixture State', code='FX')
        StatutoryConfig.objects.create(
            state=state, pt_applicable=True, pt_slabs=[{'min': 0, 'max': None, 'amount': 200}],
            esi_applicable=False, lwf_applicable=False, deduction_free_gross_limit=D('0'),
        )
        city = City.objects.create(name='Fixture City', state=state)
        self.branch_a = self._branch('FXA01', 'Fixture Code A', state, city)
        self.branch_b = self._branch('FXB01', 'Fixture Code B', state, city)
        self.admin = make_user('fx-admin@example.com', role=make_role(
            'fx_admin', permission_codenames=['payroll.view', 'payroll.create', 'payroll.edit', 'settings.edit'],
        ), employee_id='FXADM1', is_superuser=True)
        self.payroll_a = make_user('fx-payroll@example.com', role=make_role(
            'fx_payroll', permission_codenames=['payroll.view', 'payroll.create', 'payroll.edit'],
        ), employee_id='FXPAY1', branch=self.branch_a.branch_name)
        self.employee = self._employee('FX0001')
        self.client = APIClient()
        self.client.force_authenticate(user=self.admin)

    @staticmethod
    def _branch(code, name, state, city):
        return Branch.objects.create(
            branch_code=code, branch_name=name, address='Fixture Address', state=state, city=city,
            latitude=D('17.4'), longitude=D('78.4'), allowed_radius_meters=150,
        )

    def _employee(self, code, annual_ctc=D('600000'), branch=None) -> User:
        branch = branch or self.branch_a
        employee = make_user(
            f'{code.lower()}@example.com', role=make_role(f'fx_role_{code}'), employee_id=code,
            onboarding_status=User.ONBOARDING_COMPLETE, date_of_joining=datetime.date(2025, 1, 1),
            branch=branch.branch_name,
        )
        EmployeeSalaryConfig.objects.create(
            employee=employee, salary_structure=self.structure, annual_ctc=annual_ctc,
            effective_from=datetime.date(2025, 1, 1),
        )
        return employee

    def _cycle(self, status=PayrollCycle.STATUS_ATTENDANCE_APPROVED, branch=None, start=CYCLE_START, end=CYCLE_END):
        return PayrollCycle.objects.create(
            cycle_start=start, cycle_end=end, pay_date=end + datetime.timedelta(days=5), created_by=self.admin,
            status=status, payroll_method=PayrollCycle.METHOD_WITHOUT_ATTENDANCE, branch=branch or self.branch_a,
        )

    def assertFields(self, obj, expected: dict):
        for field, value in expected.items():
            actual = obj[field] if isinstance(obj, dict) else getattr(obj, field)
            self.assertEqual(D(str(actual)), value, field)
