"""
Payslip enhancements: display settings (UAN/ESIC hidden / masked / full,
server-side), saved payslip copies (layout, itemised adjustments, employee
and company details), payslip layouts per company/branch, the payroll stamp,
audit entries for payroll configuration, employee statutory eligibility
(PF / ESI / PT opt-out, default = unchanged results), drafts hidden from
employees, and the salary structure / structure assignment imports.
"""
from __future__ import annotations

import datetime
import io
import json
from decimal import Decimal
from unittest import mock

from django.core.files.storage import InMemoryStorage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from PIL import Image
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import AuditLog, EmployeeProfile
from apps.payroll.models import (
    EmployeePayslip, EmployeeSalaryConfig, PayrollAdjustment, PayrollSettings, SalaryComponent, SalaryStructure,
)
from apps.payroll.serializers import mask_statutory_number
from apps.payroll.tests_salary_components import _login, SalaryFixtureMixin
from apps.payroll.views.cycles import process_payroll_cycle

D = Decimal
UAN, ESIC = '123456789012', '9876543210'


def _csv(name, header, *rows):
    body = '\n'.join([header, *rows]) + '\n'
    return SimpleUploadedFile(name, body.encode(), content_type='text/csv')


def _png():
    buf = io.BytesIO()
    Image.new('RGB', (4, 4), 'red').save(buf, format='PNG')
    return SimpleUploadedFile('stamp.png', buf.getvalue(), content_type='image/png')


class Fixture(SalaryFixtureMixin, TestCase):
    def setUp(self):
        self.make_fixtures()
        EmployeeProfile.objects.update_or_create(user=self.emp_a, defaults={'uan_number': UAN, 'esi_number': ESIC})
        own = make_role('pse_own', permission_codenames=['payroll.view_own'])
        self.emp_a.role = own
        self.emp_a.save(update_fields=['role'])

    def client_for(self, user):
        c = APIClient()
        _login(c, user.email)
        return c

    def processed(self, ctc='600000', **assign_extra):
        self.assertEqual(self.assign(self.emp_a, ctc=ctc, **assign_extra).status_code, 201)
        jan = self.cycle(1)
        process_payroll_cycle(jan)
        return jan, self.payslip(jan, self.emp_a)

    def detail(self, payslip, client=None):
        return (client or self.api).get(reverse('payslip-detail', kwargs={'pk': payslip.pk}))


class MaskingTests(Fixture):
    def test_mask_helper(self):
        self.assertEqual(mask_statutory_number(UAN, True, True), '********9012')
        self.assertEqual(mask_statutory_number(UAN, True, False), UAN)
        self.assertIsNone(mask_statutory_number(UAN, False, True))
        self.assertIsNone(mask_statutory_number('', True, True))

    def test_default_is_masked_and_full_number_never_sent(self):
        _, slip = self.processed()
        resp = self.detail(slip)
        self.assertEqual(resp.data['data']['uan_display'], '********9012')
        self.assertEqual(resp.data['data']['esic_display'], '******3210')
        body = json.dumps(resp.data, default=str)
        self.assertNotIn(UAN, body)
        self.assertNotIn(ESIC, body)

    def test_full_and_hidden(self):
        _, slip = self.processed()
        PayrollSettings.objects.update_or_create(defaults={'mask_uan': False, 'show_esic': False})
        data = self.detail(slip).data['data']
        self.assertEqual(data['uan_display'], UAN)
        self.assertIsNone(data['esic_display'])
        self.assertNotIn(ESIC, json.dumps(data, default=str))


class SnapshotTests(Fixture):
    def test_processing_saves_copies_amounts_unchanged(self):
        PayrollAdjustment.objects.create(employee=self.emp_a, month=datetime.date(2026, 1, 1), type='deduction',
                                         label='Shoes', amount=D('150'), created_by=self.hr)
        PayrollAdjustment.objects.create(employee=self.emp_a, month=datetime.date(2026, 1, 1), type='arrear',
                                         label='Arrear', amount=D('500'), created_by=self.hr)
        self.branch_config.payslip_template = 'wage_slip'
        self.branch_config.principal_employer_name = 'Client Site Ltd'
        self.branch_config.save()
        _, slip = self.processed()
        # Same net as before; Gross Earnings now includes the arrear (35000 + 500; PF 1800, PT 200, LWF 10).
        self.assertEqual((slip.gross_earnings, slip.adjustments_earning, slip.adjustments_deduction),
                         (D('35500.00'), D('500.00'), D('150.00')))
        self.assertEqual(slip.net_pay, slip.gross_earnings - slip.total_deductions)
        self.assertEqual(slip.net_pay, D('35000') + D('500') - (D('1800') + D('200') + D('10') + D('150')))
        self.assertEqual(slip.template, 'wage_slip')
        self.assertEqual({(i['label'], i['type'], i['amount']) for i in slip.adjustment_items},
                         {('Shoes', 'deduction', '150.00'), ('Arrear', 'arrear', '500.00')})
        self.assertEqual(slip.identity_snapshot['principal_employer_name'], 'Client Site Ltd')

    def test_issued_payslip_keeps_original_details(self):
        _, slip = self.processed()
        self.emp_a.full_name, self.emp_a.designation = 'Renamed Person', 'New Role'
        self.emp_a.save(update_fields=['full_name', 'designation'])
        data = self.detail(slip).data['data']
        self.assertEqual(data['employee_name'], 'Emp A')
        self.assertEqual(data['designation'], '')

    def test_old_payslip_falls_back_to_live_and_standard(self):
        _, slip = self.processed()
        EmployeePayslip.objects.filter(pk=slip.pk).update(identity_snapshot={}, template='')
        data = self.detail(slip).data['data']
        self.assertEqual((data['employee_name'], data['payslip_template']), ('Emp A', 'standard'))

    def test_company_template_used_without_branch_override(self):
        PayrollSettings.objects.update_or_create(defaults={'payslip_template': 'wage_slip'})
        _, slip = self.processed()
        self.assertEqual(slip.template, 'wage_slip')


