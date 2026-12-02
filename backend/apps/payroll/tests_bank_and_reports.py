"""Bank transfer file and payroll reports (shadow). Fictional people PE001..PE005 with fictional bank details; net pay 19,200 each (see tests_accounting)."""
from __future__ import annotations

import io
from datetime import date
from decimal import Decimal

from openpyxl import load_workbook
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import AuditLog, EmployeeProfile
from apps.attendance.models import AttendanceRecord
from apps.payroll.models_accounting import SlipBankFile, SlipBankTemplate
from apps.payroll.models_salary_slip import SalarySlip
from apps.payroll.services_payroll_entry_actions import submit_entry
from apps.payroll.services_slip_bank import BankFileError, download, generate, payable_rows, preview, validate_template
from apps.payroll.services_slip_reports import attendance_vs_payment, bank_remittance, component_summary, payroll_register, tax_deduction_summary
from apps.payroll.services_report_export import to_csv, to_xlsx
from apps.payroll.tests_accounting import AccountingBase

D = Decimal
ACCOUNT = '123456789012'


class BankBase(AccountingBase):
    def setUp(self):
        super().setUp()
        self.settings.accounting_enabled = False                              # bank files and reports do not need the journals
        self.settings.save()
        for index, person in enumerate(self.people, start=1):
            EmployeeProfile.objects.update_or_create(user=person, defaults={'account_number': f'{ACCOUNT[:-2]}{index:02d}', 'ifsc_code': 'TEST0001234',
                                                                            'bank_name': 'Fictional Bank', 'account_holder_name': person.full_name})
        self.template = SlipBankTemplate.objects.get(code='GENERIC-NEFT')
        self.entry = self.run_entry()
        submit_entry(self.entry.pk, self.checker)


class TemplateTests(BankBase):
    def test_the_generic_neft_template_ships(self):
        self.assertEqual([column['header'] for column in self.template.columns],
                         ['Sr No', 'Beneficiary Name', 'Beneficiary Account Number', 'IFSC', 'Amount', 'Payment Date', 'Narration'])

    def test_template_validation_lists_what_is_wrong(self):
        problems = validate_template([{'header': '', 'source': 'nope'}], 'not-a-format', 'xml', '{bad}.csv')
        self.assertTrue(any('Column 1: the header' in item for item in problems))
        self.assertTrue(any('Column 1: the source' in item for item in problems))
        self.assertTrue(any('file type' in item for item in problems))
        self.assertTrue(any('file name' in item for item in problems))
        self.assertTrue(any('date format' in item for item in validate_template([{'header': 'A', 'source': 'amount'}], 'no directives', 'csv', 'x.csv')))
        self.assertEqual(validate_template([{'header': 'Account', 'source': 'account_number'}], '%d/%m/%Y', 'txt', 'x_{period}_{version}.txt'), [])

    def test_templates_can_be_added_over_the_api_by_payroll_edit_only(self):
        body = {'code': 'bank-b', 'name': 'Bank B', 'columns': [{'header': 'Acct', 'source': 'account_number'}, {'header': 'Amt', 'source': 'amount'}],
                'date_format': '%Y%m%d', 'file_type': 'txt', 'file_name_pattern': 'b_{period}_{version}.txt'}
        client = APIClient()
        client.force_authenticate(self.checker)
        self.assertEqual(client.post('/api/payroll/setup/bank-templates/', body, format='json').status_code, 403)
        client.force_authenticate(self.maker)
        self.assertEqual(client.post('/api/payroll/setup/bank-templates/', body, format='json').status_code, 201)
        bad = client.post('/api/payroll/setup/bank-templates/', {**body, 'code': 'bank-c', 'columns': [{'header': 'X', 'source': 'password'}]}, format='json')
        self.assertEqual(bad.status_code, 400)
        self.assertIn('the source must be one of', bad.json()['message'])


