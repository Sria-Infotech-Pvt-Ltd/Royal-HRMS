"""The company's salary limit for statutory deductions (StatutoryConfig.deduction_free_gross_limit): an employee whose
full-month gross is at or below it has no PF, ESI, PT or LWF, neither their own share nor the employer's. 0 = off."""
from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace

from django.core.management import call_command
from django.test import TestCase
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import AuditLog
from apps.branch.models import State
from apps.payroll.engine.legacy import _compute_employee_payslip
from apps.payroll.models import SalaryComponent, SalaryStructure, StatutoryConfig

STATUTORY_FIELDS = ('pf_employee', 'pf_employer', 'esi_employee', 'esi_employer', 'pt_deduction', 'lwf_employee', 'lwf_employer')


class DeductionFreeLimitTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('seed_statutory_schemes')
        call_command('seed_tax_year_config')
        cls.structure = SalaryStructure.objects.create(name='Deduction limit structure')
        SalaryComponent.objects.create(
            structure=cls.structure, name='Basic', component_type=SalaryComponent.TYPE_EARNING,
            calculation_type=SalaryComponent.CALC_PCT_CTC, value=Decimal('100'), order=0,
        )
        cls.state = State.objects.create(name='LimitState', code='LS')
        cls.statutory = StatutoryConfig.objects.create(
            state=cls.state,
            pt_applicable=True, pt_slabs=[{'min': 0, 'max': None, 'amount': 200}],
            esi_applicable=True, esi_wage_ceiling=Decimal('21000'),
            esi_employee_rate=Decimal('0.75'), esi_employer_rate=Decimal('3.25'),
            lwf_applicable=True, lwf_employee_amount=Decimal('20'), lwf_employer_amount=Decimal('40'),
            lwf_frequency=StatutoryConfig.LWF_MONTHLY,
        )

    def _payslip(self, monthly_salary, limit='0', proration_factor=Decimal('1')):
        self.statutory.deduction_free_gross_limit = Decimal(limit)
        components = list(self.structure.components.order_by('order'))
        config = SimpleNamespace(monthly_ctc=Decimal(monthly_salary), annual_ctc=Decimal(monthly_salary) * 12)
        return _compute_employee_payslip(
            config, components, None, self.statutory, [], self.structure,
            total_working_days=26, cycle_month=4, proration_factor=proration_factor,
        )

    def test_with_the_limit_off_every_deduction_follows_its_own_rules(self):
        result = self._payslip('15000')
        for field in STATUTORY_FIELDS:
            self.assertGreater(result[field], 0, field)

    def test_a_salary_at_the_limit_has_no_statutory_deductions_at_all(self):
        result = self._payslip('15000', limit='15000')
        for field in STATUTORY_FIELDS:
            self.assertEqual(result[field], 0, field)
        self.assertEqual(result['pf_wage_base'], 0)
        self.assertEqual(result['net_pay'], result['gross_earnings'] - result['income_tax'])

    def test_a_salary_above_the_limit_pays_its_deductions(self):
        result = self._payslip('15001', limit='15000')
        self.assertEqual(result['pf_employee'], Decimal('1800.00'))   # 12% of the 15,000 PF ceiling
        self.assertEqual(result['pt_deduction'], Decimal('200'))
        self.assertGreater(result['esi_employee'], 0)   # ESI follows its own switch: off it in the state config to stop it

    def test_the_limit_uses_the_full_month_salary_not_a_part_month(self):
        # 30,000 a month, joined mid-cycle: half a month paid (15,000) but the salary is above the limit.
        result = self._payslip('30000', limit='15000', proration_factor=Decimal('0.5'))
        self.assertEqual(result['gross_earnings'], Decimal('15000.0'))
        self.assertGreater(result['pf_employee'], 0)
        self.assertGreater(result['pt_deduction'], 0)


class DeductionFreeLimitApiTests(TestCase):
    def setUp(self):
        role = make_role('statutory_editor', permission_codenames=['payroll.view', 'payroll.edit'])
        self.admin = make_user('statutory-editor@test.com', role=role)
        self.client = APIClient()
        self.client.force_authenticate(user=self.admin)
        self.config = StatutoryConfig.objects.create(state=State.objects.create(name='ApiLimitState', code='AL'))

    def _put(self, payload):
        return self.client.put(f'/api/payroll/statutory/{self.config.pk}/', payload, format='json')

    def test_the_limit_is_off_by_default(self):
        self.assertEqual(self.config.deduction_free_gross_limit, 0)
        self.assertFalse(self.config.is_deduction_free(Decimal('1000')))

    def test_the_limit_is_saved_and_the_change_is_audited(self):
        resp = self._put({'deduction_free_gross_limit': '15000'})
        self.assertEqual(resp.status_code, 200, resp.data)
        self.config.refresh_from_db()
        self.assertEqual(self.config.deduction_free_gross_limit, Decimal('15000'))
        entry = AuditLog.objects.get(action='statutory_config_updated', object_id=str(self.config.pk))
        self.assertEqual(entry.changes['changes']['deduction_free_gross_limit']['after'], '15000.00')

    def test_saving_without_a_change_writes_no_audit_entry(self):
        self._put({'deduction_free_gross_limit': '0'})
        self.assertFalse(AuditLog.objects.filter(action='statutory_config_updated').exists())

    def test_a_negative_limit_is_refused(self):
        self.assertEqual(self._put({'deduction_free_gross_limit': '-1'}).status_code, 400)
