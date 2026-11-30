"""Slip API, PDF, additional salary, shadow comparison against live payroll, and CTC conversion (fictional data)."""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.payroll.models import EmployeePayslip, EmployeeSalaryConfig, PayrollCycle, PayrollSettings
from apps.payroll.models_compensation import EmployeeCompensation
from apps.payroll.models_pay_component import PayComponent
from apps.payroll.models_pay_structure import PayStructure, PayStructureComponent
from apps.payroll.models_salary_slip import SalarySlip
from apps.payroll.services_shadow_compare import compare_amounts

API = '/api/payroll/setup'
D = Decimal


class _Base(TestCase):
    def setUp(self):
        cache.clear()
        PayrollSettings.objects.get_or_create()
        self.admin = make_user('slipapi-admin@test.com', role=make_role('slipapi_admin', permission_codenames=['payroll.view', 'payroll.edit']))
        self.viewer = make_user('slipapi-viewer@test.com', role=make_role('slipapi_viewer', permission_codenames=['payroll.view']))
        self.employee = make_user('slipapi-emp@test.com', employee_id='FX200', full_name='Fictional Two', date_of_joining=date(2025, 1, 1))
        codes = [('BASIC', 'earning', 'base * 0.5', True), ('HRA', 'earning', 'BASIC * 0.4', False),
                 ('SPECIAL', 'earning', 'base - base * 0.5 - base * 0.2', True), ('PF_EE', 'deduction', 'round(min(BASIC, 15000) * 0.12)', False),
                 ('BONUS', 'earning', '', False)]
        for code, category, formula, prorated in codes:
            PayComponent.objects.create(code=code, name=code.title(), category=category, calculation_method='formula' if formula else 'fixed',
                                        formula=formula, depends_on_payment_days=prorated, status='published')
        self.structure = PayStructure.objects.create(code='SHADOW-STD', name='Std', status=PayStructure.STATUS_PUBLISHED)
        for order, (code, *_rest) in enumerate(codes[:4]):
            PayStructureComponent.objects.create(structure=self.structure, component_code=code, order=order)
        EmployeeCompensation.objects.create(employee=self.employee, pay_structure=self.structure, annual_ctc=D('360000'), base=D('30000'),
                                            effective_from=date(2026, 1, 1), status='submitted', submitted_at=timezone.now())
        self.api = APIClient()
        self.api.force_authenticate(self.admin)


class SlipApiTests(_Base):
    def test_create_read_submit_and_pdf(self):
        response = self.api.post(f'{API}/slips/', {'employee': str(self.employee.pk), 'period_start': '2026-04-01', 'period_end': '2026-04-30'}, format='json')
        self.assertEqual(response.status_code, 201, response.content)
        slip = response.json()['data']
        self.assertEqual((slip['gross_pay'], slip['net_pay'], slip['is_shadow']), ('30000', '28200', True))
        self.assertEqual([line['component_code'] for line in slip['lines']], ['BASIC', 'HRA', 'SPECIAL', 'PF_EE'])
        pdf = self.api.get(f'{API}/slips/{slip["id"]}/pdf/')
        self.assertEqual((pdf.status_code, pdf['Content-Type']), (200, 'application/pdf'))
        self.assertTrue(pdf.content.startswith(b'%PDF'))
        self.assertEqual(self.api.post(f'{API}/slips/{slip["id"]}/submit/').status_code, 200)
        self.assertIn('Only a draft', self.api.post(f'{API}/slips/{slip["id"]}/recalculate/').json()['message'])

    def test_additional_salary_draft_is_ignored_until_submitted(self):
        created = self.api.post(f'{API}/additional-salary/', {'employee': str(self.employee.pk), 'component': 'BONUS', 'amount': '2500',
                                                              'payroll_date': '2026-04-15'}, format='json').json()['data']
        body = {'employee': str(self.employee.pk), 'period_start': '2026-04-01', 'period_end': '2026-04-30'}
        self.assertEqual(self.api.post(f'{API}/slips/', body, format='json').json()['data']['gross_pay'], '30000')
        self.api.post(f'{API}/additional-salary/{created["id"]}/submit/')
        self.assertEqual(self.api.post(f'{API}/slips/', body, format='json').json()['data']['gross_pay'], '32500')

    def test_viewer_reads_but_cannot_make_slips(self):
        viewer = APIClient()
        viewer.force_authenticate(self.viewer)
        self.assertEqual(viewer.get(f'{API}/slips/').status_code, 200)
        body = {'employee': str(self.employee.pk), 'period_start': '2026-04-01', 'period_end': '2026-04-30'}
        self.assertEqual(viewer.post(f'{API}/slips/', body, format='json').status_code, 403)