class GenerationTests(BankBase):
    def test_masked_preview_and_a_file_with_the_full_number_only_inside_it(self):
        shown = preview(self.entry, self.template)
        self.assertEqual((shown['count'], shown['total']), (5, D('96000.00')))
        self.assertEqual(shown['rows'][0]['account'], '********9001')                            # only the last four digits
        self.assertNotIn(ACCOUNT[:-2], str(shown))
        record, content = generate(self.entry.pk, self.template.pk, self.checker)
        lines = content.split('\r\n')
        self.assertEqual(lines[0], 'Sr No,Beneficiary Name,Beneficiary Account Number,IFSC,Amount,Payment Date,Narration')
        self.assertEqual(lines[1], f'1,{self.people[0].full_name},{ACCOUNT[:-2]}01,TEST0001234,19200.00,30-04-2026,Salary Apr 2026')
        self.assertEqual((record.row_count, record.total_amount, record.version), (5, D('96000.00'), 1))
        self.assertFalse(hasattr(record, 'content'))                                             # the file itself is not stored

    def test_no_account_number_reaches_the_audit_log_or_the_record(self):
        record, _content = generate(self.entry.pk, self.template.pk, self.checker)
        download(record.pk, self.checker)
        logged = str(list(AuditLog.objects.filter(action__startswith='payroll_bank_file').values_list('changes', flat=True)))
        self.assertNotIn(ACCOUNT[:-2], logged)
        self.assertEqual(AuditLog.objects.filter(action='payroll_bank_file_generated', user=self.checker).count(), 1)
        self.assertEqual(AuditLog.objects.filter(action='payroll_bank_file_downloaded', user=self.checker).count(), 1)

    def test_withheld_failed_and_unbanked_people_are_left_out_with_counts_only(self):
        SalarySlip.objects.filter(employee=self.people[0]).update(status=SalarySlip.STATUS_WITHHELD)
        EmployeeProfile.objects.filter(user=self.people[1]).update(account_number='')
        SalarySlip.objects.filter(employee=self.people[2]).update(rounded_total=D('0'), net_pay=D('0'))
        rows, excluded = payable_rows(self.entry)
        self.assertEqual(excluded, {'withheld': 1, 'no_net_pay': 1, 'no_bank_details': 1})
        self.assertEqual([row['slip'].employee.employee_id for row in rows], ['PE004', 'PE005'])

    def test_another_version_needs_a_reason_and_a_changed_detail_blocks_the_old_download(self):
        first, _content = generate(self.entry.pk, self.template.pk, self.checker)
        with self.assertRaises(BankFileError):
            generate(self.entry.pk, self.template.pk, self.checker)
        EmployeeProfile.objects.filter(user=self.people[0]).update(account_number='999999999999')
        with self.assertRaises(BankFileError) as raised:
            download(first.pk, self.checker)
        self.assertIn('Generate a new version', raised.exception.problems[0])
        second, _content = generate(self.entry.pk, self.template.pk, self.checker, 'Account number corrected')
        self.assertEqual((second.version, second.reason), (2, 'Account number corrected'))
        self.assertEqual(SlipBankFile.objects.filter(entry=self.entry).count(), 2)               # earlier versions are kept

    def test_only_a_submitted_entry_gets_a_file(self):
        from apps.payroll.services_payroll_entry import create_entry
        other = self.run_entry(create_entry(self.maker, date(2026, 6, 1), date(2026, 6, 30)))
        with self.assertRaises(BankFileError):
            generate(other.pk, self.template.pk, self.checker)

    def test_other_layouts_follow_their_template(self):
        template = SlipBankTemplate.objects.create(code='PIPE', name='Pipe', columns=[{'header': 'Account', 'source': 'account_number'}, {'header': 'Date', 'source': 'pay_date'}, {'header': 'Amt', 'source': 'amount'}],
                                                   date_format='%Y%m%d', file_type='txt', include_header=False, file_name_pattern='p_{period}_{version}.txt')
        record, content = generate(self.entry.pk, template.pk, self.checker)
        self.assertEqual(content.split('\r\n')[0], f'{ACCOUNT[:-2]}01|20260430|19200.00')
        self.assertEqual(record.file_name, 'p_2026-04_1.txt')

    def test_the_api_needs_payroll_approve_to_generate_or_download(self):
        def call(user, method, url, **extra):
            client = APIClient()
            client.force_authenticate(user)
            return getattr(client, method)(url, **extra)
        url = f'/api/payroll/setup/entries/{self.entry.pk}/bank-files/'
        self.assertEqual(call(self.maker, 'post', url, data={'template': str(self.template.pk)}, format='json').status_code, 403)
        made = call(self.checker, 'post', url, data={'template': str(self.template.pk)}, format='json')
        self.assertEqual(made.status_code, 201)
        self.assertNotIn(ACCOUNT[:-2], made.content.decode())
        file_id = made.json()['data']['id']
        self.assertEqual(call(self.maker, 'get', f'/api/payroll/setup/bank-files/{file_id}/download/').status_code, 403)
        downloaded = call(self.checker, 'get', f'/api/payroll/setup/bank-files/{file_id}/download/')
        self.assertEqual(downloaded.status_code, 200)
        self.assertIn(ACCOUNT[:-2] + '01', downloaded.content.decode())                          # the full number is inside the file
        listing = call(self.checker, 'get', url)
        self.assertNotIn(ACCOUNT[:-2], listing.content.decode())
        preview_response = call(self.checker, 'get', f'/api/payroll/setup/entries/{self.entry.pk}/bank-preview/?template={self.template.pk}')
        self.assertNotIn(ACCOUNT[:-2], preview_response.content.decode())


