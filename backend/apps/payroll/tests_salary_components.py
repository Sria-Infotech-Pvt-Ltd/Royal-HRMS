"""
Employee-wise salary components (Assign CTC) and how payroll uses them.

Figures are worked out by hand in each test so a change in payroll results
is caught, not just "it runs".
"""
from __future__ import annotations

import datetime
import io
from decimal import Decimal

from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.branch.models import Branch, City, State
from apps.payroll.models import (
    BranchPayrollConfig, EmployeePayslip, EmployeeSalaryComponent, EmployeeSalaryConfig, PayrollCycle,
    SalaryComponent, SalaryStructure, StatutoryConfig,
)
from apps.payroll.services_salary_components import ComponentSpec, calculate, parse_components, role_for_name
from apps.payroll.views.cycles import PRORATION_LABEL, PayrollAlreadyProcessing, process_payroll_cycle
from config.test_runner import TEST_COMPANY_CODE

D = Decimal
PCT_CTC, PCT_BASIC, FIXED = (SalaryComponent.CALC_PCT_CTC, SalaryComponent.CALC_PCT_BASIC, SalaryComponent.CALC_FIXED)
EARN, ALLOW, DED = SalaryComponent.TYPE_EARNING, SalaryComponent.TYPE_ALLOWANCE, SalaryComponent.TYPE_DEDUCTION


def _login(client, email):
    resp = client.post(reverse('login'), {'company_code': TEST_COMPANY_CODE, 'email': email,
                                          'password': 'TestPass123!'}, format='json')
    assert resp.status_code == 200, resp.data


def _spec(name, calc, value, role='other', ctype=EARN, order=0, enabled=True):
    return ComponentSpec(name=name, component_type=ctype, calculation_type=calc, role=role,
                         value=D(str(value)), order=order, is_enabled=enabled)


def _row(name, calc, value, role='other', ctype=EARN, order=0, **extra):
    return {'name': name, 'component_type': ctype, 'calculation_type': calc, 'role': role,
            'value': str(value), 'order': order, **extra}


class SalaryFixtureMixin:
    """Branch with PF / ESI / PT / LWF configured, a default structure, HR and two employees."""

    def make_fixtures(self):
        cache.clear()
        self.state = State.objects.create(name='SalCompState', code='SC1')
        city = City.objects.create(name='SalCompCity', state=self.state)
        self.branch = Branch.objects.create(branch_code='SCBR', branch_name='SalCompBranch',
                                            status=Branch.STATUS_ACTIVE, state=self.state, city=city)
        StatutoryConfig.objects.create(
            state=self.state, pt_applicable=True,
            pt_slabs=[{'min': 0, 'max': 15000, 'amount': 0}, {'min': 15001, 'max': None, 'amount': 200}],
            esi_applicable=True, lwf_applicable=True, lwf_employee_amount=D('10'), lwf_employer_amount=D('20'),
            lwf_frequency=StatutoryConfig.LWF_MONTHLY,
        )
        self.branch_config = BranchPayrollConfig.objects.create(branch=self.branch)   # PF 12% / 12%, ceiling 15000
        self.standard = SalaryStructure.objects.create(name='Standard', is_default=True)
        self.basic = SalaryComponent.objects.create(structure=self.standard, name='Basic', component_type=EARN,
                                                    calculation_type=PCT_CTC, value=D('40'), role='basic', order=1)
        SalaryComponent.objects.create(structure=self.standard, name='HRA', component_type=ALLOW,
                                       calculation_type=PCT_BASIC, value=D('50'), role='hra', order=2)
        SalaryComponent.objects.create(structure=self.standard, name='Special Allowance', component_type=ALLOW,
                                       calculation_type=FIXED, value=D('5000'), role='special_allowance', order=3)
        hr_role = make_role('salcomp_hr', permission_codenames=[
            'payroll.view', 'payroll.edit', 'payroll.create', 'settings.edit'])
        self.hr = make_user('salcomp.hr@test.com', role=hr_role, employee_id='SCHR', full_name='Sal HR',
                            branch=self.branch.branch_name)
        emp_role = make_role('salcomp_emp')
        self.emp_a = make_user('salcomp.a@test.com', role=emp_role, employee_id='SCA', full_name='Emp A',
                               branch=self.branch.branch_name)
        self.emp_b = make_user('salcomp.b@test.com', role=emp_role, employee_id='SCB', full_name='Emp B',
                               branch=self.branch.branch_name)
        self.api = APIClient()
        _login(self.api, self.hr.email)

    def assign(self, employee, ctc='600000', effective='2026-01-01', **extra):
        body = {'employee': str(employee.pk), 'annual_ctc': ctc, 'effective_from': effective, **extra}
        return self.api.post(reverse('employee-salary-list'), body, format='json')

    def cycle(self, month, status=PayrollCycle.STATUS_ATTENDANCE_APPROVED):
        start = datetime.date(2026, month, 1)
        end = (datetime.date(2026, month + 1, 1) - datetime.timedelta(days=1)) if month < 12 else datetime.date(2026, 12, 31)
        return PayrollCycle.objects.create(cycle_start=start, cycle_end=end, pay_date=end, created_by=self.hr,
                                           status=status)

    def payslip(self, cycle, employee):
        return EmployeePayslip.objects.get(cycle=cycle, employee=employee)


# ─── Pure calculation ────────────────────────────────────────────────────────

class CalculationTests(TestCase):
    def test_percent_of_ctc_percent_of_basic_and_fixed(self):
        b = calculate([_spec('Basic', PCT_CTC, 40, 'basic', order=1), _spec('HRA', PCT_BASIC, 50, 'hra', order=2),
                       _spec('Special Allowance', FIXED, 5000, 'special_allowance', order=3)], D('50000'))
        self.assertEqual((b.basic, b.hra, b.special_allowance, b.gross), (D('20000'), D('10000'), D('5000'), D('35000')))

    def test_percent_of_basic_works_whatever_the_order(self):
        # Before: a % of Basic component listed above Basic was calculated as 0.
        b = calculate([_spec('HRA', PCT_BASIC, 50, 'hra', order=1), _spec('LTA', PCT_BASIC, 10, order=2),
                       _spec('Basic', PCT_CTC, 40, 'basic', order=9)], D('50000'))
        self.assertEqual((b.basic, b.hra, b.other_earnings['LTA']), (D('20000'), D('10000'), D('2000')))

    def test_basic_found_by_role_not_name(self):
        # Before: a component named "Basic Pay" was not Basic, so Basic (and PF on Basic) was 0.
        b = calculate([_spec('Basic Pay', PCT_CTC, 40, 'basic')], D('50000'))
        self.assertEqual((b.basic, b.other_earnings), (D('20000'), {}))

    def test_deductions_are_not_added_to_gross(self):
        # Before: a deduction-type component was added to gross like an earning.
        b = calculate([_spec('Basic', PCT_CTC, 40, 'basic'), _spec('Canteen', FIXED, 500, ctype=DED)], D('50000'))
        self.assertEqual((b.gross, b.other_deductions, b.other_earnings), (D('20000'), {'Canteen': D('500')}, {}))

    def test_disabled_components_count_as_zero(self):
        b = calculate([_spec('Basic', PCT_CTC, 40, 'basic'), _spec('Bonus', FIXED, 900, enabled=False)], D('50000'))
        self.assertEqual(b.gross, D('20000'))

    def test_role_for_name_matches_the_old_exact_name_rule(self):
        self.assertEqual([role_for_name(n) for n in ('Basic', 'BASIC', 'hra', 'Special Allowance', 'Basic Pay', 'HRA ')],
                         ['basic', 'basic', 'hra', 'special_allowance', 'other', 'other'])

    def test_validation(self):
        cases = [
            ([_row('Basic', PCT_CTC, 40, 'basic'), _row('basic', FIXED, 1)], 'appears more than once'),
            ([_row('Basic', PCT_BASIC, 40, 'basic')], 'Basic cannot be a percentage of Basic'),
            ([_row('HRA', PCT_BASIC, 40, 'hra')], 'no enabled Basic component'),
            ([_row('Basic', PCT_CTC, 40, 'basic'), _row('Basic 2', PCT_CTC, 10, 'basic')], 'Only one enabled component can be Basic'),
            ([_row('Basic', PCT_CTC, -1, 'basic')], 'cannot be negative'),
            ([_row('Basic', PCT_CTC, 140, 'basic')], '% of CTC cannot exceed 100'),
            ([_row('Basic', 'formula', 40, 'basic')], 'unsupported calculation method'),
            ([_row('Basic', PCT_CTC, 'abc', 'basic')], 'value must be a number'),
            ([_row('Canteen', FIXED, 500, ctype=DED)], 'at least one enabled earning'),
            ([_row('Basic', PCT_CTC, 40, 'basic', ctype=DED)], 'not a deduction'),
        ]
        for rows, expected in cases:
            _specs, errors = parse_components(rows)
            self.assertTrue(any(expected in e for e in errors), (expected, errors))
        _specs, errors = parse_components([_row('Basic', PCT_CTC, 40, 'basic'), _row('HRA', PCT_BASIC, 50, 'hra')])
        self.assertEqual(errors, [])


# ─── Assign CTC API + payroll ────────────────────────────────────────────────