class TabularLayoutTests(Fixture):
    """Tabular layout: PAN in full and Date of Joining only on this layout, the contact
    line from Payslip settings (phone falls back to the company phone), totals that
    reconcile to the amount paid, and a PDF in the same layout."""
    PAN = 'ABCDE1234F'
    ACCOUNT = '123456784529'

    def setUp(self):
        super().setUp()
        profile = EmployeeProfile.objects.get(user=self.emp_a)
        profile.pan_number, profile.account_number, profile.bank_name = self.PAN, self.ACCOUNT, 'Sample Bank'
        profile.save()
        self.emp_a.date_of_joining = datetime.date(2026, 2, 2)
        self.emp_a.save(update_fields=['date_of_joining'])

    def test_other_layouts_do_not_send_pan(self):
        _, slip = self.processed()
        data = self.detail(slip).data['data']
        self.assertEqual((data['pan_number'], data['date_of_joining'], data['payslip_contact']), (None, None, None))
        self.assertIsNone(data['account_number_display'])
        self.assertIsNone(data['bank_name'])
        self.assertNotIn(self.PAN, json.dumps(data, default=str))

    def test_pan_doj_and_contact_on_tabular(self):
        PayrollSettings.objects.update_or_create(defaults={
            'payslip_template': 'tabular', 'payslip_contact_email': 'payroll@example.com', 'payslip_contact_phone': ''})
        _, slip = self.processed()
        self.assertEqual(slip.template, 'tabular')
        self.assertEqual(slip.identity_snapshot['date_of_joining'], '2026-02-02')
        data = self.detail(slip).data['data']
        self.assertEqual((data['payslip_template'], data['pan_number'], data['date_of_joining']),
                         ('tabular', self.PAN, '2026-02-02'))
        # Bank account number: masked to the last 4 digits; the full number is never sent.
        self.assertEqual(data['account_number_display'], '********4529')
        self.assertEqual(data['bank_name'], 'Sample Bank')
        self.assertNotIn(self.ACCOUNT, json.dumps(data, default=str))
        from apps.accounts.models import Company
        company_phone = getattr(Company.objects.first(), 'official_phone', '') or ''
        self.assertEqual(data['payslip_contact'], {'email': 'payroll@example.com', 'phone': company_phone})
        PayrollSettings.objects.update(payslip_contact_phone='+91 90000 00000')
        self.assertEqual(self.detail(slip).data['data']['payslip_contact']['phone'], '+91 90000 00000')
        # The employee sees the same on their own payslip once it is sent.
        EmployeePayslip.objects.filter(pk=slip.pk).update(status=EmployeePayslip.STATUS_SENT)
        own = self.detail(slip, self.client_for(self.emp_a)).data['data']
        self.assertEqual(own['pan_number'], self.PAN)

    def test_tabular_totals_reconcile_with_pa_and_pdf_builds(self):
        from apps.payroll.serializers import EmployeePayslipSerializer
        from apps.payroll.views.ecr import _tabular_model, build_payslip_pdf
        PayrollSettings.objects.update_or_create(defaults={'payslip_template': 'tabular'})
        _, slip = self.processed()
        model = _tabular_model(EmployeePayslipSerializer(slip).data)
        t = model['totals']
        self.assertEqual(t['net'], float(slip.net_pay))
        self.assertAlmostEqual(t['earnings'] - t['deductions'], t['net'], places=2)
        self.assertEqual([d[0] for d in model['deductions']][:2], ['Professional Tax', 'Provident Fund'])
        self.assertIn(('Advance', 0.0), model['deductions'])            # always shown, 0 when none
        self.assertIn(('ESIC', 0.0), model['deductions'])               # always shown, 0 when not deducted
        self.assertIn(('Other Allowance', 0.0, 0), model['earnings'])   # always shown, 0 in Actual and Amount
        # Actual column: full-month amounts (35000 monthly; no LOP, so Actual = Amount here)
        self.assertEqual(t['actual'], 35000)
        self.assertEqual([(e[1], e[2]) for e in model['earnings'][:2]], [(20000.0, 20000), (10000.0, 10000)])

        # Performance Allowance withheld: shown as a deduction, Net Pay = the amount paid.
        EmployeePayslip.objects.filter(pk=slip.pk).update(pa_withheld=D('1000'), final_payable=slip.net_pay - D('1000'))
        slip.refresh_from_db()
        model = _tabular_model(EmployeePayslipSerializer(slip).data)
        t = model['totals']
        self.assertEqual(model['deductions'][-1], ('Performance Allowance (Withheld)', 1000.0))
        self.assertEqual(t['net'], float(slip.net_pay - D('1000')))
        self.assertAlmostEqual(t['earnings'] - t['deductions'], t['net'], places=2)
        self.assertTrue(build_payslip_pdf(slip).startswith(b'%PDF'))

    def test_advance_deduction_listed_once_and_net_in_words(self):
        from apps.payroll.serializers import EmployeePayslipSerializer
        from apps.payroll.views.ecr import _tabular_model, amount_in_words, build_payslip_pdf
        PayrollAdjustment.objects.create(employee=self.emp_a, month=datetime.date(2026, 1, 1), type='deduction',
                                         label='Salary Advance', amount=D('2000'), created_by=self.hr)
        PayrollSettings.objects.update_or_create(defaults={'payslip_template': 'tabular'})
        _, slip = self.processed()
        model = _tabular_model(EmployeePayslipSerializer(slip).data)
        self.assertEqual([d for d in model['deductions'] if 'advance' in d[0].lower()], [('Salary Advance', 2000.0)])
        t = model['totals']
        self.assertAlmostEqual(t['earnings'] - t['deductions'], t['net'], places=2)
        self.assertTrue(build_payslip_pdf(slip).startswith(b'%PDF'))
        self.assertEqual(amount_in_words(14181), 'Rupees Fourteen Thousand One Hundred Eighty One Only')
        self.assertEqual(amount_in_words('1234567.50'),
                         'Rupees Twelve Lakh Thirty Four Thousand Five Hundred Sixty Seven and Fifty Paise Only')
        self.assertEqual(amount_in_words(10000000), 'Rupees One Crore Only')

    def test_bonus_label_and_other_allowance_not_duplicated(self):
        from apps.payroll.views.ecr import _tabular_model
        slip = {'basic': '20000', 'hra': '10000', 'special_allowance': '0', 'other_earnings': {'Other Allowance': 2000},
                'bonus': '1100', 'reimbursements': '0', 'lop_deduction': '0', 'pf_employee': '1800',
                'pt_deduction': '200', 'esi_employee': '0', 'lwf_employee': '0', 'total_deductions': '2000',
                'net_pay': '31100', 'amount_payable': '31100', 'gross_earnings': '33100'}
        model = _tabular_model(slip)
        self.assertEqual([e for e in model['earnings'] if 'other allowance' in e[0].lower()], [('Other Allowance', 2000, 2000)])
        self.assertEqual(model['earnings'][-1], ('Bonus 8.33%', 1100.0, None))
        self.assertAlmostEqual(model['totals']['earnings'] - model['totals']['deductions'], model['totals']['net'], places=2)

    def test_contact_settings_saved_and_validated(self):
        url = reverse('payroll-settings')
        resp = self.api.put(url, {'payslip_template': 'tabular', 'payslip_contact_email': 'hr@example.com',
                                  'payslip_contact_phone': '+91 63500 00000'}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual((resp.data['data']['payslip_contact_email'], resp.data['data']['payslip_contact_phone']),
                         ('hr@example.com', '+91 63500 00000'))
        self.assertEqual(self.api.put(url, {'payslip_contact_email': 'not-an-email'}, format='json').status_code, 400)


class EmployeeVisibilityTests(Fixture):
    def test_drafts_hidden_from_employee(self):
        _, slip = self.processed()                               # processing leaves drafts
        emp = self.client_for(self.emp_a)
        self.assertEqual(emp.get(reverse('my-payslips')).data['data']['count'], 0)
        self.assertEqual(self.detail(slip, emp).status_code, 404)
        EmployeePayslip.objects.filter(pk=slip.pk).update(status='sent')
        self.assertEqual(emp.get(reverse('my-payslips')).data['data']['count'], 1)
        self.assertEqual(self.detail(slip, emp).status_code, 200)

    def test_own_payslip_needs_view_own(self):
        _, slip = self.processed()
        EmployeePayslip.objects.filter(pk=slip.pk).update(status='sent')
        self.emp_a.role = make_role('pse_noperm')
        self.emp_a.save(update_fields=['role'])
        self.assertEqual(self.detail(slip, self.client_for(self.emp_a)).status_code, 403)

    def test_other_employees_payslip_forbidden(self):
        _, slip = self.processed()
        EmployeePayslip.objects.filter(pk=slip.pk).update(status='sent')
        self.emp_b.role = self.emp_a.role
        self.emp_b.save(update_fields=['role'])
        self.assertEqual(self.detail(slip, self.client_for(self.emp_b)).status_code, 403)


class SettingsAndAuditTests(Fixture):
    def test_settings_fields_and_audit(self):
        url = reverse('payroll-settings')
        data = self.api.get(url).data['data']
        self.assertEqual((data['payslip_template'], data['mask_uan'], data['show_esic']), ('standard', True, True))
        resp = self.api.put(url, {'payslip_template': 'wage_slip', 'fixed_deduction_rows': [' Food ', 'Shoes']},
                            format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(resp.data['data']['fixed_deduction_rows'], ['Food', 'Shoes'])
        log = AuditLog.objects.filter(action='payroll_settings_updated').latest('created_at')
        self.assertEqual(log.changes['payslip_template'], {'from': 'standard', 'to': 'wage_slip'})

    def test_fixed_rows_validation(self):
        url = reverse('payroll-settings')
        self.assertEqual(self.api.put(url, {'fixed_deduction_rows': ['Food', 'food']}, format='json').status_code, 400)
        self.assertEqual(self.api.put(url, {'fixed_deduction_rows': ['x' * 41]}, format='json').status_code, 400)

    def test_settings_need_payroll_edit(self):
        viewer = make_user('pse.viewer@test.com', role=make_role('pse_view', permission_codenames=['payroll.view']),
                           full_name='Viewer')
        resp = self.client_for(viewer).put(reverse('payroll-settings'), {'show_uan': False}, format='json')
        self.assertEqual(resp.status_code, 403)

    def test_branch_config_audit_and_client_name(self):
        url = reverse('branch-config-detail', kwargs={'pk': self.branch_config.pk})
        resp = self.api.put(url, {'principal_employer_name': '  Client  Site ', 'payslip_template': 'wage_slip'},
                            format='json')
        self.assertEqual(resp.data['data']['principal_employer_name'], 'Client Site')
        log = AuditLog.objects.filter(action='payroll_branch_config_updated').latest('created_at')
        self.assertEqual(log.changes['payslip_template'], {'from': '', 'to': 'wage_slip'})

    def test_stamp_upload_validated_and_audited(self):
        storage = InMemoryStorage()
        with mock.patch.object(PayrollSettings._meta.get_field('payslip_stamp'), 'storage', storage):
            url = reverse('payroll-settings-stamp')
            bad = SimpleUploadedFile('x.png', b'not an image', content_type='image/png')
            self.assertEqual(self.api.post(url, {'stamp': bad}, format='multipart').status_code, 400)
            resp = self.api.post(url, {'stamp': _png()}, format='multipart')
            self.assertEqual(resp.status_code, 200, resp.data)
            self.assertTrue(PayrollSettings.objects.first().payslip_stamp)
            self.assertTrue(AuditLog.objects.filter(action='payroll_stamp_updated').exists())
            self.assertEqual(self.api.delete(url).status_code, 200)
            self.assertFalse(PayrollSettings.objects.first().payslip_stamp)


class EligibilityTests(Fixture):
    """Only an explicit False switches a deduction off; None = unchanged."""

    def test_default_unchanged(self):
        _, slip = self.processed(ctc='240000')                   # 17000 gross: PF, ESI and PT apply
        self.assertEqual((slip.pf_employee, slip.esi_employee, slip.pt_deduction),
                         (D('960.00'), D('127.50'), D('200.00')))

    def test_opt_outs(self):
        _, slip = self.processed(ctc='240000', pf_eligible=False, esi_eligible=False, pt_applicable=False)
        self.assertEqual((slip.pf_employee, slip.pf_employer, slip.esi_employee, slip.esi_employer, slip.pt_deduction),
                         (D('0.00'),) * 5)
        self.assertEqual(slip.lwf_employee, D('10.00'))           # LWF has no employee flag

    def test_true_cannot_force_policy(self):
        self.branch_config.pf_applicable = False
        self.branch_config.save()
        _, slip = self.processed(ctc='240000', pf_eligible=True)
        self.assertEqual(slip.pf_employee, D('0.00'))

    def test_flags_carry_to_new_revision_and_edits_audited(self):
        self.assertEqual(self.assign(self.emp_a, pf_eligible=False).status_code, 201)
        self.assertEqual(self.assign(self.emp_a, ctc='700000', effective='2026-02-01').status_code, 201)
        current = EmployeeSalaryConfig.objects.get(employee=self.emp_a, is_active=True)
        self.assertIs(current.pf_eligible, False)
        url = reverse('employee-salary-detail', kwargs={'pk': current.pk})
        self.assertEqual(self.api.put(url, {'pf_eligible': None}, format='json').status_code, 200)
        log = AuditLog.objects.get(action='payroll_eligibility_updated')
        self.assertEqual(log.changes['pf_eligible'], {'from': False, 'to': None})
        old = EmployeeSalaryConfig.objects.get(employee=self.emp_a, is_active=False)
        resp = self.api.put(reverse('employee-salary-detail', kwargs={'pk': old.pk}), {'esi_eligible': False},
                            format='json')
        self.assertEqual(resp.status_code, 400)


STRUCT_HEADER = 'Structure Name,Description,Component,Type,Calculation,Value,Role,Taxable,Order'


class StructureImportTests(Fixture):
    url = 'salary-structure-import'

    def send(self, upload, dry_run=True, update=False, client=None):
        data = {'file': upload}
        if dry_run:
            data['dry_run'] = 'true'
        if update:
            data['update_existing'] = 'true'
        return (client or self.api).post(reverse(self.url), data, format='multipart')

    def test_preview_then_create(self):
        rows = ('Site,Site staff,Basic,earning,fixed,13325,basic,yes,1',
                'Site,,HRA,allowance,percentage_of_basic,10,,yes,2',
                'Site,,Uniform,deduction,fixed,100,other,no,3')
        preview = self.send(_csv('s.csv', STRUCT_HEADER, *rows))
        self.assertEqual(preview.status_code, 200, preview.data)
        self.assertEqual(preview.data['data']['summary']['create'], 1)
        self.assertFalse(SalaryStructure.objects.filter(name='Site').exists())
        done = self.send(_csv('s.csv', STRUCT_HEADER, *rows), dry_run=False)
        self.assertEqual(done.data['data']['summary']['created'], 1)
        site = SalaryStructure.objects.get(name='Site')
        comps = {c.name: c for c in site.components.all()}
        self.assertEqual(comps['HRA'].role, 'hra')                  # blank role -> by name
        self.assertFalse(comps['Uniform'].is_taxable)
        self.assertTrue(AuditLog.objects.filter(action='salary_structure_imported', object_id=str(site.pk)).exists())

    def test_validation_errors_block_import(self):
        rows = ('Bad,,Basic,salary,fixed,100,basic,yes,1',          # bad type
                'NoBasic,,HRA,allowance,fixed,100,hra,yes,1',
                'Over,,Basic,earning,percentage_of_ctc,80,basic,yes,1',
                'Over,,Special,allowance,percentage_of_ctc,30,special_allowance,yes,2',
                'Dup,,Basic,earning,fixed,100,basic,yes,1',
                'Dup,,basic,earning,fixed,100,other,yes,2')
        plan = {p['name']: p for p in self.send(_csv('s.csv', STRUCT_HEADER, *rows)).data['data']['structures']}
        self.assertTrue(all(p['status'] == 'error' for p in plan.values()))
        self.assertIn('Type must be', plan['Bad']['errors'][0])
        self.assertIn('exactly one Basic', ' '.join(plan['NoBasic']['errors']))
        self.assertIn('more than 100%', ' '.join(plan['Over']['errors']))
        self.assertIn('more than once', ' '.join(plan['Dup']['errors']))
        resp = self.send(_csv('s.csv', STRUCT_HEADER, *rows), dry_run=False)
        self.assertEqual(resp.status_code, 400)
        self.assertFalse(SalaryStructure.objects.filter(name__in=['Bad', 'NoBasic', 'Over', 'Dup']).exists())

    def test_existing_name_needs_explicit_update(self):
        rows = ('Standard,,Basic,earning,percentage_of_ctc,45,basic,yes,1',
                'Standard,,Conveyance,allowance,fixed,1600,other,yes,2')
        plan = self.send(_csv('s.csv', STRUCT_HEADER, *rows)).data['data']['structures'][0]
        self.assertIn('already exists', plan['errors'][0])
        plan = self.send(_csv('s.csv', STRUCT_HEADER, *rows), update=True).data['data']['structures'][0]
        self.assertEqual(plan['status'], 'update')
        self.assertEqual(plan['changes'], {'added': ['Conveyance'], 'removed': ['HRA', 'Special Allowance'],
                                           'changed': ['Basic']})
        self.send(_csv('s.csv', STRUCT_HEADER, *rows), dry_run=False, update=True)
        active = set(self.standard.components.filter(is_active=True).values_list('name', flat=True))
        self.assertEqual(active, {'Basic', 'Conveyance'})
        self.basic.refresh_from_db()
        self.assertEqual(self.basic.value, D('45'))

    def test_update_never_touches_existing_revisions(self):
        self.assign(self.emp_a)
        cfg = EmployeeSalaryConfig.objects.get(employee=self.emp_a, is_active=True)
        before = list(cfg.components.values_list('name', 'value'))
        rows = ('Standard,,Basic,earning,percentage_of_ctc,45,basic,yes,1',)
        self.send(_csv('s.csv', STRUCT_HEADER, *rows), dry_run=False, update=True)
        self.assertEqual(list(cfg.components.values_list('name', 'value')), before)

    def test_permissions_and_file_checks(self):
        viewer = make_user('pse.v2@test.com', role=make_role('pse_v2', permission_codenames=['payroll.view']),
                           full_name='V2')
        rows = ('Site,,Basic,earning,fixed,100,basic,yes,1',)
        self.assertEqual(self.send(_csv('s.csv', STRUCT_HEADER, *rows), client=self.client_for(viewer)).status_code, 403)
        creator = make_user('pse.c@test.com', role=make_role('pse_c', permission_codenames=['payroll.create']),
                            full_name='Creator')
        self.assertEqual(self.send(_csv('s.csv', STRUCT_HEADER, *rows), update=True,
                                   client=self.client_for(creator)).status_code, 403)
        self.assertEqual(self.send(_csv('s.csv', 'Structure Name,Component')).status_code, 400)
        self.assertEqual(self.send(SimpleUploadedFile('s.txt', b'x')).status_code, 400)

    def test_samples(self):
        for fmt in ('csv', 'xlsx'):
            resp = self.api.get(reverse('salary-structure-import-sample'), {'format': fmt})
            self.assertEqual(resp.status_code, 200)
        sample = self.api.get(reverse('salary-structure-import-sample'), {'format': 'csv'}).content
        resp = self.send(SimpleUploadedFile('sample.csv', sample, content_type='text/csv'))
        self.assertEqual(resp.data['data']['summary']['error'], 0, resp.data)


ASSIGN_HEADER = 'Employee ID,Structure Name,Effective From'


class AssignImportTests(Fixture):
    def setUp(self):
        super().setUp()
        self.site = SalaryStructure.objects.create(name='Site')
        SalaryComponent.objects.create(structure=self.site, name='Basic', component_type='earning',
                                       calculation_type='percentage_of_ctc', value=D('60'), role='basic', order=1)

    def send(self, upload, dry_run=True):
        data = {'file': upload}
        if dry_run:
            data['dry_run'] = 'true'
        return self.api.post(reverse('salary-structure-assign-import'), data, format='multipart')

    def test_preview_then_new_revision(self):
        self.assign(self.emp_a, pf_eligible=False)
        rows = ('SCA,site,2026-02-01', 'SCB,Site,2026-02-01', 'NOPE,Site,2026-02-01', 'SCA,Site,2026-03-01')
        plan = self.send(_csv('a.csv', ASSIGN_HEADER, *rows)).data['data']['rows']
        self.assertEqual([p['status'] for p in plan], ['error', 'error', 'error', 'error'])  # SCA duplicated
        rows = ('SCA,site,01/02/2026', 'SCB,Site,2026-02-01', 'NOPE,Site,2026-02-01')
        plan = {p['employee_id']: p for p in self.send(_csv('a.csv', ASSIGN_HEADER, *rows)).data['data']['rows']}
        self.assertEqual(plan['SCA']['status'], 'update')
        self.assertIn('No current salary', plan['SCB']['message'])
        self.assertEqual(plan['NOPE']['message'], 'Employee not found.')
        self.assertEqual(EmployeeSalaryConfig.objects.filter(employee=self.emp_a).count(), 1)

        done = self.send(_csv('a.csv', ASSIGN_HEADER, *rows), dry_run=False)
        self.assertEqual(done.data['data']['summary']['updated'], 1)
        current = EmployeeSalaryConfig.objects.get(employee=self.emp_a, is_active=True)
        self.assertEqual((current.salary_structure, current.annual_ctc, current.effective_from),
                         (self.site, D('600000.00'), datetime.date(2026, 2, 1)))
        self.assertEqual(list(current.components.values_list('name', flat=True)), ['Basic'])
        self.assertIs(current.pf_eligible, False)                  # carried over
        self.assertTrue(AuditLog.objects.filter(action='salary_structure_assignment_import').exists())

    def test_branch_scope(self):
        branch_hr = make_user('pse.bhr@test.com', role=make_role('pse_bhr', permission_codenames=[
            'payroll.view', 'payroll.edit']), full_name='Branch HR', branch='Elsewhere')
        self.assign(self.emp_a)
        c = APIClient()
        _login(c, branch_hr.email)
        resp = c.post(reverse('salary-structure-assign-import'),
                      {'file': _csv('a.csv', ASSIGN_HEADER, 'SCA,Site,2026-02-01'), 'dry_run': 'true'},
                      format='multipart')
        self.assertEqual(resp.data['data']['rows'][0]['message'], 'Employee not found.')


def _story_text(flowables) -> str:
    """All text a PDF story prints (paragraphs, including inside tables)."""
    out = []

    def walk(item):
        if isinstance(item, (list, tuple)):
            for x in item:
                walk(x)
        elif hasattr(item, '_cellvalues'):
            walk(item._cellvalues)
        elif hasattr(item, 'text'):
            out.append(str(item.text))
        elif isinstance(item, str):
            out.append(item)
    walk(flowables)
    return '\n'.join(out)


class PayslipComponentTests(Fixture):
    """Payslip components switched off (company default, branch override): kept out of the
    screen data and the PDFs of all three layouts, live for drafts; amounts and totals never
    change, non-zero amounts are always printed, and a published payslip's stored PDF stays
    as issued. Branch Admins may change them only for their own branch."""
    PAN = 'ABCDE1234F'
    ACCOUNT = '123456784529'

    def setUp(self):
        super().setUp()
        profile = EmployeeProfile.objects.get(user=self.emp_a)
        profile.pan_number, profile.account_number, profile.bank_name = self.PAN, self.ACCOUNT, 'Sample Bank'
        profile.save()
        self.emp_a.date_of_joining = datetime.date(2026, 2, 2)
        self.emp_a.save(update_fields=['date_of_joining'])
        from apps.branch.models import Branch
        from apps.payroll.models import BranchPayrollConfig
        self.other_branch = Branch.objects.create(branch_code='PCOB', branch_name='OtherBranch',
                                                  status=Branch.STATUS_ACTIVE, state=self.state, city=self.branch.city)
        self.other_config = BranchPayrollConfig.objects.create(branch=self.other_branch)
        ba_role = make_role('pse_branch_admin', permission_codenames=[
            'payroll.view', 'payroll.edit', 'payroll.create', 'settings.edit'])
        ba_role.can_manage_branch = True
        ba_role.save(update_fields=['can_manage_branch'])
        self.badmin = make_user('pse.ba@test.com', role=ba_role, employee_id='PSBA', full_name='Branch Admin',
                                branch=self.branch.branch_name)

    def tabular(self):
        PayrollSettings.objects.update_or_create(defaults={
            'payslip_template': 'tabular', 'payslip_contact_email': 'payroll@example.com'})
        return self.processed()

    def set_company(self, hidden):
        PayrollSettings.objects.update_or_create(defaults={'payslip_hidden': hidden})

    def test_catalog_and_validation(self):
        from apps.payroll.models import PAYSLIP_COMPONENT_KEYS
        url = reverse('payroll-settings')
        data = self.api.get(url).data['data']
        self.assertEqual([c['key'] for c in data['payslip_component_catalog']], PAYSLIP_COMPONENT_KEYS)
        self.assertEqual(data['payslip_hidden'], [])
        resp = self.api.put(url, {'payslip_hidden': ['uan', 'pan', 'uan']}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(resp.data['data']['payslip_hidden'], ['pan', 'uan'])          # catalogue order, once each
        self.assertEqual(self.api.put(url, {'payslip_hidden': ['salary']}, format='json').status_code, 400)
        self.assertEqual(self.api.put(url, {'payslip_hidden': None}, format='json').status_code, 400)
        detail = reverse('branch-config-detail', kwargs={'pk': self.branch_config.pk})
        self.assertEqual(self.api.put(detail, {'payslip_hidden': 'pan'}, format='json').status_code, 400)
        resp = self.api.put(detail, {'payslip_hidden': None}, format='json')            # = company setting
        self.assertEqual((resp.status_code, resp.data['data']['payslip_hidden']), (200, None))

    def test_company_default_branch_override_live_and_amounts_unchanged(self):
        _, slip = self.tabular()
        before = (slip.gross_earnings, slip.total_deductions, slip.net_pay, slip.final_payable)
        self.set_company(['pan', 'bank_account', 'date_of_joining', 'contact_line', 'uan', 'esic_number'])
        data = self.detail(slip).data['data']
        self.assertEqual(set(data['payslip_hidden']),
                         {'pan', 'bank_account', 'date_of_joining', 'contact_line', 'uan', 'esic_number'})
        for key in ('pan_number', 'account_number_display', 'bank_name', 'date_of_joining', 'payslip_contact',
                    'uan_display', 'esic_display'):
            self.assertIsNone(data[key], key)
        body = json.dumps(data, default=str)
        for secret in (self.PAN, '4529', '9012', '3210'):
            self.assertNotIn(secret, body)                       # hidden numbers never reach the browser
        # The branch's own list replaces the company default (here: nothing hidden) ...
        self.branch_config.payslip_hidden = []
        self.branch_config.save(update_fields=['payslip_hidden'])
        data = self.detail(slip).data['data']
        self.assertEqual((data['payslip_hidden'], data['pan_number']), ([], self.PAN))
        # ... also for a branch payroll run (matched by the run's branch) ...
        from apps.payroll.models import PayrollCycle
        PayrollCycle.objects.filter(pk=slip.cycle_id).update(branch=self.branch)
        self.branch_config.payslip_hidden = ['designation']
        self.branch_config.save(update_fields=['payslip_hidden'])
        self.assertEqual(self.detail(slip).data['data']['payslip_hidden'], ['designation'])
        # ... and None goes back to the company default.
        self.branch_config.payslip_hidden = None
        self.branch_config.save(update_fields=['payslip_hidden'])
        self.assertIn('pan', self.detail(slip).data['data']['payslip_hidden'])
        slip.refresh_from_db()
        self.assertEqual((slip.gross_earnings, slip.total_deductions, slip.net_pay, slip.final_payable), before)

    def test_zero_rows_hidden_non_zero_always_printed(self):
        from apps.payroll.views.ecr import _tabular_model
        from apps.payroll.serializers import EmployeePayslipSerializer
        PayrollSettings.objects.update_or_create(defaults={'fixed_deduction_rows': ['Food', 'Shoes']})
        _, slip = self.tabular()
        self.set_company(['pf_row', 'esi_row', 'pt_row', 'lwf_row', 'advance_row', 'other_allowance_row',
                          'fixed_deduction_rows'])
        data = EmployeePayslipSerializer(slip).data
        self.assertEqual(data['fixed_deduction_rows'], [])
        model = _tabular_model(data)
        labels = [d[0] for d in model['deductions']]
        # PF 1800, PT 200 and LWF 10 have amounts, so they stay; ESIC and Advance are 0, so they go.
        self.assertEqual(labels, ['Professional Tax', 'Provident Fund', 'LWF'])
        self.assertFalse(any('other allowance' in e[0].lower() for e in model['earnings']))
        t = model['totals']
        self.assertEqual(t['net'], float(slip.net_pay))
        self.assertAlmostEqual(t['earnings'] - t['deductions'], t['net'], places=2)

    def test_all_three_layouts_leave_hidden_components_out_of_the_pdf(self):
        from apps.payroll.models import PAYSLIP_COMPONENT_KEYS, PayrollCycle
        from apps.payroll.serializers import EmployeePayslipSerializer
        from apps.payroll.views.ecr import (_standard_story, _tabular_story, _wage_slip_story, build_payslip_pdf)
        self.branch_config.principal_employer_name = 'Client Site Ltd'
        self.branch_config.save()
        PayrollSettings.objects.update_or_create(defaults={'payslip_contact_email': 'payroll@example.com'})
        _, slip = self.processed()
        header = {'company_name': 'Acme Staffing', 'address': '1 Main Road', 'city': 'Hyderabad', 'cin': 'U12345'}
        builders = {'standard': lambda d: _standard_story(d, header, None),
                    'wage_slip': lambda d: _wage_slip_story(d, header, None),
                    'tabular': lambda d: _tabular_story(d, header, None)}
        shown = {'standard': ['1 Main Road', 'CIN', 'DEPARTMENT', 'BRANCH', 'Working Days', 'computer-generated'],
                 'wage_slip': ['Client Site Ltd', '1 Main Road', 'DEPARTMENT', 'MONTH DAYS', 'Authorized Signature',
                               'ESIC'],
                 'tabular': ['Head Office', 'payroll@example.com', 'Date Of Joining', 'PAN', 'Worked Days',
                             'Account No.', 'Bank Name', 'Sample Bank', 'In Words', 'Mode Of Payment', 'system generated', 'Advance',
                             'Other Allowance']}
        for layout, build in builders.items():
            with self.subTest(layout=layout):
                EmployeePayslip.objects.filter(pk=slip.pk).update(template=layout)
                slip.refresh_from_db()
                self.set_company([])
                full = _story_text(build(EmployeePayslipSerializer(slip).data))
                for text in shown[layout]:
                    self.assertIn(text, full)                     # printed by default
                self.set_company(PAYSLIP_COMPONENT_KEYS)          # everything that can be switched off
                data = EmployeePayslipSerializer(slip).data
                text = _story_text(build(data))
                for gone in shown[layout]:
                    self.assertNotIn(gone, text)
                # Always printed: the employee, the totals and Net Pay.
                for kept in ('Emp A', 'SCA'):
                    self.assertIn(kept, text)
                self.assertTrue(build_payslip_pdf(slip).startswith(b'%PDF'))
        self.assertTrue(PayrollCycle.objects.filter(pk=slip.cycle_id).exists())

    def test_published_pdf_is_never_rebuilt(self):
        from apps.payroll.views.ecr import build_payslip_pdf, ensure_payslip_pdf
        storage = InMemoryStorage()
        with mock.patch.object(EmployeePayslip._meta.get_field('payslip_pdf'), 'storage', storage):
            _, slip = self.tabular()
            EmployeePayslip.objects.filter(pk=slip.pk).update(status=EmployeePayslip.STATUS_SENT)
            slip.refresh_from_db()
            issued = ensure_payslip_pdf(slip)                     # stored when published
            self.set_company(['pan', 'net_pay_words', 'footer_note'])
            slip.refresh_from_db()
            self.assertEqual(ensure_payslip_pdf(slip), issued)    # the employee's copy is unchanged
            self.assertNotEqual(build_payslip_pdf(slip), issued)  # a draft would use the new setting

    def test_branch_admin_only_own_branch(self):
        ba = self.client_for(self.badmin)
        own = reverse('branch-config-detail', kwargs={'pk': self.branch_config.pk})
        other = reverse('branch-config-detail', kwargs={'pk': self.other_config.pk})
        settings_url = reverse('payroll-settings')
        resp = ba.put(own, {'payslip_hidden': ['pan']}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        resp = ba.put(other, {'payslip_hidden': ['pan']}, format='json')
        self.assertEqual(resp.status_code, 403)
        self.assertIn('own branch', resp.data['message'])
        self.other_config.refresh_from_db()
        self.assertIsNone(self.other_config.payslip_hidden)
        # The rest of Branch Config keeps its existing permissions; an unchanged list is fine.
        resp = ba.put(other, {'principal_employer_name': 'Client X', 'payslip_hidden': None}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        # Company default: System Admin / company-wide roles only; other payslip settings unchanged.
        self.assertEqual(ba.put(settings_url, {'payslip_hidden': ['pan']}, format='json').status_code, 403)
        self.assertEqual(ba.put(settings_url, {'payslip_hidden': []}, format='json').status_code, 200)
        self.assertEqual(ba.put(settings_url, {'payslip_contact_email': 'a@example.com'}, format='json').status_code, 200)
        self.assertEqual(PayrollSettings.objects.first().payslip_hidden, [])
        # Creating another branch's config with components: refused; without them: as before.
        from apps.branch.models import Branch
        third = Branch.objects.create(branch_code='PCTB', branch_name='ThirdBranch', status=Branch.STATUS_ACTIVE,
                                      state=self.state, city=self.branch.city)
        create = reverse('branch-config-list')
        self.assertEqual(ba.post(create, {'branch': str(third.pk), 'payslip_hidden': ['pan']},
                                 format='json').status_code, 403)
        self.assertEqual(ba.post(create, {'branch': str(third.pk)}, format='json').status_code, 201)
        # A company-wide role (HR here) may set any branch and the company default.
        self.assertEqual(self.api.put(other, {'payslip_hidden': ['uan']}, format='json').status_code, 200)
        self.assertEqual(self.api.put(settings_url, {'payslip_hidden': ['uan']}, format='json').status_code, 200)