class ReportTests(BankBase):
    def test_register_has_a_column_per_component_and_totals(self):
        report = payroll_register({})
        self.assertEqual([column['label'] for column in report['columns']][3:], ['BASIC (earning)', 'HRA (earning)', 'PF (deduction)', 'Gross', 'Deductions', 'Net pay'])
        self.assertEqual(report['rows'][0]['c_BASIC'], '15000.00')
        self.assertEqual(report['totals'], {'c_BASIC': '75000.00', 'c_HRA': '30000.00', 'c_PF': '9000.00', 'gross': '105000.00', 'deductions': '9000.00', 'net': '96000.00'})

    def test_component_summary(self):
        rows = {row['component']: row for row in component_summary({})['rows']}
        self.assertEqual((rows['BASIC']['employees'], rows['BASIC']['total'], rows['PF']['group']), (5, '75000.00', 'deduction'))
        self.assertEqual(component_summary({})['totals'], {'label': 'Earnings less deductions', 'total': '96000.00', 'earnings': '105000.00', 'deductions': '9000.00'})

    def test_bank_remittance_masks_accounts_and_says_who_is_left_out(self):
        EmployeeProfile.objects.filter(user=self.people[0]).update(account_number='')
        report = bank_remittance({})
        self.assertNotIn(ACCOUNT[:-2], str(report))
        self.assertEqual((report['rows'][0]['paid'], report['rows'][0]['left_out_because']), ('No', 'no bank details'))
        self.assertEqual(report['rows'][1]['account'], '********9002')
        self.assertEqual(report['totals']['payable_by_bank'], '76800.00')

    def test_tax_summary_has_a_column_per_month(self):
        report = tax_deduction_summary({})
        self.assertEqual([column['label'] for column in report['columns']], ['Employee', 'Name', '2026-04', 'Total'])
        self.assertEqual(report['rows'][0]['m_2026-04'], '0.00')

    def test_attendance_report_flags_a_slip_made_before_a_later_change(self):
        self.assertEqual({row['check'] for row in attendance_vs_payment({})['rows']}, {'agrees'})
        self.settings.payroll_based_on = 'attendance'
        self.settings.save()
        AttendanceRecord.objects.create(employee=self.people[0], date=date(2026, 4, 8), status=AttendanceRecord.STATUS_ABSENT)
        rows = {row['employee_code']: row for row in attendance_vs_payment({})['rows']}
        self.assertEqual(rows['PE001']['check'], 'absent days changed since the slip was made')
        self.assertEqual(rows['PE002']['check'], 'agrees')

    def test_filters_narrow_every_report(self):
        for index, person in enumerate(self.people):
            person.branch, person.department, person.designation = ('Pune' if index < 2 else 'Hyderabad'), ('Finance' if index % 2 == 0 else 'Sales'), 'Analyst'
            person.save(update_fields=['branch', 'department', 'designation'])
        self.assertEqual(len(payroll_register({'branch': 'pune'})['rows']), 2)
        self.assertEqual(len(payroll_register({'department': 'Finance'})['rows']), 3)
        self.assertEqual(len(payroll_register({'branch': 'Pune', 'department': 'Finance', 'designation': 'Analyst'})['rows']), 1)
        self.assertEqual(payroll_register({'designation': 'Manager'})['rows'], [])
        self.assertEqual(len(payroll_register({'period_start': '2026-04-01', 'period_end': '2026-04-30'})['rows']), 5)
        self.assertEqual(payroll_register({'period_start': '2026-05-01'})['rows'], [])
        with self.assertRaises(ValueError):
            payroll_register({'period_start': 'not-a-date'})

    def test_cancelled_slips_never_count(self):
        from apps.payroll.services_payroll_entry_actions import cancel_entry
        cancel_entry(self.entry.pk, self.checker, 'Redo')
        self.assertEqual(payroll_register({})['rows'], [])

    def test_csv_and_excel_exports_hold_the_same_table_and_defuse_formulas(self):
        self.people[0].full_name = '=HYPERLINK("http://bad")'
        self.people[0].save(update_fields=['full_name'])
        report = payroll_register({})
        text = to_csv(report).decode('utf-8-sig')
        self.assertTrue(text.startswith('Employee,Name,Period'))
        self.assertIn("'=HYPERLINK", text)                                                         # a cell never starts with =
        sheet = load_workbook(io.BytesIO(to_xlsx(report))).active
        self.assertEqual([cell.value for cell in sheet[1]][:3], ['Employee', 'Name', 'Period'])
        self.assertEqual(sheet.max_row, 1 + 5 + 1)                                                 # header, five people, totals

    def test_the_api_serves_reports_only_to_payroll_view(self):
        def call(user, url):
            client = APIClient()
            client.force_authenticate(user)
            return client.get(url)
        viewer = make_user('rp-view@test.com', role=make_role('rp_view', permission_codenames=['payroll.view']))
        for key in ('register', 'components', 'bank', 'tax', 'attendance'):
            self.assertEqual(call(viewer, f'/api/payroll/setup/reports/{key}/').status_code, 200, key)
            self.assertEqual(call(make_user(f'rp-{key}@test.com', role=make_role(f'rp_{key}', permission_codenames=['payroll.edit', 'payroll.approve'])),
                                  f'/api/payroll/setup/reports/{key}/').status_code, 403, key)       # edit and approve without view: no
        self.assertEqual(call(viewer, '/api/payroll/setup/reports/unknown/').status_code, 404)
        self.assertEqual(call(viewer, '/api/payroll/setup/reports/register/?period_start=oops').status_code, 400)
        csv_response = call(viewer, '/api/payroll/setup/reports/register/?export=csv')
        self.assertEqual((csv_response.status_code, csv_response['Content-Type']), (200, 'text/csv'))
        xlsx = call(viewer, '/api/payroll/setup/reports/bank/?export=xlsx')
        self.assertEqual(xlsx.status_code, 200)
        self.assertNotIn(ACCOUNT[:-2].encode(), xlsx.content)
        self.assertEqual(AuditLog.objects.filter(action='payroll_report_exported', user=viewer).count(), 2)