class EmployeeWiseComponentTests(SalaryFixtureMixin, TestCase):
    def setUp(self):
        self.make_fixtures()

    def _custom_b(self, effective='2026-01-01', ctc='600000'):
        return self.assign(self.emp_b, ctc=ctc, effective=effective, components=[
            _row('HRA', PCT_BASIC, 40, 'hra', order=1),                 # listed before Basic on purpose
            _row('Basic', PCT_CTC, 30, 'basic', order=2, source_component=str(self.basic.pk)),
            _row('Conveyance', FIXED, 1600, order=3),
            _row('Canteen', FIXED, 500, ctype=DED, order=4),
        ])

    def test_same_structure_different_components_per_employee(self):
        self.assertEqual(self.assign(self.emp_a).status_code, 201)     # no components → copy of the template
        resp = self._custom_b()
        self.assertEqual(resp.status_code, 201, resp.data)
        self.assertEqual(len(resp.data['data']['components']), 4)
        cfg_a = EmployeeSalaryConfig.objects.get(employee=self.emp_a)
        self.assertEqual(cfg_a.template_structure, self.standard)
        self.assertEqual({c.name: c.monthly_amount for c in cfg_a.components.all()},
                         {'Basic': D('20000.00'), 'HRA': D('10000.00'), 'Special Allowance': D('5000.00')})

        cycle = self.cycle(1)
        process_payroll_cycle(cycle)
        a, b = self.payslip(cycle, self.emp_a), self.payslip(cycle, self.emp_b)
        # A: 20000 + 10000 + 5000 = 35000; PF 12% of min(20000, 15000) = 1800; PT 200; LWF 10; ESI 0 (above 21000)
        self.assertEqual((a.basic, a.hra, a.special_allowance, a.gross_earnings),
                         (D('20000.00'), D('10000.00'), D('5000.00'), D('35000.00')))
        self.assertEqual((a.pf_employee, a.pf_employer, a.esi_employee, a.pt_deduction, a.lwf_employee, a.lwf_employer),
                         (D('1800.00'), D('1800.00'), D('0.00'), D('200.00'), D('10.00'), D('20.00')))
        self.assertEqual((a.total_deductions, a.net_pay), (D('2010.00'), D('32990.00')))
        # B: Basic 15000, HRA 6000, Conveyance 1600 = 22600; Canteen 500 deducted, not earned
        self.assertEqual((b.basic, b.hra, b.special_allowance, b.other_earnings, b.other_deductions, b.gross_earnings),
                         (D('15000.00'), D('6000.00'), D('0.00'), {'Conveyance': 1600.0}, {'Canteen': 500.0},
                          D('22600.00')))
        self.assertEqual((b.total_deductions, b.net_pay), (D('2510.00'), D('20090.00')))   # 1800 + 200 + 10 + 500
        self.assertEqual(b.salary_structure, self.standard)

    def test_esi_covered_employee(self):
        self.assign(self.emp_a, ctc='240000')       # monthly 20000: 8000 + 4000 + 5000 = 17000 ≤ 21000
        cycle = self.cycle(1)
        process_payroll_cycle(cycle)
        a = self.payslip(cycle, self.emp_a)
        self.assertEqual((a.gross_earnings, a.pf_employee, a.esi_employee, a.esi_employer, a.pt_deduction),
                         (D('17000.00'), D('960.00'), D('127.50'), D('552.50'), D('200.00')))

    def test_changing_one_employee_leaves_the_other_alone(self):
        self.assign(self.emp_a)
        self._custom_b()
        before = list(EmployeeSalaryComponent.objects.filter(salary_config__employee=self.emp_a)
                      .values_list('name', 'value', 'monthly_amount'))
        self.assertEqual(self._custom_b(effective='2026-02-01', ctc='720000').status_code, 201)
        after = list(EmployeeSalaryComponent.objects.filter(salary_config__employee=self.emp_a)
                     .values_list('name', 'value', 'monthly_amount'))
        self.assertEqual(before, after)
        self.assertEqual(list(self.standard.components.order_by('order').values_list('value', flat=True)),
                         [D('40.0000'), D('50.0000'), D('5000.0000')])      # template untouched

    def test_structure_edit_does_not_change_saved_revision(self):
        self.assign(self.emp_a)                                         # snapshot
        EmployeeSalaryConfig.objects.create(employee=self.emp_b, annual_ctc=D('600000'),
                                            effective_from=datetime.date(2026, 1, 1))   # older-style, no snapshot
        self.basic.value = D('50')
        self.basic.save()
        cycle = self.cycle(1)
        process_payroll_cycle(cycle)
        self.assertEqual(self.payslip(cycle, self.emp_a).basic, D('20000.00'))   # kept 40%
        self.assertEqual(self.payslip(cycle, self.emp_b).basic, D('25000.00'))   # live structure, as before

    def test_structure_selection_order(self):
        special = SalaryStructure.objects.create(name='Branch Plan')
        SalaryComponent.objects.create(structure=special, name='Basic', component_type=EARN,
                                       calculation_type=PCT_CTC, value=D('60'), role='basic')
        personal = SalaryStructure.objects.create(name='Personal Plan')
        SalaryComponent.objects.create(structure=personal, name='Basic', component_type=EARN,
                                       calculation_type=PCT_CTC, value=D('70'), role='basic')
        # company default (no branch structure yet)
        self.assign(self.emp_a)
        self.assertEqual(EmployeeSalaryConfig.objects.get(employee=self.emp_a, is_active=True).template_structure,
                         self.standard)
        # branch structure
        self.branch_config.salary_structure = special
        self.branch_config.save()
        self.assign(self.emp_a, effective='2026-02-01')
        self.assertEqual(EmployeeSalaryConfig.objects.get(employee=self.emp_a, is_active=True).template_structure, special)
        # employee's own pick wins
        self.assign(self.emp_a, effective='2026-03-01', salary_structure=str(personal.pk))
        cfg = EmployeeSalaryConfig.objects.get(employee=self.emp_a, is_active=True)
        self.assertEqual((cfg.salary_structure, cfg.template_structure), (personal, personal))
        self.assertEqual(cfg.components.get().monthly_amount, D('35000.00'))

    def test_legacy_revision_without_snapshot_uses_branch_then_default(self):
        special = SalaryStructure.objects.create(name='Branch Plan')
        SalaryComponent.objects.create(structure=special, name='Basic', component_type=EARN,
                                       calculation_type=PCT_CTC, value=D('60'), role='basic')
        EmployeeSalaryConfig.objects.create(employee=self.emp_a, annual_ctc=D('600000'),
                                            effective_from=datetime.date(2026, 1, 1))
        jan = self.cycle(1)
        process_payroll_cycle(jan)
        self.assertEqual(self.payslip(jan, self.emp_a).basic, D('20000.00'))       # company default 40%
        self.branch_config.salary_structure = special
        self.branch_config.save()
        feb = self.cycle(2)
        process_payroll_cycle(feb)
        self.assertEqual(self.payslip(feb, self.emp_a).basic, D('30000.00'))       # branch structure 60%

    def test_future_dated_revision_keeps_current_salary_until_it_starts(self):
        self.assign(self.emp_a, ctc='600000', effective='2026-01-01')
        self.assign(self.emp_a, ctc='720000', effective='2026-03-01')    # entered in advance
        feb, mar = self.cycle(2), self.cycle(3)
        process_payroll_cycle(feb)
        process_payroll_cycle(mar)
        # Before: February skipped the employee (the January revision had been switched off).
        self.assertEqual(self.payslip(feb, self.emp_a).annual_ctc, D('600000.00'))
        self.assertEqual(self.payslip(mar, self.emp_a).annual_ctc, D('720000.00'))
        self.assertEqual(EmployeeSalaryConfig.objects.filter(employee=self.emp_a).count(), 2)    # history kept

    def test_assign_ctc_lower_than_earnings_is_refused_higher_is_kept(self):
        rows = [_row('Basic', FIXED, 20000, 'basic', order=1, source_component=str(self.basic.pk)),
                _row('HRA', FIXED, 8000, 'hra', order=2)]                # 28,000 a month = 336,000 a year
        low = self.assign(self.emp_a, ctc='300000', components=rows)
        self.assertEqual(low.status_code, 400)
        self.assertIn('lower than the annual earnings', low.data['message'])
        preview = self.assign(self.emp_a, ctc='300000', components=rows, dry_run=True).data['data']
        self.assertTrue(any("can't be saved" in w for w in preview['warnings']))
        self.assertFalse(EmployeeSalaryConfig.objects.filter(employee=self.emp_a).exists())
        self.assertEqual(self.assign(self.emp_a, ctc='360000', components=rows).status_code, 201)
        cfg = EmployeeSalaryConfig.objects.get(employee=self.emp_a)
        self.assertEqual((cfg.annual_ctc, cfg.monthly_ctc), (D('360000.00'), D('30000.00')))
        # % of CTC components still follow the CTC, as before.
        pct = self.assign(self.emp_b, ctc='600000')                              # default structure: Basic 40% of CTC
        self.assertEqual(pct.status_code, 201)
        self.assertEqual(EmployeeSalaryConfig.objects.get(employee=self.emp_b).components.get(name='Basic').monthly_amount,
                         D('20000.00'))

    def test_back_dated_revision_is_rejected(self):
        self.assign(self.emp_a, ctc='600000', effective='2026-02-01')
        for dry_run in (True, False):
            resp = self.assign(self.emp_a, ctc='540000', effective='2026-01-01', dry_run=dry_run)
            self.assertEqual(resp.status_code, 400)
            self.assertIn("can't be before the current revision", resp.data['message'])
        self.assertEqual(EmployeeSalaryConfig.objects.filter(employee=self.emp_a).count(), 1)

    def test_legacy_correction_rows_still_resolve_as_before(self):
        # Data saved before this change may contain a later-saved, earlier-dated
        # correction; payroll keeps using the correction, as it did then.
        from django.utils import timezone
        first = EmployeeSalaryConfig.objects.create(employee=self.emp_a, annual_ctc=D('600000'),
                                                    effective_from=datetime.date(2026, 2, 1), is_active=False)
        second = EmployeeSalaryConfig.objects.create(employee=self.emp_a, annual_ctc=D('540000'),
                                                     effective_from=datetime.date(2026, 1, 1))
        # Saved one after the other (explicit times: the clock can tie within one test).
        now = timezone.now()
        EmployeeSalaryConfig.objects.filter(pk=first.pk).update(created_at=now - datetime.timedelta(minutes=5))
        EmployeeSalaryConfig.objects.filter(pk=second.pk).update(created_at=now)
        mar = self.cycle(3)
        process_payroll_cycle(mar)
        self.assertEqual(self.payslip(mar, self.emp_a).annual_ctc, D('540000.00'))

    def test_same_effective_date_latest_saved_wins(self):
        self.assign(self.emp_a, ctc='600000', effective='2026-01-01')
        self.assign(self.emp_a, ctc='660000', effective='2026-01-01')
        jan = self.cycle(1)
        process_payroll_cycle(jan)
        self.assertEqual(self.payslip(jan, self.emp_a).annual_ctc, D('660000.00'))

    def test_switched_off_salary_is_still_skipped(self):
        self.assign(self.emp_a)
        EmployeeSalaryConfig.objects.filter(employee=self.emp_a).update(is_active=False)
        result = process_payroll_cycle(self.cycle(1))
        self.assertIn('Emp A', result['skipped'])

    def test_paid_payslips_are_preserved_and_unpaid_cycles_reprocess(self):
        self.assign(self.emp_a, ctc='600000', effective='2026-01-01')
        jan, feb = self.cycle(1), self.cycle(2)
        process_payroll_cycle(jan)
        process_payroll_cycle(feb)
        PayrollCycle.objects.filter(pk=jan.pk).update(status=PayrollCycle.STATUS_PAID)
        jan.refresh_from_db()
        feb.refresh_from_db()
        # A revision reaching into the paid month is refused (no arrears yet)...
        resp = self.assign(self.emp_a, ctc='720000', effective='2026-01-15')
        self.assertEqual(resp.status_code, 400)
        self.assertIn('already finalised', resp.data['message'])
        # ...one starting after it is fine, and the unpaid February cycle picks it up when re-processed.
        self.assertEqual(self.assign(self.emp_a, ctc='720000', effective='2026-02-01').status_code, 201)
        with self.assertRaises(PayrollAlreadyProcessing):
            process_payroll_cycle(jan)
        process_payroll_cycle(feb)
        self.assertEqual(self.payslip(jan, self.emp_a).annual_ctc, D('600000.00'))
        self.assertEqual(self.payslip(feb, self.emp_a).annual_ctc, D('720000.00'))

    def test_revision_audit_records_who_and_component_changes(self):
        from apps.accounts.models import AuditLog
        self.assign(self.emp_a)
        resp = self.assign(self.emp_a, effective='2026-02-01', components=[
            _row('Basic', PCT_CTC, 45, 'basic', order=1), _row('HRA', PCT_BASIC, 50, 'hra', ctype=ALLOW, order=2),
            _row('Conveyance', FIXED, 1600, order=3),
        ])
        self.assertEqual(resp.status_code, 201, resp.data)
        logs = AuditLog.objects.filter(action='salary_revision_created').order_by('created_at')
        self.assertEqual(logs.count(), 2)
        first, second = logs
        self.assertEqual((first.user, first.changes['source'], first.changes['employee_code']), (self.hr, 'assign_ctc', 'SCA'))
        c = second.changes
        self.assertEqual((c['previous_annual_ctc'], c['components_added'], c['components_removed']),
                         ('600000.00', ['Conveyance'], ['Special Allowance']))
        self.assertEqual(c['components_changed'], {'Basic': ['percentage_of_ctc:40:earning:basic',
                                                             'percentage_of_ctc:45:earning:basic']})
        history = self.api.get(reverse('employee-salary-history', kwargs={'employee_pk': str(self.emp_a.pk)})).data['data']
        self.assertEqual(history[0]['created_by_name'], 'Sal HR')

    def test_preview_saves_no_audit(self):
        from apps.accounts.models import AuditLog
        self.assign(self.emp_a, dry_run=True)
        self.assertFalse(AuditLog.objects.filter(action='salary_revision_created').exists())

    def test_deduction_component_in_older_structure_is_now_subtracted(self):
        SalaryComponent.objects.create(structure=self.standard, name='Canteen', component_type=DED,
                                       calculation_type=FIXED, value=D('500'), order=4)
        EmployeeSalaryConfig.objects.create(employee=self.emp_a, annual_ctc=D('600000'),
                                            effective_from=datetime.date(2026, 1, 1))
        jan = self.cycle(1)
        process_payroll_cycle(jan)
        a = self.payslip(jan, self.emp_a)
        self.assertEqual((a.gross_earnings, a.other_deductions, a.total_deductions, a.net_pay),
                         (D('35000.00'), {'Canteen': 500.0}, D('2510.00'), D('32490.00')))

    # ── API: preview, validation, history, permissions ──────────────────────
    def test_preview_shows_template_totals_previous_and_saves_nothing(self):
        self.assign(self.emp_a, ctc='600000')
        resp = self.assign(self.emp_a, ctc='720000', effective='2026-04-01', dry_run=True)
        self.assertEqual(resp.status_code, 200, resp.data)
        data = resp.data['data']
        self.assertEqual(data['template_structure']['name'], 'Standard')
        self.assertEqual([(c['name'], c['monthly_amount']) for c in data['components']],
                         [('Basic', '24000.00'), ('HRA', '12000.00'), ('Special Allowance', '5000.00')])
        # 41000 × 12 = 492000 earnings vs 720000 CTC → reported, not balanced
        self.assertEqual(data['totals']['annual_earnings'], '492000.00')
        self.assertEqual(data['totals']['annual_difference'], '228000.00')
        self.assertTrue(any('Nothing is balanced automatically' in w for w in data['warnings']))
        self.assertEqual((data['previous']['annual_ctc'], data['previous']['totals']['monthly_earnings']),
                         ('600000.00', '35000.00'))
        self.assertEqual(EmployeeSalaryConfig.objects.filter(employee=self.emp_a).count(), 1)

    def test_validation_errors_are_returned(self):
        resp = self.assign(self.emp_a, components=[_row('HRA', PCT_BASIC, 50, 'hra'), _row('hra', FIXED, 1)])
        self.assertEqual(resp.status_code, 400)
        self.assertTrue(resp.data['data']['errors'])
        self.assertEqual(self.assign(self.emp_a, ctc='0').status_code, 400)
        self.assertFalse(EmployeeSalaryConfig.objects.filter(employee=self.emp_a).exists())

    def test_history_returns_each_revision_breakdown(self):
        self.assign(self.emp_a, ctc='600000')
        self._custom_b()
        self.assign(self.emp_a, ctc='720000', effective='2026-02-01')
        resp = self.api.get(reverse('employee-salary-history', kwargs={'employee_pk': str(self.emp_a.pk)}))
        rows = resp.data['data']
        self.assertEqual([r['annual_ctc'] for r in rows], ['720000.00', '600000.00'])
        self.assertEqual([c['monthly_amount'] for c in rows[1]['components']], ['20000.00', '10000.00', '5000.00'])
        listing = self.api.get(reverse('employee-salary-list')).data['data']
        self.assertTrue(all('components' in r and 'template_structure_name' in r for r in listing['results']))

    def test_saved_revision_terms_cannot_be_edited_in_place(self):
        cfg_id = self.assign(self.emp_a).data['data']['id']
        url = reverse('employee-salary-detail', kwargs={'pk': cfg_id})
        self.assertEqual(self.api.put(url, {'annual_ctc': '1'}, format='json').status_code, 400)
        self.assertEqual(self.api.put(url, {'components': []}, format='json').status_code, 400)
        legacy = EmployeeSalaryConfig.objects.create(employee=self.emp_b, annual_ctc=D('1'),
                                                     effective_from=datetime.date(2026, 1, 1))
        resp = self.api.put(reverse('employee-salary-detail', kwargs={'pk': legacy.pk}), {'annual_ctc': '2'}, format='json')
        self.assertEqual(resp.status_code, 200)                         # older revisions behave as before

    def test_permissions(self):
        viewer = make_user('salcomp.viewer@test.com', role=make_role('salcomp_view', permission_codenames=['payroll.view']),
                           employee_id='SCV', branch=self.branch.branch_name)
        api = APIClient()
        _login(api, viewer.email)
        resp = api.post(reverse('employee-salary-list'), {'employee': str(self.emp_a.pk), 'annual_ctc': '600000',
                                                          'effective_from': '2026-01-01', 'dry_run': True}, format='json')
        self.assertEqual(resp.status_code, 403)
        self.assertFalse(EmployeeSalaryConfig.objects.exists())

    def test_structure_component_role_defaults_from_name(self):
        other = SalaryStructure.objects.create(name='Other')
        url = reverse('salary-component-list', kwargs={'structure_pk': other.pk})
        resp = self.api.post(url, {'name': 'Basic', 'component_type': EARN, 'calculation_type': FIXED, 'value': '1'},
                             format='json')
        self.assertEqual(resp.data['data']['role'], 'basic')
        resp = self.api.post(url, {'name': 'Base Pay', 'component_type': EARN, 'calculation_type': FIXED,
                                   'value': '1', 'role': 'other'}, format='json')
        self.assertEqual(resp.data['data']['role'], 'other')