class ShadowTests(_Base):
    def live_cycle(self):
        cycle = PayrollCycle.objects.create(cycle_start=date(2026, 4, 1), cycle_end=date(2026, 4, 30), pay_date=date(2026, 4, 30), created_by=self.admin)
        EmployeePayslip.objects.create(cycle=cycle, employee=self.employee, annual_ctc=D('360000'), monthly_ctc=D('30000'), basic=D('15000'),
                                       hra=D('6000'), special_allowance=D('8800'), pf_employee=D('1800'), gross_earnings=D('29800'),
                                       total_deductions=D('1800'), net_pay=D('28000'))
        return cycle

    def test_shadow_run_never_changes_live_payroll_and_the_comparison_flags_differences(self):
        cycle = self.live_cycle()
        before = list(EmployeePayslip.objects.values('basic', 'net_pay', 'status'))
        run = self.api.post(f'{API}/shadow/run/', {'cycle': str(cycle.pk)}, format='json').json()['data']
        self.assertEqual((run['created'], run['errors']), (1, []))
        self.assertEqual(list(EmployeePayslip.objects.values('basic', 'net_pay', 'status')), before)
        report = self.api.get(f'{API}/shadow/compare/', {'cycle': str(cycle.pk)}).json()['data']
        flagged = {row['component']: row['difference'] for row in report['rows'] if row['flagged']}
        self.assertEqual(flagged, {'SPECIAL': '200', 'GROSS': '200', 'NET PAY': '200'})
        self.assertEqual(report['summary']['employees_with_differences'], 1)
        csv = self.api.get(f'{API}/shadow/compare/', {'cycle': str(cycle.pk), 'export': 'csv'})
        self.assertIn('FX200,SPECIAL,8800.00,9000.00,200.00,YES', csv.content.decode().replace('\r', ''))

    def test_tolerance_hides_small_differences(self):
        rows = compare_amounts('FX9', {'basic': D('100.00')}, {'BASIC': D('100.80')}, {'basic': 'BASIC'}, D('1.00'))
        self.assertFalse(rows[0]['flagged'])
        rows = compare_amounts('FX9', {'basic': D('100.00')}, {'BASIC': D('101.50')}, {'basic': 'BASIC'}, D('1.00'))
        self.assertTrue(rows[0]['flagged'])


class CtcConversionTests(_Base):
    def test_drafts_with_a_review_report_and_nothing_submitted(self):
        other = make_user('slipapi-ctc@test.com', employee_id='FX201', date_of_joining=date(2025, 1, 1))
        EmployeeSalaryConfig.objects.create(employee=other, annual_ctc=D('480000'), effective_from=date(2026, 1, 1))
        response = self.api.post(f'{API}/ctc-conversion/', {'structure': str(self.structure.pk)}, format='json')
        self.assertEqual(response.status_code, 200, response.content)
        report = response.json()['data']
        entry = next(item for item in report['employees'] if item['employee_code'] == 'FX201')
        self.assertEqual((entry['base'], entry['error']), ('40000', ''))
        self.assertTrue(any(row['component'] == 'BASIC' for row in entry['rows']))
        assignment = EmployeeCompensation.objects.get(pk=entry['assignment_id'])
        self.assertEqual((assignment.status, assignment.reason), ('draft', 'ctc_conversion'))
        again = self.api.post(f'{API}/ctc-conversion/', {'structure': str(self.structure.pk)}, format='json').json()['data']
        self.assertIn('FX201', [item['employee_code'] for item in again['skipped']])   # not converted twice
        self.assertFalse(SalarySlip.objects.exists())


class ComponentMapTests(_Base):
    def test_a_blank_mapping_switches_that_column_off(self):
        from apps.payroll.services_shadow_compare import component_map
        settings = PayrollSettings.objects.first()
        settings.shadow_component_map = {'basic': 'MY_BASIC', 'esi_employee': ''}
        settings.save()
        mapping = component_map()
        self.assertEqual(mapping['basic'], 'MY_BASIC')
        self.assertNotIn('esi_employee', mapping)
        rows = compare_amounts('FX9', {'esi_employee': D('5')}, {}, {'esi_employee': ''}, D('1'))
        self.assertEqual(rows, [])