class SalaryIssuesInPayrollRunTests(SalaryFixtureMixin, TestCase):
    """A salary assigned while a payroll run is open: warnings persist until a
    Recompute actually includes the employee (eligible-employees API)."""

    def setUp(self):
        self.make_fixtures()
        self.assign(self.emp_a, ctc='600000', effective='2026-01-01')

    def issues(self, cycle):
        d = self.api.get(reverse('payroll-cycle-eligible-employees', args=[cycle.pk])).data['data']
        return {i['employee_id']: (i['reason'], i['effective_from']) for i in d['salary_issues']}, d

    def compute(self, cycle):
        # These runs have no attendance at all; the attendance gate (tested in
        # AttendanceGateTests) needs an HR override before processing.
        self.api.post(reverse('payroll-attendance-override', args=[cycle.pk]),
                      {'reason': 'No attendance in salary-issue tests'}, format='json')
        resp = self.api.post(reverse('payroll-process', args=[cycle.pk]), {}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        return resp

    def test_warning_persists_until_recompute_includes_the_employee(self):
        jan = self.cycle(1)
        issues, d = self.issues(jan)
        self.assertTrue(d['recompute_allowed'])
        self.assertEqual(issues['SCB'], ('not_assigned', None))              # before the first compute
        self.assertNotIn('SCA', issues)
        self.compute(jan)
        self.assertEqual(self.issues(jan)[0]['SCB'], ('not_assigned', None))
        a_before = self.payslip(jan, self.emp_a)
        EmployeePayslip.objects.filter(pk=a_before.pk).update(bonus=D('1000'))  # entered by HR in the wizard

        self.assertEqual(self.assign(self.emp_b, ctc='480000', effective='2026-01-01').status_code, 201)
        # Assigned, but not in the results yet: still reported (on every visit) until Recompute.
        for _ in range(2):
            self.assertEqual(self.issues(jan)[0]['SCB'], ('recompute_needed', '2026-01-01'))
        self.assertFalse(EmployeePayslip.objects.filter(cycle=jan, employee=self.emp_b).exists())

        self.compute(jan)                                                       # Recompute
        self.assertNotIn('SCB', self.issues(jan)[0])
        self.assertEqual(self.payslip(jan, self.emp_b).annual_ctc, D('480000.00'))
        a_after = self.payslip(jan, self.emp_a)
        self.assertEqual((a_after.annual_ctc, a_after.basic, a_after.hra, a_after.pf_employee),
                         (a_before.annual_ctc, a_before.basic, a_before.hra, a_before.pf_employee))
        self.assertEqual(a_after.bonus, D('1000.00'))                         # HR entries kept
        self.compute(jan)                                                       # again: still one payslip each
        self.assertEqual(EmployeePayslip.objects.filter(cycle=jan, employee=self.emp_b).count(), 1)
        self.assertEqual(EmployeePayslip.objects.filter(cycle=jan, employee=self.emp_a).count(), 1)

    def test_salary_starting_after_the_cycle_end_is_reported_not_used(self):
        self.assertEqual(self.assign(self.emp_b, ctc='480000', effective='2026-02-01').status_code, 201)
        jan, feb = self.cycle(1), self.cycle(2)
        self.compute(jan)
        self.assertEqual(self.issues(jan)[0]['SCB'], ('effective_after_cycle', '2026-02-01'))
        self.assertFalse(EmployeePayslip.objects.filter(cycle=jan, employee=self.emp_b).exists())
        # Nothing is back-dated automatically, and the existing rule still refuses an earlier revision,
        # so the February revision is left intact.
        self.assertEqual(self.assign(self.emp_b, ctc='480000', effective='2026-01-01').status_code, 400)
        self.assertEqual(EmployeeSalaryConfig.objects.filter(employee=self.emp_b).count(), 1)
        self.compute(feb)
        self.assertNotIn('SCB', self.issues(feb)[0])
        self.assertEqual(self.payslip(feb, self.emp_b).annual_ctc, D('480000.00'))

    def test_published_cycle_is_not_reported_or_recomputed(self):
        jan = self.cycle(1)
        self.compute(jan)
        before = self.payslip(jan, self.emp_a).net_pay
        PayrollCycle.objects.filter(pk=jan.pk).update(status=PayrollCycle.STATUS_QUERY_WINDOW_OPEN)
        self.assign(self.emp_b, ctc='480000', effective='2026-01-01')
        issues, d = self.issues(jan)
        self.assertEqual((d['recompute_allowed'], issues), (False, {}))
        self.assertEqual(self.api.post(reverse('payroll-process', args=[jan.pk]), {}, format='json').status_code, 400)
        self.assertEqual(self.payslip(jan, self.emp_a).net_pay, before)
        self.assertFalse(EmployeePayslip.objects.filter(cycle=jan, employee=self.emp_b).exists())

    def test_salary_change_after_computation_is_flagged_until_recompute(self):
        jan = self.cycle(1)
        self.compute(jan)
        self.assertNotIn('SCA', self.issues(jan)[0])
        current = EmployeeSalaryConfig.objects.get(employee=self.emp_a, is_active=True)
        # Statutory eligibility edited on the revision in force.
        self.assertEqual(self.api.put(reverse('employee-salary-detail', args=[current.pk]), {'pf_eligible': False},
                                      format='json').status_code, 200)
        for _ in range(2):                                                     # persists across visits
            self.assertEqual(self.issues(jan)[0]['SCA'][0], 'salary_changed')
        self.compute(jan)
        self.assertNotIn('SCA', self.issues(jan)[0])
        self.assertEqual(self.payslip(jan, self.emp_a).pf_employee, D('0'))
        # A new revision for the same period (same date replaces it): flagged, then cleared.
        self.assertEqual(self.assign(self.emp_a, ctc='660000', effective='2026-01-01').status_code, 201)
        self.assertEqual(self.issues(jan)[0]['SCA'], ('salary_changed', '2026-01-01'))
        self.compute(jan)
        self.assertNotIn('SCA', self.issues(jan)[0])
        self.assertEqual(self.payslip(jan, self.emp_a).annual_ctc, D('660000.00'))
        # A revision starting after the cycle doesn't affect it: not flagged.
        self.assertEqual(self.assign(self.emp_a, ctc='720000', effective='2026-02-01').status_code, 201)
        self.assertNotIn('SCA', self.issues(jan)[0])

    def test_shared_structure_change_flags_older_revisions_without_components(self):
        EmployeeSalaryConfig.objects.create(employee=self.emp_b, annual_ctc=D('480000'),
                                            effective_from=datetime.date(2026, 1, 1))     # no component copy
        jan = self.cycle(1)
        self.compute(jan)
        self.assertNotIn('SCB', self.issues(jan)[0])
        self.basic.value = D('45')                                             # shared structure edited
        self.basic.save()
        issues = self.issues(jan)[0]
        self.assertEqual(issues['SCB'][0], 'salary_changed')
        self.assertNotIn('SCA', issues)                                        # has its own components
        self.compute(jan)
        self.assertNotIn('SCB', self.issues(jan)[0])

    def correct(self, config, date, reason='Wrong date selected at assignment.', client=None):
        return (client or self.api).patch(reverse('employee-salary-detail', args=[config.pk]),
                                          {'effective_from': date, 'reason': reason}, format='json')

    def test_correcting_a_mistaken_date_lets_recompute_include_the_employee(self):
        from apps.accounts.models import AuditLog
        self.emp_b.date_of_joining = datetime.date(2026, 1, 5)
        self.emp_b.save(update_fields=['date_of_joining'])
        self.assertEqual(self.assign(self.emp_b, ctc='480000', effective='2026-02-01').status_code, 201)
        wrong = EmployeeSalaryConfig.objects.get(employee=self.emp_b)
        jan = self.cycle(1)
        self.compute(jan)
        self.assertEqual(self.issues(jan)[0]['SCB'], ('effective_after_cycle', '2026-02-01'))

        self.assertEqual(self.correct(wrong, '2026-01-05', reason='  ').status_code, 400)          # reason required
        resp = self.correct(wrong, '2026-01-01')                                                    # before joining
        self.assertEqual(resp.status_code, 400)
        self.assertIn('date of joining', resp.data['message'])
        resp = self.correct(wrong, '2026-01-05')
        self.assertEqual(resp.status_code, 200, resp.data)
        wrong.refresh_from_db()
        self.assertEqual(wrong.effective_from, datetime.date(2026, 1, 5))
        self.assertEqual((wrong.annual_ctc, wrong.components.count() > 0), (D('480000.00'), True))  # terms kept
        log = AuditLog.objects.get(action='salary_effective_date_corrected', object_id=str(wrong.pk))
        self.assertEqual((log.user, log.changes['previous_effective_from'], log.changes['corrected_effective_from'],
                          log.changes['reason']), (self.hr, '2026-02-01', '2026-01-05', 'Wrong date selected at assignment.'))
        self.assertIsNotNone(log.created_at)

        self.assertEqual(self.issues(jan)[0]['SCB'], ('recompute_needed', '2026-01-05'))
        self.compute(jan)
        self.assertNotIn('SCB', self.issues(jan)[0])
        self.assertEqual(EmployeePayslip.objects.filter(cycle=jan, employee=self.emp_b).count(), 1)
        # Used in a payslip now: its date can't be corrected any more.
        resp = self.correct(wrong, '2026-01-10')
        self.assertEqual(resp.status_code, 400)
        self.assertIn('already used in payroll', resp.data['message'])

    def test_correction_never_reorders_revisions_or_reaches_finalised_payroll(self):
        jan = self.cycle(1)
        self.compute(jan)
        jan_pay = self.payslip(jan, self.emp_a).net_pay
        PayrollCycle.objects.filter(pk=jan.pk).update(status=PayrollCycle.STATUS_PAID)
        self.assertEqual(self.assign(self.emp_a, ctc='720000', effective='2026-03-01').status_code, 201)
        current = EmployeeSalaryConfig.objects.get(employee=self.emp_a, is_active=True)
        first = EmployeeSalaryConfig.objects.get(employee=self.emp_a, is_active=False)
        resp = self.correct(current, '2026-01-01')                    # would pass the January revision
        self.assertEqual(resp.status_code, 400)
        self.assertIn('neighbouring revisions', resp.data['message'])
        resp = self.correct(current, '2026-01-20')                    # inside paid January
        self.assertEqual(resp.status_code, 400)
        self.assertIn('finalised', resp.data['message'])
        self.assertEqual(self.correct(first, '2026-01-02').status_code, 400)   # used in the paid payslip
        self.assertEqual(self.correct(current, '2026-02-15').status_code, 200)
        first.refresh_from_db()
        self.assertEqual((first.effective_from, first.annual_ctc), (datetime.date(2026, 1, 1), D('600000.00')))
        feb = self.cycle(2)
        self.compute(feb)
        self.assertEqual(self.payslip(feb, self.emp_a).annual_ctc, D('720000.00'))
        self.assertEqual(self.payslip(jan, self.emp_a).net_pay, jan_pay)       # paid payslip untouched

    def test_correction_needs_payroll_edit_and_the_employee_branch(self):
        self.assign(self.emp_b, ctc='480000', effective='2026-02-01')
        config = EmployeeSalaryConfig.objects.get(employee=self.emp_b)
        other_branch = make_user('salcomp.other@test.com', role=make_role('salcomp_branch_hr', permission_codenames=[
            'payroll.view', 'payroll.edit']), employee_id='SCO', full_name='Other HR', branch='Another Branch')
        viewer = make_user('salcomp.view@test.com', role=make_role('salcomp_viewer', permission_codenames=[
            'payroll.view']), employee_id='SCV', full_name='Viewer', branch=self.branch.branch_name)
        for user, status in ((other_branch, 403), (viewer, 403)):
            client = APIClient()
            _login(client, user.email)
            self.assertEqual(self.correct(config, '2026-01-01', client=client).status_code, status)
        config.refresh_from_db()
        self.assertEqual(config.effective_from, datetime.date(2026, 2, 1))


class PayrollRegisterExportTests(SalaryFixtureMixin, TestCase):
    """Payroll register (Excel): the saved payslips as they are, dynamic columns, totals."""

    def setUp(self):
        self.make_fixtures()
        self.assign(self.emp_a)
        self.assign(self.emp_b, components=[
            _row('Basic', PCT_CTC, 30, 'basic', order=1, source_component=str(self.basic.pk)),
            _row('HRA', PCT_BASIC, 40, 'hra', order=2),
            _row('Conveyance', FIXED, 1600, order=3),
            _row('Canteen', FIXED, 500, ctype=DED, order=4),
        ])
        self.jan = self.cycle(1)
        process_payroll_cycle(self.jan)
        from apps.payroll.views.cycles import recompute_payslip_totals
        a = self.payslip(self.jan, self.emp_a)
        a.bonus = D('1000')
        recompute_payslip_totals(a)
        a.save()

    def download(self, cycle, client=None):
        return (client or self.api).get(reverse('payroll-cycle-register', args=[cycle.pk]))

    def sheet(self, resp):
        import openpyxl
        ws = openpyxl.load_workbook(io.BytesIO(resp.content)).active
        rows = [list(r) for r in ws.iter_rows()]
        head = next(i for i, r in enumerate(rows) if r[0].value == 'S.No')
        headers = [c.value for c in rows[head]]
        body = [r for r in rows[head + 1:] if r[0].value != 'Grand Total']
        total = next(r for r in rows if r[0].value == 'Grand Total')
        info = {r[0].value: r[1].value for r in rows[:head] if r[0].value}
        return ws, headers, body, total, info

    def test_register_matches_saved_payslips_with_dynamic_columns_and_totals(self):
        from apps.accounts.models import AuditLog
        fields = ('gross_earnings', 'total_deductions', 'net_pay', 'bonus', 'pf_employee', 'pf_employer')
        before = {p.pk: [getattr(p, f) for f in fields] for p in EmployeePayslip.objects.filter(cycle=self.jan)}
        resp = self.download(self.jan)
        self.assertEqual(resp.status_code, 200)
        self.assertIn('Payroll_Register_All_Branches_01Jan2026_to_31Jan2026.xlsx', resp['Content-Disposition'])
        ws, headers, body, total, info = self.sheet(resp)
        for h in ('Employee ID', 'Paid Days', 'Basic', 'HRA', 'Conveyance', 'Bonus', 'Gross Earnings',
                  'PF (Employee)', 'Canteen', 'Total Deductions', 'Net Payable', 'PF (Employer)',
                  'Total Employer Contribution', 'Payslip Status'):
            self.assertIn(h, headers)
        for banned in ('UAN', 'ESIC', 'Bank', 'Account', 'IFSC', 'TDS', 'Overtime'):
            self.assertFalse(any(banned.lower() in str(h).lower() for h in headers), banned)
        col = {h: i for i, h in enumerate(headers)}
        by_code = {r[col['Employee ID']].value: r for r in body}
        self.assertEqual(set(by_code), {'SCA', 'SCB'})                         # HR has no salary, no payslip
        for emp in (self.emp_a, self.emp_b):
            p, r = self.payslip(self.jan, emp), by_code[emp.employee_id]
            for h, f in (('Gross Earnings', 'gross_earnings'), ('Total Deductions', 'total_deductions'),
                         ('Net Payable', 'net_pay'), ('Bonus', 'bonus'), ('Basic', 'basic')):
                self.assertEqual(D(str(r[col[h]].value)).quantize(D('0.01')), getattr(p, f).quantize(D('0.01')), (emp, h))
        self.assertEqual(D(str(by_code['SCB'][col['Conveyance']].value)), D('1600'))
        self.assertEqual(D(str(by_code['SCB'][col['Canteen']].value)), D('500'))
        self.assertEqual(by_code['SCA'][col['Conveyance']].value, 0)           # not on Emp A's payslip
        net_total = sum((p.net_pay for p in EmployeePayslip.objects.filter(cycle=self.jan)), D('0'))
        self.assertEqual(D(str(total[col['Net Payable']].value)).quantize(D('0.01')), net_total.quantize(D('0.01')))
        self.assertIn('NOT FINAL', info['Payroll status'])
        self.assertEqual(ws.freeze_panes is not None and ws.auto_filter.ref is not None, True)
        after = {p.pk: [getattr(p, f) for f in fields] for p in EmployeePayslip.objects.filter(cycle=self.jan)}
        self.assertEqual(before, after)                                        # nothing recalculated or saved
        self.assertTrue(AuditLog.objects.filter(action='payroll_register_downloaded', object_id=str(self.jan.pk),
                                                user=self.hr).exists())

    def test_formula_text_is_never_evaluated_and_final_cycles_are_not_flagged(self):
        b = self.payslip(self.jan, self.emp_b)
        b.identity_snapshot = {**(b.identity_snapshot or {}), 'employee_name': '=HYPERLINK("http://x","y")'}
        b.save(update_fields=['identity_snapshot'])
        PayrollCycle.objects.filter(pk=self.jan.pk).update(status=PayrollCycle.STATUS_PAID)
        self.jan.refresh_from_db()
        ws, headers, body, total, info = self.sheet(self.download(self.jan))
        col = {h: i for i, h in enumerate(headers)}
        cell = next(r for r in body if r[col['Employee ID']].value == 'SCB')[col['Employee Name']]
        self.assertEqual((cell.data_type, cell.value), ('s', '=HYPERLINK("http://x","y")'))
        self.assertNotIn('NOT FINAL', info['Payroll status'])

    def test_older_payslips_mark_current_details_and_saved_empty_values_stay(self):
        a, b = self.payslip(self.jan, self.emp_a), self.payslip(self.jan, self.emp_b)
        b.identity_snapshot = {**b.identity_snapshot, 'department': ''}           # empty at payroll time
        b.save(update_fields=['identity_snapshot'])
        EmployeePayslip.objects.filter(pk=a.pk).update(identity_snapshot={})       # processed before snapshots
        self.emp_a.department, self.emp_b.department = 'Now Finance', 'Now Sales'
        self.emp_a.save(update_fields=['department'])
        self.emp_b.save(update_fields=['department'])
        ws, headers, body, total, info = self.sheet(self.download(self.jan))
        col = {h: i for i, h in enumerate(headers)}
        rows = {r[col['Employee ID']].value: r for r in body}
        self.assertEqual((rows['SCB'][col['Department']].value or '', rows['SCB'][col['Employee Details Source']].value),
                         ('', 'As at payroll'))                       # empty when saved (Excel reads it back as None)
        self.assertEqual((rows['SCA'][col['Department']].value, rows['SCA'][col['Employee Details Source']].value),
                         ('Now Finance', 'Current (not recorded at payroll time)'))
        self.assertIn('1 payslip(s) were generated before employee details were saved', info['Note'])
        d = self.api.get(reverse('payslip-detail', args=[a.pk])).data['data']
        self.assertEqual((d['identity_is_current'], d['department']), (True, 'Now Finance'))
        self.assertFalse(self.api.get(reverse('payslip-detail', args=[b.pk])).data['data']['identity_is_current'])
        self.assertEqual(EmployeePayslip.objects.get(pk=a.pk).identity_snapshot, {})   # nothing backfilled

    def test_only_after_payslips_and_only_for_payroll_users(self):
        feb = self.cycle(2)                                                    # attendance approved, no payslips
        self.assertEqual(self.download(feb).status_code, 400)
        outsider = make_user('salcomp.out@test.com', role=make_role('salcomp_plain'), employee_id='SCX',
                             full_name='Plain', branch=self.branch.branch_name)
        client = APIClient()
        _login(client, outsider.email)
        self.assertEqual(self.download(self.jan, client).status_code, 403)


class PayslipLopEditStatutoryTests(SalaryFixtureMixin, TestCase):
    """The in-place LOP edit on a draft payslip is retired (Phase 2): LOP is entered in Payroll
    Days and applied by Recompute, which recalculates statutory amounts the normal way. The old
    edit-time statutory recalculation therefore no longer exists; the endpoint refuses LOP."""

    def setUp(self):
        self.make_fixtures()
        self.assign(self.emp_b, ctc='180000', effective='2026-01-01')         # ₹14,000 gross: ESI applies
        self.jan = self.cycle(1)
        process_payroll_cycle(self.jan)
        self.slip = self.payslip(self.jan, self.emp_b)
        self.assertGreater(self.slip.esi_employer, 0)

    def lop(self, days):
        return self.api.patch(reverse('payslip-reimb-bonus', args=[self.slip.pk]), {'lop_days': days}, format='json')

    def test_lop_is_refused_here_and_nothing_changes(self):
        before = self.payslip(self.jan, self.emp_b)
        resp = self.lop(2)
        self.assertEqual(resp.status_code, 400)
        self.assertIn('Payroll Days', resp.data['message'])
        after = self.payslip(self.jan, self.emp_b)
        self.assertEqual((after.lop_days, after.lop_deduction, after.esi_employee, after.net_pay),
                         (before.lop_days, before.lop_deduction, before.esi_employee, before.net_pay))

    def test_payroll_days_then_recompute_keeps_esi_of_the_run_state(self):
        before = self.payslip(self.jan, self.emp_b)
        self.assertEqual(set_payroll_days(self.api, self.jan, self.emp_b, 2).status_code, 200)
        PayrollCycle.objects.filter(pk=self.jan.pk).update(status=PayrollCycle.STATUS_ATTENDANCE_APPROVED)   # approvals reset: re-approved
        self.jan.refresh_from_db()
        process_payroll_cycle(self.jan)
        after = self.payslip(self.jan, self.emp_b)
        self.assertEqual(after.lop_days, D('2.0'))
        self.assertGreater(after.esi_employee, 0)
        self.assertEqual(after.pf_employee, before.pf_employee)
        self.assertEqual(after.net_pay, after.gross_earnings - after.total_deductions)

    def test_published_payslips_are_not_edited(self):
        EmployeePayslip.objects.filter(pk=self.slip.pk).update(status=EmployeePayslip.STATUS_SENT)
        self.assertEqual(self.lop(1).status_code, 400)


def set_payroll_days(api, cycle, employee, lop_days):
    """Payroll Days (Phase 2): LOP entered by HR for the run; applied on Recompute."""
    from django.urls import reverse
    return api.put(reverse('payroll-days-detail', args=[cycle.pk, employee.pk]),
                   {'lop_days': str(lop_days), 'reason': 'Test: LOP days entered by HR'}, format='json')


class BackfillCommandTests(SalaryFixtureMixin, TestCase):
    def setUp(self):
        self.make_fixtures()

    def test_dry_run_then_apply_and_flags_unclear_rows(self):
        cfg = EmployeeSalaryConfig.objects.create(employee=self.emp_a, annual_ctc=D('600000'),
                                                  effective_from=datetime.date(2026, 1, 1))
        jan = self.cycle(1)
        process_payroll_cycle(jan)
        before = self.payslip(jan, self.emp_a)
        stray = make_user('salcomp.stray@test.com', employee_id='SCX', branch='NoSuchBranch')
        EmployeeSalaryConfig.objects.create(employee=stray, annual_ctc=D('1'), effective_from=datetime.date(2026, 1, 1))

        out = io.StringIO()
        call_command('backfill_salary_components', stdout=out)
        self.assertIn('1 revision(s) ready, 1 skipped', out.getvalue())
        self.assertNotIn('salcomp', out.getvalue())                      # no emails/names in the report
        self.assertFalse(EmployeeSalaryComponent.objects.exists())

        call_command('backfill_salary_components', '--apply', stdout=io.StringIO())
        cfg.refresh_from_db()
        self.assertEqual((cfg.components.count(), cfg.template_structure), (3, self.standard))
        PayrollCycle.objects.filter(pk=jan.pk).update(status=PayrollCycle.STATUS_PAYSLIPS_GENERATED)
        jan.refresh_from_db()
        process_payroll_cycle(jan)                                      # same result from the snapshot
        after = self.payslip(jan, self.emp_a)
        self.assertEqual((after.gross_earnings, after.net_pay), (before.gross_earnings, before.net_pay))
        call_command('backfill_salary_components', '--apply', stdout=io.StringIO())     # idempotent
        self.assertEqual(cfg.components.count(), 3)
        from apps.accounts.models import AuditLog
        self.assertEqual(AuditLog.objects.filter(action='salary_components_backfilled').count(), 1)

    def test_unclear_histories_are_flagged_not_guessed(self):
        EmployeeSalaryConfig.objects.create(employee=self.emp_a, annual_ctc=D('1'), effective_from=datetime.date(2026, 1, 1))
        EmployeeSalaryConfig.objects.create(employee=self.emp_a, annual_ctc=D('2'), effective_from=datetime.date(2026, 2, 1))
        EmployeeSalaryConfig.objects.create(employee=self.emp_b, annual_ctc=D('1'), effective_from=datetime.date(2026, 1, 1),
                                            is_active=False)
        EmployeeSalaryConfig.objects.create(employee=self.emp_b, annual_ctc=D('2'), effective_from=datetime.date(2026, 1, 1))
        out = io.StringIO()
        call_command('backfill_salary_components', '--apply', stdout=out)
        text = out.getvalue()
        self.assertIn('2 revisions marked current', text)
        self.assertIn('same effective date', text)
        self.assertIn('0 revision(s) ready, 4 skipped', text)
        self.assertFalse(EmployeeSalaryComponent.objects.exists())


class LopRegressionTests(SalaryFixtureMixin, TestCase):
    """
    LOP stays on gross earnings (gross / working days x LOP days), as before.
    Component deductions keep their own basis (fixed, % of CTC, % of Basic on
    the full-month Basic) and are not prorated; PF / ESI / PT / LWF are
    calculated exactly as before (not on LOP-reduced wages).
    """

    def setUp(self):
        self.make_fixtures()

    def _attendance(self, employee, absent=1, half=0, working=26):
        from apps.attendance.models import AttendanceRecord
        statuses = ([AttendanceRecord.STATUS_ABSENT] * absent + [AttendanceRecord.STATUS_HALF_DAY] * half)
        statuses += [AttendanceRecord.STATUS_PRESENT] * (working - len(statuses))
        for day, status in enumerate(statuses, start=1):
            AttendanceRecord.objects.create(employee=employee, date=datetime.date(2026, 1, day), status=status)

    def test_lop_on_gross_statutory_unchanged(self):
        self.assign(self.emp_a)                                 # 35000 gross
        self._attendance(self.emp_a, absent=1)
        jan = self.cycle(1)
        process_payroll_cycle(jan)
        a = self.payslip(jan, self.emp_a)
        # LOP 35000 / 26 x 1 = 1346.15; PF still 12% of min(Basic 20000, 15000); PT on full gross
        self.assertEqual((a.total_working_days, a.lop_days, a.lop_deduction), (26, D('1.0'), D('1346.15')))
        self.assertEqual((a.pf_employee, a.pf_employer, a.pt_deduction, a.lwf_employee),
                         (D('1800.00'), D('1800.00'), D('200.00'), D('10.00')))
        self.assertEqual((a.total_deductions, a.net_pay), (D('3356.15'), D('31643.85')))

    def test_component_deductions_keep_their_basis_under_lop(self):
        self.assign(self.emp_a, components=[
            _row('Basic', PCT_CTC, 40, 'basic', order=1), _row('HRA', PCT_BASIC, 50, 'hra', order=2),
            _row('Special Allowance', FIXED, 5000, 'special_allowance', order=3),
            _row('Canteen', FIXED, 500, ctype=DED, order=4),
            _row('Welfare', PCT_BASIC, 1, ctype=DED, order=5),          # 1% of full-month Basic = 200
        ])
        self._attendance(self.emp_a, absent=1, half=1)                  # LOP 1.5 days
        jan = self.cycle(1)
        process_payroll_cycle(jan)
        a = self.payslip(jan, self.emp_a)
        # LOP 35000 / 26 x 1.5 = 2019.23 (deductions not part of gross, not prorated)
        self.assertEqual((a.lop_days, a.lop_deduction), (D('1.5'), D('2019.23')))
        self.assertEqual(a.other_deductions, {'Canteen': 500.0, 'Welfare': 200.0})
        # 2019.2308 + 1800 + 200 + 10 + 700 = 4729.23; net 35000 - 4729.2308 = 30270.77
        self.assertEqual((a.total_deductions, a.net_pay), (D('4729.23'), D('30270.77')))

    def test_esi_under_lop_unchanged(self):
        self.assign(self.emp_a, ctc='240000')                   # 17000 gross, ESI covered
        self._attendance(self.emp_a, absent=1)
        jan = self.cycle(1)
        process_payroll_cycle(jan)
        a = self.payslip(jan, self.emp_a)
        self.assertEqual((a.lop_deduction, a.esi_employee, a.esi_employer, a.pf_employee),
                         (D('653.85'), D('127.50'), D('552.50'), D('960.00')))


class OtherSalarySourcesTests(SalaryFixtureMixin, TestCase):
    """Onboarding approval and employee bulk import save the same revision + component copy as Assign CTC."""

    def setUp(self):
        self.make_fixtures()

    def test_onboarding_approval_copies_components(self):
        from apps.accounts.models import AuditLog, User
        make_role('employee')                       # OnboardingApprovalView looks this up by name
        approver = make_user('salcomp.onb@test.com', role=make_role('salcomp_onb', permission_codenames=[
            'onboarding.approve', 'settings.edit']), employee_id='SCO', branch=self.branch.branch_name)
        hire = make_user('salcomp.hire@test.com', role=None, onboarding_status=User.ONBOARDING_SUBMITTED,
                         branch=self.branch.branch_name, date_of_joining=datetime.date(2026, 3, 1))
        api = APIClient()
        _login(api, approver.email)
        resp = api.post(reverse('onboarding-approve', kwargs={'user_id': str(hire.pk)}),
                        {'decision': 'approve', 'department': 'Engineering', 'designation': 'Engineer',
                         'annual_ctc': '600000'}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        cfg = EmployeeSalaryConfig.objects.get(employee=hire)
        self.assertEqual((cfg.annual_ctc, cfg.effective_from, cfg.template_structure, cfg.components.count(), cfg.created_by),
                         (D('600000.00'), datetime.date(2026, 3, 1), self.standard, 3, approver))
        self.assertEqual(AuditLog.objects.get(action='salary_revision_created').changes['source'], 'onboarding_approval')

    def test_bulk_import_copies_components(self):
        from apps.accounts.models import Department, Designation
        from django.core.files.uploadedfile import SimpleUploadedFile
        dept = Department.objects.create(name='Engineering')
        Designation.objects.create(name='Engineer', department=dept)
        importer = make_user('salcomp.imp@test.com', role=make_role('salcomp_imp', permission_codenames=[
            'employees.create', 'settings.edit']), employee_id='SCI', branch=self.branch.branch_name)
        api = APIClient()
        _login(api, importer.email)
        csv_text = ('First Name,Last Name,Work Email,Role,Department,Designation,Branch,Date of Joining,Annual CTC\n'
                    f'Imp,One,salcomp.imp1@test.com,salcomp_emp,Engineering,Engineer,{self.branch.branch_name},'
                    '2026-04-01,"6,00,000"\n')
        resp = api.post(reverse('employee-bulk-import'),
                        {'file': SimpleUploadedFile('emp.csv', csv_text.encode(), content_type='text/csv')},
                        format='multipart')
        self.assertEqual(resp.status_code, 200, resp.data)
        cfg = EmployeeSalaryConfig.objects.get(employee__email='salcomp.imp1@test.com')
        self.assertEqual((cfg.annual_ctc, cfg.effective_from, cfg.components.count()),
                         (D('600000.00'), datetime.date(2026, 4, 1), 3))

    def test_assign_salary_is_idempotent(self):
        from apps.payroll.services_salary_components import assign_salary
        first, created = assign_salary(employee=self.emp_a, annual_ctc=D('600000'),
                                       effective_from=datetime.date(2026, 1, 1), source='test')
        again, created_again = assign_salary(employee=self.emp_a, annual_ctc=D('600000'),
                                             effective_from=datetime.date(2026, 1, 1), source='test')
        self.assertEqual((created, created_again, first.pk), (True, False, again.pk))
        self.assertEqual((EmployeeSalaryConfig.objects.filter(employee=self.emp_a).count(), first.components.count()), (1, 3))

    def test_assign_salary_adds_missing_copy_to_existing_revision(self):
        from apps.payroll.services_salary_components import assign_salary
        legacy = EmployeeSalaryConfig.objects.create(employee=self.emp_a, annual_ctc=D('600000'),
                                                     effective_from=datetime.date(2026, 1, 1))
        cfg, created = assign_salary(employee=self.emp_a, annual_ctc=D('600000'),
                                     effective_from=datetime.date(2026, 1, 1), source='test')
        self.assertEqual((cfg.pk, created, cfg.components.count()), (legacy.pk, False, 3))

    def test_component_failure_leaves_no_half_saved_revision(self):
        from unittest import mock
        from django.db import IntegrityError
        from apps.payroll.services_salary_components import assign_salary
        with mock.patch('apps.payroll.models.EmployeeSalaryComponent.objects.bulk_create',
                        side_effect=IntegrityError('boom')):
            with self.assertRaises(IntegrityError):
                assign_salary(employee=self.emp_a, annual_ctc=D('600000'),
                              effective_from=datetime.date(2026, 1, 1), source='test')
        self.assertFalse(EmployeeSalaryConfig.objects.filter(employee=self.emp_a).exists())


class SalaryDaysBasisTests(SalaryFixtureMixin, TestCase):
    """
    Branch Config -> Salary Days Basis: only the LOP divisor changes
    (per-day salary = gross / salary days). Working days (the default) is the
    original calculation; working days, paid days and ESI keep using the
    attendance working days. Gross for CTC 6,00,000 is 35,000.
    """

    def setUp(self):
        self.make_fixtures()
        self.assign(self.emp_a)
        self.assign(self.emp_b)

    def period(self, start, end, branch=None, status=PayrollCycle.STATUS_ATTENDANCE_APPROVED):
        return PayrollCycle.objects.create(cycle_start=start, cycle_end=end, pay_date=end, created_by=self.hr,
                                           status=status, branch=branch)

    def attendance(self, employee, start, end, absent=0, half=0):
        """Sundays weekly off; the first `absent` working days absent, then `half` half days, rest present."""
        from apps.attendance.models import AttendanceRecord
        day, worked, rows = start, 0, []
        while day <= end:
            if day.weekday() == 6:
                status = AttendanceRecord.STATUS_WEEKLY_OFF
            else:
                worked += 1
                status = (AttendanceRecord.STATUS_ABSENT if worked <= absent else
                          AttendanceRecord.STATUS_HALF_DAY if worked <= absent + half else
                          AttendanceRecord.STATUS_PRESENT)
            rows.append(AttendanceRecord(employee=employee, date=day, status=status))
            day += datetime.timedelta(days=1)
        AttendanceRecord.objects.bulk_create(rows)
        return worked                                           # attendance working days

    def basis(self, value, config=None):
        config = config or self.branch_config
        config.salary_days_basis = value
        config.save(update_fields=['salary_days_basis'])

    def test_calendar_days_for_28_29_30_31_day_periods(self):
        self.basis(BranchPayrollConfig.SALARY_DAYS_CALENDAR)
        # (start, end, days, LOP for 2 absent + 1 half day = 2.5 days: 35000 / days x 2.5)
        for start, end, days, lop in [
            (datetime.date(2026, 2, 1), datetime.date(2026, 2, 28), 28, D('3125.00')),
            (datetime.date(2028, 2, 1), datetime.date(2028, 2, 29), 29, D('3017.24')),     # leap year
            (datetime.date(2026, 4, 1), datetime.date(2026, 4, 30), 30, D('2916.67')),
            (datetime.date(2026, 1, 1), datetime.date(2026, 1, 31), 31, D('2822.58')),
        ]:
            with self.subTest(days=days):
                working = self.attendance(self.emp_a, start, end, absent=2, half=1)
                self.attendance(self.emp_b, start, end)                  # no LOP
                cycle = self.period(start, end)
                process_payroll_cycle(cycle)
                a, b = self.payslip(cycle, self.emp_a), self.payslip(cycle, self.emp_b)
                self.assertEqual((a.lop_days, a.lop_deduction), (D('2.5'), lop))
                self.assertEqual(a.total_working_days, working)                  # attendance kept separate
                self.assertEqual((a.identity_snapshot['salary_days_basis'], a.identity_snapshot['salary_days']),
                                 ('calendar_days', days))
                # No LOP: the full monthly salary, whatever the number of days.
                self.assertEqual((b.lop_deduction, b.gross_earnings), (D('0.00'), D('35000.00')))
                self.assertEqual(b.net_pay, b.gross_earnings - b.total_deductions)

    def test_fixed_30_and_default_working_days(self):
        jan_start, jan_end = datetime.date(2026, 1, 1), datetime.date(2026, 1, 31)
        working = self.attendance(self.emp_a, jan_start, jan_end, absent=1)             # 27 working days
        self.attendance(self.emp_b, jan_start, jan_end, half=1)
        jan = self.period(jan_start, jan_end)
        process_payroll_cycle(jan)                                               # default: working days
        a, b = self.payslip(jan, self.emp_a), self.payslip(jan, self.emp_b)
        self.assertEqual(working, 27)
        self.assertEqual((a.lop_deduction, b.lop_deduction), (D('1296.30'), D('648.15')))   # 35000 / 27 x 1, x 0.5
        self.assertEqual((a.identity_snapshot['salary_days_basis'], a.identity_snapshot['salary_days']),
                         ('working_days', 27))
        self.basis(BranchPayrollConfig.SALARY_DAYS_FIXED_30)
        feb_start, feb_end = datetime.date(2026, 2, 1), datetime.date(2026, 2, 28)
        self.attendance(self.emp_a, feb_start, feb_end, absent=3)
        self.attendance(self.emp_b, feb_start, feb_end)
        feb = self.period(feb_start, feb_end)
        process_payroll_cycle(feb)
        a = self.payslip(feb, self.emp_a)
        self.assertEqual((a.lop_days, a.lop_deduction, a.identity_snapshot['salary_days']),
                         (D('3.0'), D('3500.00'), 30))                            # 35000 / 30 x 3
        self.assertEqual(self.payslip(feb, self.emp_b).lop_deduction, D('0.00'))

    def test_each_branch_uses_its_own_basis_in_company_wide_and_branch_runs(self):
        city = City.objects.create(name='SalCompCity2', state=self.state)
        hyd = Branch.objects.create(branch_code='SCHY', branch_name='SalCompHyd', status=Branch.STATUS_ACTIVE,
                                    state=self.state, city=city)                 # no branch config: original
        fix = Branch.objects.create(branch_code='SCFX', branch_name='SalCompFixed', status=Branch.STATUS_ACTIVE,
                                    state=self.state, city=city)
        BranchPayrollConfig.objects.create(branch=fix, salary_days_basis=BranchPayrollConfig.SALARY_DAYS_FIXED_30)
        self.basis(BranchPayrollConfig.SALARY_DAYS_CALENDAR)                     # SalCompBranch
        emp_c = make_user('salcomp.c@test.com', role=self.emp_a.role, employee_id='SCC', full_name='Emp C',
                          branch=fix.branch_name)
        self.assign(emp_c)
        self.emp_b.branch = hyd.branch_name
        self.emp_b.save(update_fields=['branch'])
        start, end = datetime.date(2026, 1, 1), datetime.date(2026, 1, 31)
        for e in (self.emp_a, self.emp_b, emp_c):
            self.attendance(e, start, end, absent=1)
        jan = self.period(start, end)                                            # company-wide (Head Office)
        process_payroll_cycle(jan)
        got = {e.employee_id: (self.payslip(jan, e).lop_deduction, self.payslip(jan, e).identity_snapshot['salary_days'])
               for e in (self.emp_a, self.emp_b, emp_c)}
        self.assertEqual(got, {'SCA': (D('1129.03'), 31),                         # calendar: 35000 / 31
                               'SCB': (D('1296.30'), 27),                         # working days, as before
                               'SCC': (D('1166.67'), 30)})                        # fixed 30
        # A branch-only run for the fixed-30 branch, February.
        fs, fe = datetime.date(2026, 2, 1), datetime.date(2026, 2, 28)
        self.attendance(emp_c, fs, fe, absent=2)
        feb = self.period(fs, fe, branch=fix)
        process_payroll_cycle(feb)
        c = self.payslip(feb, emp_c)
        self.assertEqual((c.lop_deduction, c.identity_snapshot['salary_days']), (D('2333.33'), 30))
        self.assertFalse(EmployeePayslip.objects.filter(cycle=feb).exclude(employee=emp_c).exists())

    def test_lop_edit_uses_the_basis_saved_with_the_payslip(self):
        # Same date: replaces the setUp salary for the whole month (a later date would now
        # split January between the two salaries — tests_mid_month_revision).
        self.assign(self.emp_b, ctc='180000', effective='2026-01-01')            # 14,000 gross: ESI applies
        self.basis(BranchPayrollConfig.SALARY_DAYS_CALENDAR)
        start, end = datetime.date(2026, 1, 1), datetime.date(2026, 1, 31)
        self.attendance(self.emp_b, start, end)
        jan = self.period(start, end)
        process_payroll_cycle(jan)
        self.basis(BranchPayrollConfig.SALARY_DAYS_FIXED_30)                     # changed afterwards
        slip = self.payslip(jan, self.emp_b)
        # Phase 2: the payslip's in-place LOP edit is retired (nothing changes) ...
        resp = self.api.patch(reverse('payslip-reimb-bonus', args=[slip.pk]), {'lop_days': 2}, format='json')
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(self.payslip(jan, self.emp_b).lop_deduction, slip.lop_deduction)
        # ... LOP is entered in Payroll Days and Recompute applies the branch's current basis.
        self.assertEqual(set_payroll_days(self.api, jan, self.emp_b, 2).status_code, 200)
        PayrollCycle.objects.filter(pk=jan.pk).update(status=PayrollCycle.STATUS_ATTENDANCE_APPROVED)   # approvals reset: re-approved
        jan.refresh_from_db()
        process_payroll_cycle(jan)
        slip.refresh_from_db()
        self.assertEqual(slip.lop_deduction, D('933.33'))                        # 14000 / 30 x 2
        self.assertEqual((slip.identity_snapshot['salary_days_basis'], slip.identity_snapshot['salary_days']),
                         ('fixed_30', 30))
        self.assertGreater(slip.esi_employee, 0)

    def test_change_needs_recompute_for_open_runs_and_never_touches_paid_ones(self):
        start, end = datetime.date(2026, 1, 1), datetime.date(2026, 1, 31)
        self.attendance(self.emp_a, start, end, absent=1)
        self.attendance(self.emp_b, start, end)
        jan = self.period(start, end)
        process_payroll_cycle(jan)
        PayrollCycle.objects.filter(pk=jan.pk).update(status=PayrollCycle.STATUS_PAYSLIPS_GENERATED)
        dec = self.period(datetime.date(2026, 2, 1), datetime.date(2026, 2, 28))   # paid run
        process_payroll_cycle(dec)
        PayrollCycle.objects.filter(pk=dec.pk).update(status=PayrollCycle.STATUS_PAID)
        paid_before = {p.pk: (p.lop_deduction, p.net_pay, p.identity_snapshot) for p in dec.payslips.all()}
        self.assertEqual(len(paid_before), 2)
        before = self.payslip(jan, self.emp_a).lop_deduction                    # 35000 / 27

        resp = self.api.put(reverse('branch-config-detail', args=[self.branch_config.pk]),
                            {'salary_days_basis': 'calendar_days'}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertIn('keep the previous basis until you Recompute', resp.data['message'])
        self.assertEqual([c['id'] for c in resp.data['data']['recompute_cycles']], [str(jan.pk)])  # not the paid run
        self.assertEqual(self.payslip(jan, self.emp_a).lop_deduction, before)   # nothing recomputed
        issues = self.api.get(reverse('payroll-cycle-eligible-employees', args=[jan.pk])).data['data']['salary_issues']
        self.assertEqual({i['employee_id']: i['reason'] for i in issues}, {'SCA': 'days_basis_changed',
                                                                            'SCB': 'days_basis_changed',
                                                                            'SCHR': 'not_assigned'})   # HR: no salary
        jan.refresh_from_db()
        process_payroll_cycle(jan)                                               # Recompute
        self.assertEqual(self.payslip(jan, self.emp_a).lop_deduction, D('1129.03'))
        issues = self.api.get(reverse('payroll-cycle-eligible-employees', args=[jan.pk])).data['data']['salary_issues']
        self.assertEqual([i['employee_id'] for i in issues], ['SCHR'])
        self.assertEqual({p.pk: (p.lop_deduction, p.net_pay, p.identity_snapshot) for p in dec.payslips.all()},
                         paid_before)                                            # paid payroll untouched
        # Same basis saved again: no Recompute notice.
        again = self.api.put(reverse('branch-config-detail', args=[self.branch_config.pk]),
                             {'salary_days_basis': 'calendar_days'}, format='json')
        self.assertEqual((again.data['message'], again.data['data']['recompute_cycles']), ('Branch config updated.', []))

    def test_validation_permissions_and_audit(self):
        from apps.accounts.models import AuditLog
        url = reverse('branch-config-detail', args=[self.branch_config.pk])
        self.assertEqual(self.api.get(url).data['data']['salary_days_basis'], 'working_days')   # default
        self.assertEqual(self.api.put(url, {'salary_days_basis': 'weekdays'}, format='json').status_code, 400)
        viewer = make_user('salcomp.viewer@test.com', role=make_role('salcomp_view', permission_codenames=['payroll.view']),
                           employee_id='SCV', branch=self.branch.branch_name)
        api = APIClient()
        _login(api, viewer.email)
        self.assertEqual(api.put(url, {'salary_days_basis': 'fixed_30'}, format='json').status_code, 403)
        self.branch_config.refresh_from_db()
        self.assertEqual(self.branch_config.salary_days_basis, 'working_days')
        self.assertEqual(self.api.put(url, {'salary_days_basis': 'fixed_30'}, format='json').status_code, 200)
        self.assertTrue(AuditLog.objects.filter(action='payroll_branch_config_updated').exists())

    def test_register_shows_the_saved_basis_and_divisor(self):
        self.basis(BranchPayrollConfig.SALARY_DAYS_CALENDAR)
        start, end = datetime.date(2026, 1, 1), datetime.date(2026, 1, 31)
        self.attendance(self.emp_a, start, end, absent=1)
        self.attendance(self.emp_b, start, end)
        jan = self.period(start, end)
        process_payroll_cycle(jan)
        self.basis(BranchPayrollConfig.SALARY_DAYS_FIXED_30)                     # later change: not shown
        import openpyxl
        ws = openpyxl.load_workbook(io.BytesIO(self.api.get(reverse('payroll-cycle-register', args=[jan.pk])).content)).active
        rows = [[c.value for c in r] for r in ws.iter_rows()]
        head = next(i for i, r in enumerate(rows) if r[0] == 'S.No')
        col = {h: i for i, h in enumerate(rows[head])}
        sca = next(r for r in rows[head + 1:] if r[col['Employee ID']] == 'SCA')
        self.assertEqual((sca[col['Salary Days Basis']], sca[col['Salary Days (LOP divisor)']],
                          sca[col['Working Days']], sca[col['Paid Days']]), ('Calendar days', 31, 27, 30))
        # Paid Days follows the saved basis: 31 calendar days - 1 LOP (was working days - LOP).


class LopAndProrationRulesTests(SalaryFixtureMixin, TestCase):
    """
    Payroll Settings → 'LOP & proration rules from': approved unpaid leave and
    policy-converted leave LOP, joining / last-working-day proration, final-month
    pay for separated employees, missing / incomplete attendance warnings.
    Gross for CTC 6,00,000 is 35,000. January 2026: 31 days, Sundays off = 27
    working days.
    """
    JAN = (datetime.date(2026, 1, 1), datetime.date(2026, 1, 31))

    def setUp(self):
        self.make_fixtures()
        self.assign(self.emp_a)
        self.assign(self.emp_b)
        self.rules_from(datetime.date(2026, 1, 1))
        # Company weekly off: Sunday only (as the attendance helper below records).
        from apps.attendance.models import WeeklyDayPolicy
        WeeklyDayPolicy.objects.update(is_default=False)
        WeeklyDayPolicy.objects.create(name='Sunday off', policy_code='SUNOFF', saturday='working',
                                       is_default=True)
        cache.clear()

    # helpers
    def rules_from(self, day):
        from apps.payroll.models import PayrollSettings
        s = PayrollSettings.objects.first() or PayrollSettings.objects.create()
        s.lop_rules_from = day
        s.save(update_fields=['lop_rules_from'])

    period = SalaryDaysBasisTests.period
    basis = SalaryDaysBasisTests.basis

    def attendance(self, employee, start, end, statuses=None, skip=()):
        """Sundays weekly off, everything else present unless given in `statuses` {day: status}."""
        from apps.attendance.models import AttendanceRecord
        rows, day = [], start
        while day <= end:
            if day not in skip:
                status = (statuses or {}).get(day) or (AttendanceRecord.STATUS_WEEKLY_OFF if day.weekday() == 6
                                                       else AttendanceRecord.STATUS_PRESENT)
                rows.append(AttendanceRecord(employee=employee, date=day, status=status))
            day += datetime.timedelta(days=1)
        AttendanceRecord.objects.bulk_create(rows)

    def leave(self, employee, start, end, leave_type='lwp', lop_days=0, duration='full_day', total=None):
        """An approved leave; attendance shows On Leave for its days (as leave approval writes it)."""
        from apps.attendance.models import AttendanceRecord
        from apps.hrms.models import LeaveRequest, REQ_APPROVED
        LeaveRequest.objects.create(employee=employee, leave_type=leave_type, duration=duration, start_date=start,
                                    end_date=end, total_days=D(str(total or ((end - start).days + 1))),
                                    lop_days=D(str(lop_days)), reason='test', status=REQ_APPROVED,
                                    is_lwp=leave_type == 'lwp')
        day = start
        while day <= end:
            AttendanceRecord.objects.update_or_create(employee=employee, date=day,
                                                      defaults={'status': AttendanceRecord.STATUS_ON_LEAVE})
            day += datetime.timedelta(days=1)

    def separate(self, employee, last_day, status='approved', deactivate=True):
        from apps.hrms.models import SeparationRequest
        sep = SeparationRequest.objects.create(employee=employee, separation_type='resignation',
                                               reason='personal_reason', request_date=last_day - datetime.timedelta(days=30),
                                               proposed_last_working_day=last_day, status=status)
        if deactivate:
            employee.is_active = False
            employee.save(update_fields=['is_active'])
        return sep

    def jan(self, **kw):
        cycle = self.period(*self.JAN, **kw)
        process_payroll_cycle(cycle)
        return cycle

    def issues(self, cycle):
        d = self.api.get(reverse('payroll-cycle-eligible-employees', args=[cycle.pk])).data['data']
        return {(i['employee_id'], i['reason']): i['effective_from'] for i in d['salary_issues']}

    # LOP from leave
    def test_unpaid_leave_is_lop_only_from_the_rollout_cycle(self):
        d = datetime.date
        self.attendance(self.emp_a, *self.JAN)
        self.attendance(self.emp_b, *self.JAN)
        self.leave(self.emp_a, d(2026, 1, 5), d(2026, 1, 7))                      # Mon-Wed LWP, 3 days
        self.rules_from(d(2026, 2, 1))                                            # rollout later: unchanged
        before = self.jan()
        self.assertEqual(self.payslip(before, self.emp_a).lop_deduction, D('0.00'))
        self.assertNotIn('payroll_rules', self.payslip(before, self.emp_a).identity_snapshot)
        PayrollCycle.objects.filter(pk=before.pk).update(status=PayrollCycle.STATUS_CANCELLED)

        self.rules_from(d(2026, 1, 1))
        jan = self.jan()
        a = self.payslip(jan, self.emp_a)
        # Working days 27 (leave days are working days); LOP 35000 / 27 x 3
        self.assertEqual((a.total_working_days, a.lop_days, a.lop_deduction), (27, D('3.0'), D('3888.89')))
        self.assertEqual(a.identity_snapshot['leave_lop_days'], '3')
        self.assertEqual(self.payslip(jan, self.emp_b).lop_deduction, D('0.00'))  # no LOP: full salary

    def test_partial_and_half_day_leave_lop_without_double_deduction(self):
        from apps.attendance.models import AttendanceRecord
        d = datetime.date
        self.basis(BranchPayrollConfig.SALARY_DAYS_CALENDAR)
        self.attendance(self.emp_a, *self.JAN, statuses={d(2026, 1, 6): AttendanceRecord.STATUS_ABSENT,
                                                         d(2026, 1, 27): AttendanceRecord.STATUS_HALF_DAY})
        self.attendance(self.emp_b, *self.JAN)
        # Casual leave Mon 12 - Fri 16 (5 days), policy converted 2 days to LOP: the last two (15, 16).
        self.leave(self.emp_a, d(2026, 1, 12), d(2026, 1, 16), leave_type='casual', lop_days=2)
        self.leave(self.emp_a, d(2026, 1, 20), d(2026, 1, 20), duration='half_morning', total=0.5)   # half-day LWP
        # Absent on the 6th is also covered by an LWP leave later edited in attendance: counted once.
        from apps.hrms.models import LeaveRequest, REQ_APPROVED
        LeaveRequest.objects.create(employee=self.emp_a, leave_type='lwp', start_date=d(2026, 1, 6), end_date=d(2026, 1, 6),
                                    total_days=D('1'), reason='t', status=REQ_APPROVED, is_lwp=True)
        # Half day on the 27th plus a half-day LWP the same date: 0.5 once.
        LeaveRequest.objects.create(employee=self.emp_a, leave_type='lwp', duration='half_afternoon',
                                    start_date=d(2026, 1, 27), end_date=d(2026, 1, 27), total_days=D('0.5'),
                                    reason='t', status=REQ_APPROVED, is_lwp=True)
        jan = self.jan()
        a = self.payslip(jan, self.emp_a)
        # LOP: 6th 1 + 15th,16th 2 + 20th 0.5 + 27th 0.5 = 4.0; per day 35000 / 31
        self.assertEqual((a.lop_days, a.lop_deduction), (D('4.0'), D('4516.13')))
        # LOP entered in Payroll Days replaces the computed LOP (divisor 31) on Recompute; once
        # reset, Recompute restores the computed LOP.
        self.assertEqual(set_payroll_days(self.api, jan, self.emp_a, 5).status_code, 200)
        PayrollCycle.objects.filter(pk=jan.pk).update(status=PayrollCycle.STATUS_PAYSLIPS_GENERATED)
        jan.refresh_from_db()
        process_payroll_cycle(jan)
        a = self.payslip(jan, self.emp_a)
        self.assertEqual(a.lop_deduction, D('5645.16'))
        self.assertEqual(a.net_pay, a.gross_earnings - a.total_deductions)
        self.api.delete(reverse('payroll-days-detail', args=[jan.pk, self.emp_a.pk]),
                        {'reason': 'Test: back to attendance'}, format='json')
        PayrollCycle.objects.filter(pk=jan.pk).update(status=PayrollCycle.STATUS_ATTENDANCE_APPROVED)   # approvals reset: re-approved
        jan.refresh_from_db()
        process_payroll_cycle(jan)
        self.assertEqual(self.payslip(jan, self.emp_a).lop_deduction, D('4516.13'))

    # Employment period
    def test_mid_month_joining_for_28_29_30_31_day_periods(self):
        self.basis(BranchPayrollConfig.SALARY_DAYS_CALENDAR)
        d = datetime.date
        # (period, joining date, not-employed days, deduction = 35000 / days x not-employed)
        for i, (start, end, doj, outside, amount) in enumerate([
            (d(2026, 2, 1), d(2026, 2, 28), d(2026, 2, 15), 14, D('17500.00')),
            (d(2028, 2, 1), d(2028, 2, 29), d(2028, 2, 15), 14, D('16896.55')),
            (d(2026, 4, 1), d(2026, 4, 30), d(2026, 4, 16), 15, D('17500.00')),
            (d(2026, 1, 1), d(2026, 1, 31), d(2026, 1, 16), 15, D('16935.48')),
        ]):
            with self.subTest(days=(end - start).days + 1):
                emp = make_user(f'salcomp.join{i}@test.com', role=self.emp_a.role, employee_id=f'SCJ{i}',
                                branch=self.branch.branch_name, date_of_joining=doj)
                self.assign(emp, effective=doj.isoformat())
                self.attendance(emp, doj, end)
                cycle = self.period(start, end)
                process_payroll_cycle(cycle)
                p = self.payslip(cycle, emp)
                self.assertEqual(p.identity_snapshot['not_employed_days'], outside)
                self.assertEqual(D(str(p.other_deductions[PRORATION_LABEL])).quantize(D('0.01')), amount)
                self.assertEqual((p.lop_days, p.lop_deduction), (D('0.0'), D('0.00')))       # not LOP
                self.assertEqual(p.net_pay, p.gross_earnings - p.total_deductions)
                self.assertEqual(self.issues(cycle)[(emp.employee_id, 'joined_mid_cycle')], doj.isoformat())
                PayrollCycle.objects.filter(pk=cycle.pk).update(status=PayrollCycle.STATUS_CANCELLED)

    def test_joining_proration_under_working_days_and_fixed_30(self):
        d = datetime.date
        self.emp_a.date_of_joining = d(2026, 1, 16)                               # Friday
        self.emp_a.save(update_fields=['date_of_joining'])
        self.attendance(self.emp_a, d(2026, 1, 16), d(2026, 1, 31))
        self.attendance(self.emp_b, *self.JAN)
        jan = self.jan()
        a = self.payslip(jan, self.emp_a)
        # Working days: 14 worked + 13 scheduled before joining = 27; 35000 / 27 x 13
        self.assertEqual((a.total_working_days, a.identity_snapshot['salary_days'], a.identity_snapshot['not_employed_days']),
                         (14, 27, 13))
        self.assertEqual(D(str(a.other_deductions[PRORATION_LABEL])).quantize(D('0.01')), D('16851.85'))
        self.assertNotIn(PRORATION_LABEL, self.payslip(jan, self.emp_b).other_deductions)   # no joining date: full
        self.assertIn(('SCB', 'joining_date_missing'), self.issues(jan))
        PayrollCycle.objects.filter(pk=jan.pk).update(status=PayrollCycle.STATUS_CANCELLED)
        self.basis(BranchPayrollConfig.SALARY_DAYS_FIXED_30)
        a = self.payslip(self.jan(), self.emp_a)
        self.assertEqual(D(str(a.other_deductions[PRORATION_LABEL])).quantize(D('0.01')), D('16333.33'))   # 16 of 30 paid

    def test_separated_employee_paid_for_final_month_only(self):
        d = datetime.date
        self.basis(BranchPayrollConfig.SALARY_DAYS_CALENDAR)
        self.attendance(self.emp_a, *self.JAN)
        self.attendance(self.emp_b, d(2026, 1, 1), d(2026, 1, 20))
        self.separate(self.emp_b, d(2026, 1, 20))                                 # approved, then deactivated
        jan = self.jan(branch=self.branch)                                        # branch run
        b = self.payslip(jan, self.emp_b)
        self.assertEqual(D(str(b.other_deductions[PRORATION_LABEL])).quantize(D('0.01')), D('12419.35'))  # 11 of 31
        self.assertEqual(self.issues(jan)[('SCB', 'final_month')], '2026-01-20')
        self.emp_b.refresh_from_db()
        self.assertFalse(self.emp_b.is_active)                                    # login stays off
        feb = self.period(d(2026, 2, 1), d(2026, 2, 28))
        process_payroll_cycle(feb)
        self.assertFalse(EmployeePayslip.objects.filter(cycle=feb, employee=self.emp_b).exists())
        self.assertEqual(self.issues(feb).get(('SCB', 'left_before_cycle'), 'absent'), 'absent')   # not in population
        # Before the rollout the deactivated employee was simply left out (unchanged).
        self.rules_from(d(2026, 3, 1))
        PayrollCycle.objects.filter(pk=jan.pk).update(status=PayrollCycle.STATUS_CANCELLED)
        old = self.period(*self.JAN)
        old._payroll_rules_apply = False
        process_payroll_cycle(old)
        self.assertFalse(EmployeePayslip.objects.filter(cycle=old, employee=self.emp_b).exists())

    def test_final_settlement_is_flagged_not_withheld_and_already_left_is_not_paid(self):
        from apps.hrms.models import (SEP_CLEARANCE_FINANCE, SEP_DOC_FULL_FINAL_STATEMENT, SeparationClearance,
                                      SeparationDocument)
        d = datetime.date
        sep = self.separate(self.emp_b, d(2026, 1, 20))
        SeparationDocument.objects.create(request=sep, document_type=SEP_DOC_FULL_FINAL_STATEMENT, file='fnf.pdf')
        joiner = make_user('salcomp.fnf2@test.com', role=self.emp_a.role, employee_id='SCK',
                           branch=self.branch.branch_name)
        self.assign(joiner)
        sep2 = self.separate(joiner, d(2026, 1, 25))
        SeparationClearance.objects.create(request=sep2, clearance_type=SEP_CLEARANCE_FINANCE, status='approved')
        still_active = make_user('salcomp.left@test.com', role=self.emp_a.role, employee_id='SCL',
                                 branch=self.branch.branch_name)
        self.assign(still_active)
        self.separate(still_active, d(2025, 12, 31), deactivate=False)            # left, not deactivated yet
        self.separate(self.emp_a, d(2026, 2, 15), status='pending', deactivate=False)
        jan = self.jan()
        paid = set(EmployeePayslip.objects.filter(cycle=jan).values_list('employee__employee_id', flat=True))
        self.assertEqual(paid, {'SCA', 'SCB', 'SCK'})                            # earned salary is not withheld
        issues = self.issues(jan)
        self.assertEqual(issues[('SCB', 'final_settlement_review')], '2026-01-20')    # F&F statement uploaded
        self.assertEqual(issues[('SCK', 'final_settlement_review')], '2026-01-25')    # finance clearance approved
        self.assertEqual(issues[('SCL', 'left_before_cycle')], '2025-12-31')
        self.assertNotIn(('SCA', 'separation_pending'), issues)                   # last day is after this cycle
        self.assertIn(('SCA', 'joining_date_missing'), issues)


    # LOP deduction switch (Branch Config)
    def test_lop_deduction_off_records_lop_but_deducts_nothing(self):
        from apps.attendance.models import AttendanceLateMarkRules, AttendanceRecord, AttendanceSettings
        d = datetime.date
        settings_row = AttendanceSettings.objects.create(is_active=True)
        AttendanceLateMarkRules.objects.create(settings=settings_row, late_marks_per_lop=2,
                                               lop_deduction_unit='full_day', late_mark_mode='every_n')
        city = City.objects.create(name='SalCompCity4', state=self.state)
        other = Branch.objects.create(branch_code='SCB4', branch_name='SalCompOn', status=Branch.STATUS_ACTIVE,
                                      state=self.state, city=city)                    # no config: LOP deducted
        self.branch_config.lop_deduction_enabled = False
        self.branch_config.save(update_fields=['lop_deduction_enabled'])
        self.emp_b.branch = other.branch_name
        self.emp_b.save(update_fields=['branch'])
        joiner = make_user('salcomp.offjoin@test.com', role=self.emp_a.role, employee_id='SCJX',
                           branch=self.branch.branch_name, date_of_joining=d(2026, 1, 16))
        self.assign(joiner)
        self.attendance(joiner, d(2026, 1, 16), d(2026, 1, 31))
        for e in (self.emp_a, self.emp_b):
            self.attendance(e, *self.JAN, statuses={d(2026, 1, 6): AttendanceRecord.STATUS_ABSENT,
                                                    d(2026, 1, 13): AttendanceRecord.STATUS_LATE,
                                                    d(2026, 1, 14): AttendanceRecord.STATUS_LATE})
            self.leave(e, d(2026, 1, 20), d(2026, 1, 20))                              # 1 day LWP
        jan = self.jan()                                                               # company-wide run
        a, b = self.payslip(jan, self.emp_a), self.payslip(jan, self.emp_b)
        # LOP 3 = absent 1 + LWP 1 + 2 late marks (1 day): recorded for both, deducted only where enabled.
        self.assertEqual((a.lop_days, a.lop_deduction, a.identity_snapshot['lop_deduction_enabled']),
                         (D('3.0'), D('0.00'), False))
        self.assertEqual((b.lop_days, b.lop_deduction, b.identity_snapshot['lop_deduction_enabled']),
                         (D('3.0'), D('3888.89'), True))                                # 35000 / 27 x 3
        self.assertEqual(a.identity_snapshot['leave_lop_days'], '1')
        # Joining proration is not LOP: still applies with LOP off (working days: 13 of 27).
        j = self.payslip(jan, joiner)
        self.assertEqual(D(str(j.other_deductions[PRORATION_LABEL])).quantize(D('0.01')), D('16851.85'))
        self.assertEqual(j.lop_deduction, D('0.00'))
        # LOP entered in Payroll Days is recorded, still not deducted (branch setting), through Recompute.
        self.assertEqual(set_payroll_days(self.api, jan, self.emp_a, 4).status_code, 200)
        PayrollCycle.objects.filter(pk=jan.pk).update(status=PayrollCycle.STATUS_PAYSLIPS_GENERATED)
        jan.refresh_from_db()
        process_payroll_cycle(jan)
        a = self.payslip(jan, self.emp_a)
        self.assertEqual((a.lop_days, a.lop_deduction, a.identity_snapshot['lop_deduction_enabled']),
                         (D('4.0'), D('0.00'), False))
        self.assertEqual(a.net_pay, a.gross_earnings - a.total_deductions)
        # Switching it back on: Recompute notice and a run warning; nothing recomputed by itself.
        resp = self.api.put(reverse('branch-config-detail', args=[self.branch_config.pk]),
                            {'lop_deduction_enabled': True}, format='json')
        self.assertIn('keep the previous basis until you Recompute', resp.data['message'])
        self.assertEqual(self.payslip(jan, self.emp_a).lop_deduction, D('0.00'))
        self.assertIn(('SCA', 'days_basis_changed'), self.issues(jan))
        process_payroll_cycle(jan)
        # The 4 LOP days entered in Payroll Days are kept through Recompute: now deducted.
        self.assertEqual(self.payslip(jan, self.emp_a).lop_deduction, D('5185.19'))         # 35000 / 27 x 4

    def test_lop_switch_applies_to_branch_runs_and_before_the_rollout_too(self):
        from apps.attendance.models import AttendanceRecord
        d = datetime.date
        self.rules_from(None)                                                          # new rules off
        self.branch_config.lop_deduction_enabled = False
        self.branch_config.save(update_fields=['lop_deduction_enabled'])
        self.attendance(self.emp_a, *self.JAN, statuses={d(2026, 1, 6): AttendanceRecord.STATUS_ABSENT})
        a = self.payslip(self.jan(branch=self.branch), self.emp_a)
        self.assertEqual((a.lop_days, a.lop_deduction), (D('1.0'), D('0.00')))
        self.assertNotIn('payroll_rules', a.identity_snapshot)

    def test_rollout_date_boundary(self):
        d = datetime.date
        self.attendance(self.emp_a, *self.JAN)
        self.leave(self.emp_a, d(2026, 1, 5), d(2026, 1, 5))
        self.rules_from(d(2026, 1, 2))                                                 # a day after the cycle starts
        off = self.jan()
        self.assertEqual(self.payslip(off, self.emp_a).lop_deduction, D('0.00'))
        PayrollCycle.objects.filter(pk=off.pk).update(status=PayrollCycle.STATUS_CANCELLED)
        self.rules_from(d(2026, 1, 1))                                                 # the cycle's start date
        self.assertEqual(self.payslip(self.jan(), self.emp_a).lop_deduction, D('1296.30'))   # 35000 / 27

    def test_fixed_30_month_boundaries(self):
        self.basis(BranchPayrollConfig.SALARY_DAYS_FIXED_30)
        d = datetime.date
        # (period, joining date, last working day, not-employed days of 30)
        cases = [
            (d(2026, 2, 1), d(2026, 2, 28), None, None, 0),                # full February: 30 of 30
            (d(2026, 2, 1), d(2026, 2, 28), d(2026, 2, 28), None, 29),     # joins on the last day: 1 day
            (d(2028, 2, 1), d(2028, 2, 29), d(2028, 2, 2), None, 2),       # leap Feb, joins 2nd: 28 employed
            (d(2026, 4, 1), d(2026, 4, 30), None, d(2026, 4, 1), 29),      # leaves on the 1st: 1 day
            (d(2026, 1, 1), d(2026, 1, 31), d(2026, 1, 31), None, 29),     # joins on the 31st: 1 day, not 0
            (d(2026, 1, 1), d(2026, 1, 31), d(2026, 1, 2), None, 0),       # 30 employed days: full 30
            (d(2026, 3, 1), d(2026, 3, 31), None, None, 0),                # full 31-day month: 30 of 30
        ]
        for i, (start, end, doj, lwd, not_employed) in enumerate(cases):
            with self.subTest(case=i):
                emp = make_user(f'salcomp.f30.{i}@test.com', role=self.emp_a.role, employee_id=f'SCF{i}',
                                branch=self.branch.branch_name, date_of_joining=doj)
                self.assign(emp, effective='2026-01-01')
                if lwd:
                    self.separate(emp, lwd, deactivate=False)
                cycle = self.period(start, end)
                process_payroll_cycle(cycle)
                p = self.payslip(cycle, emp)
                amount = (D('35000') / 30 * not_employed).quantize(D('0.01'))
                got = D(str((p.other_deductions or {}).get(PRORATION_LABEL, 0))).quantize(D('0.01'))
                self.assertEqual((p.identity_snapshot['not_employed_days'], got), (not_employed, amount))
                self.assertGreaterEqual(p.gross_earnings - p.lop_deduction - got, 0)      # never negative
                PayrollCycle.objects.filter(pk=cycle.pk).update(status=PayrollCycle.STATUS_CANCELLED)

    # Attendance review warnings
    def test_missing_and_incomplete_attendance_are_listed_not_deducted(self):
        from apps.attendance.models import AttendanceRecord
        d = datetime.date
        self.attendance(self.emp_a, *self.JAN, skip={d(2026, 1, 7), d(2026, 1, 12)},
                        statuses={d(2026, 1, 9): AttendanceRecord.STATUS_INCOMPLETE})
        AttendanceRecord.objects.filter(employee=self.emp_a, date=d(2026, 1, 8)).update(
            first_punch_in=datetime.time(9, 30))                                 # punch-in, no punch-out
        from apps.hrms.models import LeaveRequest, REQ_APPROVED
        LeaveRequest.objects.create(employee=self.emp_a, leave_type='casual', start_date=d(2026, 1, 12),
                                    end_date=d(2026, 1, 12), total_days=D('1'), reason='t', status=REQ_APPROVED)
        self.attendance(self.emp_b, *self.JAN)
        cycle = self.period(*self.JAN, status=PayrollCycle.STATUS_ATTENDANCE_PENDING)
        gaps = self.api.get(reverse('payroll-attendance-summary', args=[cycle.pk])).data['data']['attendance_gaps']
        gaps = [g for g in gaps if g['employee_id'] in ('SCA', 'SCB')]           # (HR has no attendance at all)
        self.assertEqual(gaps, [{'employee_uuid': str(self.emp_a.pk), 'employee_id': 'SCA', 'full_name': 'Emp A',
                                 'missing_count': 1, 'missing_dates': ['2026-01-07'],     # 12th: approved leave
                                 'incomplete_count': 2, 'incomplete_dates': ['2026-01-08', '2026-01-09']}])
        PayrollCycle.objects.filter(pk=cycle.pk).update(status=PayrollCycle.STATUS_ATTENDANCE_APPROVED)
        cycle.refresh_from_db()
        process_payroll_cycle(cycle)
        self.assertEqual(self.payslip(cycle, self.emp_a).lop_days, D('0.0'))   # warning only: nothing deducted
        self.assertFalse(AttendanceRecord.objects.filter(employee=self.emp_a, date=d(2026, 1, 7)).exists())

    def test_branches_keep_their_basis_and_finalised_payroll_is_untouched(self):
        d = datetime.date
        city = City.objects.create(name='SalCompCity3', state=self.state)
        hyd = Branch.objects.create(branch_code='SCH3', branch_name='SalCompHyd3', status=Branch.STATUS_ACTIVE,
                                    state=self.state, city=city)
        self.basis(BranchPayrollConfig.SALARY_DAYS_CALENDAR)
        self.emp_b.branch = hyd.branch_name                                       # working days (no config)
        self.emp_b.save(update_fields=['branch'])
        for e in (self.emp_a, self.emp_b):
            self.attendance(e, *self.JAN)
            self.leave(e, d(2026, 1, 5), d(2026, 1, 6))                           # 2 days LWP each
        paid = self.period(d(2025, 12, 1), d(2025, 12, 31), status=PayrollCycle.STATUS_PAID)
        jan = self.jan()
        self.assertEqual((self.payslip(jan, self.emp_a).lop_deduction, self.payslip(jan, self.emp_b).lop_deduction),
                         (D('2258.06'), D('2592.59')))                           # 35000/31 x 2, 35000/27 x 2
        from apps.payroll.views.cycles import PayrollAlreadyProcessing
        self.assertFalse(EmployeePayslip.objects.filter(cycle=paid).exists())
        resp = self.api.post(reverse('payroll-process', args=[paid.pk]), {}, format='json')
        self.assertNotEqual(resp.status_code, 200)                                # finalised: refused


class AttendanceGateTests(SalaryFixtureMixin, TestCase):
    """Controlled override: final attendance approval and payroll processing are
    refused while payroll-eligible employees have missing / incomplete attendance,
    unless HR records an override with a reason. Approvals and the override are
    reset when attendance changes afterwards. Nothing is marked absent or deducted."""
    JAN = (datetime.date(2026, 1, 1), datetime.date(2026, 1, 31))
    period = SalaryDaysBasisTests.period
    attendance = LopAndProrationRulesTests.attendance

    def setUp(self):
        self.make_fixtures()
        self.assign(self.emp_a)
        self.assign(self.emp_b)
        from apps.attendance.models import WeeklyDayPolicy
        from apps.payroll.models import PayrollSettings
        WeeklyDayPolicy.objects.update(is_default=False)
        WeeklyDayPolicy.objects.create(name='Sunday off', policy_code='SUNOFF2', saturday='working', is_default=True)
        s = PayrollSettings.objects.first() or PayrollSettings.objects.create()
        s.approval_levels = PayrollSettings.APPROVAL_L1
        s.save(update_fields=['approval_levels'])
        cache.clear()
        d = datetime.date
        self.attendance(self.emp_a, *self.JAN, skip={d(2026, 1, 7)})          # 1 working day without attendance
        self.attendance(self.emp_b, *self.JAN)
        self.cycle = self.period(*self.JAN, status=PayrollCycle.STATUS_ATTENDANCE_PENDING)

    def approve(self, level='L1', api=None):
        return (api or self.api).post(reverse('payroll-approve-attendance', args=[self.cycle.pk]),
                                      {'level': level, 'comment': 'ok'}, format='json')

    def process(self):
        return self.api.post(reverse('payroll-process', args=[self.cycle.pk]), {}, format='json')

    def override(self, reason='Attendance kept outside HRMS; verified by branch', api=None):
        return (api or self.api).post(reverse('payroll-attendance-override', args=[self.cycle.pk]),
                                      {'reason': reason}, format='json')

    def summary(self):
        return self.api.get(reverse('payroll-attendance-summary', args=[self.cycle.pk])).data['data']

    def fill_gap(self):
        from apps.attendance.models import AttendanceRecord
        AttendanceRecord.objects.create(employee=self.emp_a, date=datetime.date(2026, 1, 7),
                                        status=AttendanceRecord.STATUS_PRESENT)

    def test_final_approval_blocked_until_override_then_processing_deducts_nothing(self):
        from apps.accounts.models import AuditLog
        resp = self.approve()
        self.assertEqual(resp.status_code, 409, resp.data)
        self.assertIn('Final attendance approval is blocked: 1 employee(s) have 1 working day(s) without attendance',
                      resp.data['message'])
        self.assertEqual(resp.data['data']['attendance_gaps'][0]['missing_dates'], ['2026-01-07'])
        self.cycle.refresh_from_db()
        self.assertEqual((self.cycle.status, self.cycle.attendance_approved_by_l1_id),
                         (PayrollCycle.STATUS_ATTENDANCE_PENDING, None))           # rolled back
        self.assertFalse(AuditLog.objects.filter(object_id=str(self.cycle.pk),
                                                 action__startswith='payroll_attendance_l1').exists())
        gate = self.summary()['attendance_gate']
        self.assertEqual((gate['employees'], gate['missing_days'], gate['incomplete_days'], gate['blocked'],
                          gate['can_override'], gate['override']), (1, 1, 0, True, True, None))

        self.assertEqual(self.override(reason='short').status_code, 400)
        resp = self.override()
        self.assertEqual(resp.status_code, 200, resp.data)
        log = AuditLog.objects.get(object_id=str(self.cycle.pk), action='payroll_attendance_override')
        self.assertEqual((log.user, log.changes['reason'], log.changes['attendance_gaps']),
                         (self.hr, 'Attendance kept outside HRMS; verified by branch',
                          {'employees': 1, 'missing_days': 1, 'incomplete_days': 0, 'pending_corrections': 0}))
        self.assertEqual(log.changes['employees'], [{'employee_id': 'SCA', 'missing_days': 1, 'incomplete_days': 0}])
        gate = self.summary()['attendance_gate']
        self.assertEqual((gate['blocked'], gate['override']['by'], gate['override']['missing_days']),
                         (False, 'Sal HR', 1))
        self.assertEqual(self.override().status_code, 400)                        # already recorded

        self.assertEqual(self.approve().status_code, 200)
        self.cycle.refresh_from_db()
        self.assertEqual(self.cycle.status, PayrollCycle.STATUS_ATTENDANCE_APPROVED)
        self.assertEqual(self.process().status_code, 200)
        self.assertEqual(self.payslip(self.cycle, self.emp_a).lop_days, D('0'))   # no automatic LOP
        from apps.attendance.models import AttendanceRecord
        self.assertFalse(AttendanceRecord.objects.filter(employee=self.emp_a, date=datetime.date(2026, 1, 7)).exists())

    def test_l1_allowed_with_gaps_when_l2_is_the_final_stage(self):
        from apps.payroll.models import PayrollSettings
        PayrollSettings.objects.update(approval_levels=PayrollSettings.APPROVAL_L1_L2)
        self.assertEqual(self.approve('L1').status_code, 200)
        self.assertEqual(self.approve('L2').status_code, 409)
        self.cycle.refresh_from_db()
        self.assertEqual((self.cycle.status, self.cycle.attendance_approved_by_l2_id),
                         (PayrollCycle.STATUS_ATTENDANCE_PENDING, None))
        self.override()
        self.assertEqual(self.approve('L2').status_code, 200)

    def test_processing_blocked_without_override_and_allowed_when_attendance_complete(self):
        PayrollCycle.objects.filter(pk=self.cycle.pk).update(status=PayrollCycle.STATUS_ATTENDANCE_APPROVED)
        resp = self.process()
        self.assertEqual(resp.status_code, 409, resp.data)
        self.assertIn('Payroll processing is blocked', resp.data['message'])
        self.assertFalse(EmployeePayslip.objects.filter(cycle=self.cycle).exists())
        self.fill_gap()
        self.assertEqual(self.process().status_code, 200)

    def test_attendance_change_invalidates_approvals_and_override(self):
        from apps.accounts.models import AuditLog
        from apps.attendance.models import AttendanceRecord
        self.fill_gap()
        self.assertEqual(self.approve().status_code, 200)                         # no gaps: approved
        self.assertEqual(self.process().status_code, 200)
        self.cycle.refresh_from_db()
        self.assertEqual(self.cycle.status, PayrollCycle.STATUS_PAYSLIPS_GENERATED)
        AttendanceRecord.objects.filter(employee=self.emp_b, date=datetime.date(2026, 1, 5)).update(
            status=AttendanceRecord.STATUS_ABSENT)                                # bulk update, no signals
        detail = self.api.get(reverse('payroll-cycle-detail', args=[self.cycle.pk])).data['data']
        self.assertEqual(detail['status'], PayrollCycle.STATUS_ATTENDANCE_PENDING)
        self.cycle.refresh_from_db()
        self.assertIsNone(self.cycle.attendance_approved_by_l1_id)
        self.assertTrue(AuditLog.objects.filter(object_id=str(self.cycle.pk),
                                                action='payroll_attendance_approvals_invalidated').exists())
        self.assertEqual(self.process().status_code, 400)                         # must be approved again
        resp = self.api.post(reverse('payroll-mark-paid', args=[self.cycle.pk]), {}, format='json')
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(self.approve().status_code, 200)                         # re-approval
        self.assertEqual(self.process().status_code, 200)
        self.assertEqual(self.payslip(self.cycle, self.emp_b).lop_days, D('1'))  # existing formula, new data

    def test_override_lapses_when_attendance_changes(self):
        from apps.attendance.models import AttendanceRecord
        self.override()
        AttendanceRecord.objects.filter(employee=self.emp_b, date=datetime.date(2026, 1, 9)).delete()
        gate = self.summary()['attendance_gate']
        self.assertEqual((gate['blocked'], gate['override'], gate['employees'], gate['missing_days']),
                         (True, None, 2, 2))
        self.assertIsNotNone(gate['last_invalidated_at'])
        self.assertEqual(self.approve().status_code, 409)

    def test_only_payroll_eligible_employees_counted(self):
        # HR (no salary revision) and an employee of another branch's cycle are not counted.
        city = City.objects.create(name='GateCity', state=self.state)
        other = Branch.objects.create(branch_code='GTO', branch_name='GateOther', status=Branch.STATUS_ACTIVE,
                                      state=self.state, city=city)
        outsider = make_user('gate.out@test.com', role=make_role('gate_emp'), employee_id='GTO1', full_name='Out',
                             branch=other.branch_name)
        self.assign(outsider)
        PayrollCycle.objects.filter(pk=self.cycle.pk).update(branch=self.branch)
        data = self.summary()
        self.assertEqual([g['employee_id'] for g in data['attendance_gaps']], ['SCA'])
        self.assertEqual(data['attendance_gate']['employees'], 1)

    def test_override_permissions(self):
        emp_api = APIClient()
        _login(emp_api, self.emp_a.email)
        self.assertEqual(self.override(api=emp_api).status_code, 403)
        PayrollCycle.objects.filter(pk=self.cycle.pk).update(status=PayrollCycle.STATUS_PAID)
        self.assertEqual(self.override().status_code, 400)                        # finalized: not overridable

    def test_approvals_given_before_the_gate_are_not_reset(self):
        PayrollCycle.objects.filter(pk=self.cycle.pk).update(status=PayrollCycle.STATUS_ATTENDANCE_APPROVED,
                                                             attendance_approved_by_l1=self.hr)
        detail = self.api.get(reverse('payroll-cycle-detail', args=[self.cycle.pk])).data['data']
        self.assertEqual(detail['status'], PayrollCycle.STATUS_ATTENDANCE_APPROVED)

    def test_salary_assignment_is_not_an_attendance_change(self):
        newcomer = make_user('gate.new@test.com', role=make_role('gate_new'), employee_id='GTN1', full_name='New',
                             branch=self.branch.branch_name)                     # no salary yet: not counted
        self.fill_gap()
        self.assertEqual(self.approve().status_code, 200)
        self.assign(newcomer)                                                      # salary, but no attendance
        self.cycle.refresh_from_db()
        detail = self.api.get(reverse('payroll-cycle-detail', args=[self.cycle.pk])).data['data']
        self.assertEqual(detail['status'], PayrollCycle.STATUS_ATTENDANCE_APPROVED)  # not reset ...
        gate = self.summary()['attendance_gate']
        self.assertEqual((gate['blocked'], gate['employees']), (True, 1))           # ... but newcomer's gaps block
        self.assertEqual(self.process().status_code, 409)

    def test_override_lapses_when_more_gaps_appear(self):
        newcomer = make_user('gate.new2@test.com', role=make_role('gate_new2'), employee_id='GTN2', full_name='New2',
                             branch=self.branch.branch_name)
        self.override()
        self.assign(newcomer)                                     # same attendance, more gaps than overridden
        gate = self.summary()['attendance_gate']
        self.assertEqual((gate['blocked'], gate['override'], gate['can_override']), (True, None, True))
        self.assertEqual(self.override().status_code, 200)                         # a new override covers them
        self.assertEqual(self.approve().status_code, 200)

    def _approved_without_gaps(self):
        self.fill_gap()
        self.assertEqual(self.approve().status_code, 200)
        self.cycle.refresh_from_db()
        self.assertEqual(self.cycle.status, PayrollCycle.STATUS_ATTENDANCE_APPROVED)

    def _status_now(self):
        return self.api.get(reverse('payroll-cycle-detail', args=[self.cycle.pk])).data['data']['status']

    def test_holiday_calendar_change_resets_approvals(self):
        from apps.hrms.models import Holiday
        self._approved_without_gaps()
        Holiday.objects.create(name='Gate Day', date=datetime.date(2026, 1, 20))   # company-wide
        self.assertEqual(self._status_now(), PayrollCycle.STATUS_ATTENDANCE_PENDING)

    def test_late_mark_excused_after_approval_resets_approvals(self):
        # Approving a late clock-in request (late_excused) after the attendance
        # approval changes late-mark LOP, so the cycle must be approved again.
        from apps.attendance.models import AttendanceRecord
        AttendanceRecord.objects.filter(employee=self.emp_b, date=datetime.date(2026, 1, 8)).update(
            status=AttendanceRecord.STATUS_LATE, is_late=True)
        self._approved_without_gaps()
        AttendanceRecord.objects.filter(employee=self.emp_b, date=datetime.date(2026, 1, 8)).update(late_excused=True)
        self.assertEqual(self._status_now(), PayrollCycle.STATUS_ATTENDANCE_PENDING)

    def test_weekly_off_change_resets_approvals(self):
        from apps.attendance.models import WeeklyDayPolicy
        self._approved_without_gaps()
        policy = WeeklyDayPolicy.objects.get(policy_code='SUNOFF2')
        policy.saturday = 'off'
        policy.save()                                       # signal clears the weekly-off cache
        self.assertEqual(self._status_now(), PayrollCycle.STATUS_ATTENDANCE_PENDING)

    def test_published_and_finalized_cycles_are_never_reset(self):
        from apps.attendance.models import AttendanceRecord
        self._approved_without_gaps()
        PayrollCycle.objects.filter(pk=self.cycle.pk).update(status=PayrollCycle.STATUS_QUERY_WINDOW_OPEN)
        AttendanceRecord.objects.filter(employee=self.emp_b, date=datetime.date(2026, 1, 5)).update(status='absent')
        self.assertEqual(self._status_now(), PayrollCycle.STATUS_QUERY_WINDOW_OPEN)

    def test_other_branch_payroll_user_cannot_override(self):
        city = City.objects.create(name='GateCity2', state=self.state)
        other = Branch.objects.create(branch_code='GT2', branch_name='GateOther2', status=Branch.STATUS_ACTIVE,
                                      state=self.state, city=city)
        PayrollCycle.objects.filter(pk=self.cycle.pk).update(branch=self.branch)
        branch_hr = make_user('gate.bhr@test.com', employee_id='GTBHR', full_name='Other HR', branch=other.branch_name,
                              role=make_role('gate_branch_hr', permission_codenames=['payroll.view', 'payroll.edit']))
        api = APIClient()
        _login(api, branch_hr.email)
        self.assertEqual(self.override(api=api).status_code, 403)
        self.assertEqual(self.summary()['attendance_gate']['override'], None)

    def test_manager_final_l1_is_blocked_too(self):
        from apps.payroll.models import ManagerAttendanceApproval
        mgr = make_user('gate.mgr@test.com', employee_id='GTMGR', full_name='Gate Mgr', branch=self.branch.branch_name,
                        role=make_role('gate_mgr', can_manage_team=True))
        ManagerAttendanceApproval.objects.create(cycle=self.cycle, manager=mgr)
        api = APIClient()
        _login(api, mgr.email)
        resp = self.approve(api=api)
        self.assertEqual(resp.status_code, 409, resp.data)
        self.assertIsNone(ManagerAttendanceApproval.objects.get(cycle=self.cycle, manager=mgr).approved_at)
        self.override()
        self.assertEqual(self.approve(api=api).status_code, 200)



class PayslipPdfTests(SalaryFixtureMixin, TestCase):
    """Payslip PDF stored on Dispatch (private storage), in the payslip's layout; employees
    download only their own dispatched payslip, HR within payroll scope."""

    def setUp(self):
        from django.core.files.storage import InMemoryStorage
        from unittest import mock
        self.make_fixtures()
        make_role('salcomp_emp', permission_codenames=['payroll.view_own'])
        cache.clear()
        storage = InMemoryStorage()
        p = mock.patch.object(EmployeePayslip._meta.get_field('payslip_pdf'), 'storage', storage)
        p.start()
        self.addCleanup(p.stop)
        self.assign(self.emp_a)
        self.assign(self.emp_b)
        self.jan = self.cycle(1)
        process_payroll_cycle(self.jan)
        self.jan.refresh_from_db()

    def dispatch(self):
        from unittest import mock
        from apps.payroll.tasks import store_payslip_pdfs
        with mock.patch('apps.payroll.tasks.generate_payslip_pdfs.apply_async',
                        side_effect=lambda args, **kw: store_payslip_pdfs(args[1])):
            r = self.run_dispatch()
        self.assertEqual(r.status_code, 200, r.data)

    def run_dispatch(self):
        # Only the PDF callback runs here: Dispatch's emails go through a thread helper
        # that closes its own DB connection, which would close the test's connection.
        with self.captureOnCommitCallbacks(execute=False) as callbacks:
            r = self.api.post(reverse('payslip-dispatch', args=[self.jan.pk]), format='json')
        for cb in callbacks:
            if getattr(cb, '__name__', '') == '_queue_pdfs':
                cb()
        return r

    def client_for(self, user):
        c = APIClient()
        _login(c, user.email)
        return c

    def test_pdf_stored_on_dispatch_and_access_is_checked(self):
        a = self.payslip(self.jan, self.emp_a)
        url = reverse('payslip-pdf', args=[a.pk])
        self.assertEqual(self.client_for(self.emp_a).get(url).status_code, 404)        # draft: not the employee's yet
        self.assertIsNone(self.client_for(self.emp_a).get(reverse('payslip-detail', args=[a.pk])).data.get('data', {})
                          .get('payslip_pdf'))
        self.dispatch()
        a.refresh_from_db()
        self.assertTrue(a.payslip_pdf.name.endswith(f'payslip_{a.pk}.pdf'))
        own = self.client_for(self.emp_a).get(url)
        self.assertEqual((own.status_code, own['Content-Type']), (200, 'application/pdf'))
        self.assertTrue(own.content.startswith(b'%PDF'))
        self.assertIn('attachment; filename="Payslip_SCA_Jan2026.pdf"', own['Content-Disposition'])
        self.assertEqual(self.client_for(self.emp_b).get(url).status_code, 404)        # someone else's
        self.assertEqual(self.api.get(url).status_code, 200)                           # HR
        detail = self.client_for(self.emp_a).get(reverse('payslip-detail', args=[a.pk])).data['data']
        self.assertEqual(detail['payslip_pdf'], f'/payroll/payslips/{a.pk}/pdf/')    # never the file's own link

    def test_wage_slip_layout_and_special_characters(self):
        from apps.accounts.models import Company
        from apps.payroll.models import PayrollSettings
        from apps.payroll.views.ecr import build_payslip_pdf
        Company.objects.update_or_create(defaults={'company_name': 'R & D <Staffing>', 'address': 'A', 'city': 'B',
                                                   'state': 'C', 'pin_code': '400001'})
        PayrollSettings.objects.update(payslip_template='wage_slip', fixed_deduction_rows=['TDS'])
        slip = self.payslip(self.jan, self.emp_a)
        EmployeePayslip.objects.filter(pk=slip.pk).update(template='wage_slip')
        slip.refresh_from_db()
        self.assertTrue(build_payslip_pdf(slip).startswith(b'%PDF'))
        EmployeePayslip.objects.filter(pk=slip.pk).update(template='standard')
        slip.refresh_from_db()
        self.assertTrue(build_payslip_pdf(slip).startswith(b'%PDF'))

    def test_pdf_built_on_first_download_when_the_task_could_not_run(self):
        from unittest import mock
        with mock.patch('apps.payroll.tasks.generate_payslip_pdfs.apply_async', side_effect=RuntimeError('broker')):
            self.assertEqual(self.run_dispatch().status_code, 200)
        a = self.payslip(self.jan, self.emp_a)
        self.assertFalse(a.payslip_pdf)
        self.assertEqual(self.client_for(self.emp_a).get(reverse('payslip-pdf', args=[a.pk])).status_code, 200)
        a.refresh_from_db()
        self.assertTrue(a.payslip_pdf)

    def test_wage_slip_lop_split_matches_the_screen(self):
        from apps.payroll.views.ecr import _split_lop, _wage_slip_title
        self.assertEqual(_split_lop([20000, 10000, 5000], 1346.15), [19231, 9615, 4808])
        self.assertEqual(sum(_split_lop([20000, 10000, 5000], 1346.15)), 33654)
        self.assertEqual(_wage_slip_title('2026-09-01', '2026-09-30'), 'WAGES SLIP FOR THE MONTH OF SEPTEMBER-2026')
        self.assertEqual(_wage_slip_title('2026-08-24', '2026-09-22'), 'WAGES SLIP FOR THE PERIOD 24 AUG-26 TO 22 SEP-26')


class PendingCorrectionGateTests(SalaryFixtureMixin, TestCase):
    """Final attendance approval and payroll processing wait for correction requests and
    late-arrival justifications of the period (awaiting L1 / L2 or sent back for
    resubmission); the existing HR override with a reason applies."""
    JAN = (datetime.date(2026, 1, 1), datetime.date(2026, 1, 31))
    period = SalaryDaysBasisTests.period
    attendance = LopAndProrationRulesTests.attendance

    def setUp(self):
        from apps.attendance.models import WeeklyDayPolicy
        from apps.payroll.models import PayrollSettings
        self.make_fixtures()
        self.assign(self.emp_a)
        self.assign(self.emp_b)
        WeeklyDayPolicy.objects.update(is_default=False)
        WeeklyDayPolicy.objects.create(name='Sunday off', policy_code='SUNOFF3', saturday='working', is_default=True)
        s = PayrollSettings.objects.first() or PayrollSettings.objects.create()
        s.approval_levels = PayrollSettings.APPROVAL_L1
        s.save(update_fields=['approval_levels'])
        cache.clear()
        self.attendance(self.emp_a, *self.JAN)                                  # complete attendance
        self.attendance(self.emp_b, *self.JAN)
        self.cycle = self.period(*self.JAN, status=PayrollCycle.STATUS_ATTENDANCE_PENDING)

    def request(self, status, day=datetime.date(2026, 1, 12), kind='punch', employee=None):
        from apps.attendance.models import AttendanceCorrection
        return AttendanceCorrection.objects.create(
            employee=employee or self.emp_a, date=day, punch_type='IN', requested_in_time=datetime.time(9, 30),
            reason='forgot_to_punch', status=status, created_by=employee or self.emp_a, kind=kind)

    def approve(self):
        return self.api.post(reverse('payroll-approve-attendance', args=[self.cycle.pk]),
                             {'level': 'L1', 'comment': 'ok'}, format='json')

    def test_pending_requests_block_until_decided_or_overridden(self):
        from apps.accounts.models import AuditLog
        from apps.attendance.models import AttendanceCorrection
        req = self.request(AttendanceCorrection.STATUS_PENDING)
        r = self.approve()
        self.assertEqual(r.status_code, 409, r.data)
        self.assertIn('1 attendance correction / late-arrival request(s) for this period are still awaiting a decision',
                      r.data['message'])
        self.assertEqual(r.data['data']['pending_corrections'][0]['dates'], ['2026-01-12'])
        gate = self.api.get(reverse('payroll-attendance-summary', args=[self.cycle.pk])).data['data']['attendance_gate']
        self.assertEqual((gate['blocked'], gate['pending_corrections'], gate['can_override']), (True, 1, True))
        # Decided: no longer pending.
        AttendanceCorrection.objects.filter(pk=req.pk).update(status=AttendanceCorrection.STATUS_REJECTED)
        self.assertEqual(self.approve().status_code, 200)
        # Processing re-checks: a new request sent back for resubmission blocks it; override lets it through.
        self.request(AttendanceCorrection.STATUS_RESUBMIT, kind='late_justification')
        r = self.api.post(reverse('payroll-process', args=[self.cycle.pk]), {}, format='json')
        self.assertEqual(r.status_code, 409, r.data)
        o = self.api.post(reverse('payroll-attendance-override', args=[self.cycle.pk]),
                          {'reason': 'Late slips reviewed offline with the branch'}, format='json')
        self.assertEqual(o.status_code, 200, o.data)
        log = AuditLog.objects.get(action='payroll_attendance_override', object_id=str(self.cycle.pk))
        self.assertEqual(log.changes['pending_corrections'], [{'employee_id': 'SCA', 'dates': ['2026-01-12']}])
        self.assertEqual(self.api.post(reverse('payroll-process', args=[self.cycle.pk]), {}, format='json').status_code, 200)

    def test_requests_outside_the_period_or_population_do_not_block(self):
        from apps.attendance.models import AttendanceCorrection
        self.request(AttendanceCorrection.STATUS_L2_PENDING, day=datetime.date(2026, 2, 3))     # next period
        self.request(AttendanceCorrection.STATUS_APPROVED)                                      # decided
        self.assertEqual(self.approve().status_code, 200)
