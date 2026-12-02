"""Accounting for submitted payroll entries (shadow): mapping, accrual on submit, payment, reversal, cancellation, export and reconciliation.
Fictional people (PE001..PE005): base 30,000 -> BASIC 15,000 + HRA 6,000 = 21,000 earned, PF 1,800 -> net 19,200 each.
Five people: earnings 105,000 (BASIC 75,000 + HRA 30,000), deductions 9,000, net payable 96,000."""
from __future__ import annotations

import csv
import io
import json
from decimal import Decimal

from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import AuditLog
from apps.payroll.models import GLMapping, PayrollSettings
from apps.payroll.models_accounting import PayrollJournal
from apps.accounts.models import EmployeeProfile
from apps.payroll.models_compensation import EmployeeCompensation
from apps.payroll.models_pay_component import PayComponent
from apps.payroll.models_pay_structure import PayStructureComponent
from apps.payroll.models_payroll_entry import PayrollEntry
from apps.payroll.models_salary_slip import SalarySlip
from apps.payroll.services_accounting import AccountingError, post_accrual, post_payment, reverse_journal
from apps.payroll.services_journal_export import export_journal
from apps.payroll.services_payroll_entry import create_entry
from apps.payroll.services_payroll_entry_actions import cancel_entry, submit_entry
from apps.payroll.services_reconciliation import reconcile
from apps.payroll.tests_payroll_entry import END, START, EntryBase

D = Decimal


class AccountingBase(EntryBase):
    def setUp(self):
        super().setUp()
        PayComponent.objects.create(code='PF', name='Provident fund', category='deduction', calculation_method='formula', formula='round(BASIC * 0.12)',
                                    depends_on_payment_days=False, status='published')
        PayStructureComponent.objects.create(structure=self.structure, component_code='PF', order=2)
        self.settings = PayrollSettings.objects.get()
        self.settings.accounting_enabled, self.settings.payroll_payable_account, self.settings.bank_account_code = True, '2100-PAYABLE', '1010-BANK'
        self.settings.save()
        self.checker2 = make_user('ac-approver@test.com', role=make_role('ac_approver', permission_codenames=['payroll.view', 'payroll.approve']))

    def map_all(self):
        for code, debit, credit in (('BASIC', '5001-SALARY', ''), ('HRA', '5002-HRA', ''), ('PF', '', '2201-PF-PAYABLE')):
            GLMapping.objects.update_or_create(component_code=code, legal_entity=None, defaults={'debit_account_code': debit, 'credit_account_code': credit})

    def submitted(self):
        self.map_all()
        entry = self.run_entry()
        submit_entry(entry.pk, self.checker)
        return entry

    def bank_details(self):
        for index, person in enumerate(self.people, start=1):
            EmployeeProfile.objects.update_or_create(user=person, defaults={'account_number': f'1234567890{index:02d}', 'ifsc_code': 'TEST0001234', 'bank_name': 'Fictional Bank'})

    def lines(self, journal):
        return {(line.account_code, line.cost_centre): (line.debit, line.credit) for line in journal.lines.all()}


class MappingAndSubmitTests(AccountingBase):
    def test_submit_is_refused_and_the_missing_accounts_are_listed(self):
        entry = self.run_entry()
        with self.assertRaises(AccountingError) as raised:
            submit_entry(entry.pk, self.checker)
        self.assertEqual(raised.exception.problems, ['BASIC: no expense account', 'HRA: no expense account', 'PF: no liability account'])
        entry.refresh_from_db()
        self.assertEqual(entry.status, PayrollEntry.STATUS_SLIPS_CREATED)                     # nothing was submitted
        self.assertFalse(SalarySlip.objects.filter(status=SalarySlip.STATUS_SUBMITTED).exists())
        self.assertFalse(PayrollJournal.objects.exists())

    def test_the_payable_account_must_be_set(self):
        self.map_all()
        self.settings.payroll_payable_account = ''
        self.settings.save()
        with self.assertRaises(AccountingError) as raised:
            submit_entry(self.run_entry().pk, self.checker)
        self.assertEqual(raised.exception.problems, ['Payroll Payable account is not set'])

    def test_with_accounting_off_submit_works_as_before(self):
        self.settings.accounting_enabled = False
        self.settings.save()
        entry = self.run_entry()
        self.assertEqual(submit_entry(entry.pk, self.checker).status, PayrollEntry.STATUS_SUBMITTED)
        self.assertFalse(PayrollJournal.objects.exists())

    def test_submit_posts_a_balanced_accrual(self):
        entry = self.submitted()
        journal = PayrollJournal.objects.get(entry=entry, kind='accrual')
        self.assertEqual((journal.status, journal.total_debit, journal.total_credit, journal.is_shadow), ('posted', D('105000.00'), D('105000.00'), True))
        self.assertEqual(self.lines(journal), {('5001-SALARY', ''): (D('75000'), D('0')), ('5002-HRA', ''): (D('30000'), D('0')),
                                               ('2201-PF-PAYABLE', ''): (D('0'), D('9000')), ('2100-PAYABLE', ''): (D('0'), D('96000'))})
        self.assertEqual(sum(line.debit for line in journal.lines.all()), sum(line.credit for line in journal.lines.all()))

    def test_grouping_by_department_splits_the_lines_by_cost_centre_and_still_balances(self):
        for index, person in enumerate(self.people):
            person.department = 'Finance' if index < 2 else 'Sales'
            person.save(update_fields=['department'])
        self.settings.journal_group_by = 'department'
        self.settings.save()
        journal = PayrollJournal.objects.get(entry=self.submitted(), kind='accrual')
        lines = self.lines(journal)
        self.assertEqual(lines[('5001-SALARY', 'Finance')], (D('30000'), D('0')))
        self.assertEqual(lines[('5001-SALARY', 'Sales')], (D('45000'), D('0')))
        self.assertEqual(lines[('2100-PAYABLE', 'Finance')], (D('0'), D('38400')))
        self.assertEqual(journal.total_debit, journal.total_credit)

    def test_rounding_of_net_pay_gets_its_own_balanced_line_and_account(self):
        PayComponent.objects.filter(code__in=['BASIC', 'HRA']).update(rounding_mode='none')
        self.settings.net_pay_rounding = 'nearest'
        self.settings.save()
        EmployeeCompensation.objects.filter(employee__in=self.people).update(base=D('30001'))      # base 30,001: BASIC 15,000.50 + HRA 6,000.20 = 21,000.70
        self.map_all()
        entry = self.run_entry()
        with self.assertRaises(AccountingError) as raised:
            submit_entry(entry.pk, self.checker)
        self.assertEqual(raised.exception.problems, ['Rounding account is not set (net pay is rounded)'])
        self.settings.rounding_account_code = '5999-ROUNDING'
        self.settings.save()
        submit_entry(entry.pk, self.checker)
        journal = PayrollJournal.objects.get(entry=entry, kind='accrual')
        lines = self.lines(journal)
        self.assertEqual(lines[('2100-PAYABLE', '')], (D('0'), D('96005')))                  # five people at 19,201 (19,200.70 rounded)
        self.assertEqual(lines[('5999-ROUNDING', '')], (D('1.50'), D('0')))                  # paid 0.30 more than calculated, five times
        self.assertEqual(journal.total_debit, journal.total_credit)


class PaymentAndReversalTests(AccountingBase):
    def test_payment_needs_the_accrual_and_posts_once(self):
        self.map_all()
        entry = self.run_entry()
        with self.assertRaises(AccountingError):
            post_payment(entry.pk, self.checker2)                                           # not submitted, no accrual
        entry = self.submitted_entry_again(entry)
        payment = post_payment(entry.pk, self.checker2)
        self.assertEqual(self.lines(payment), {('2100-PAYABLE', ''): (D('96000'), D('0')), ('1010-BANK', ''): (D('0'), D('96000'))})
        with self.assertRaises(AccountingError):
            post_payment(entry.pk, self.checker2)

    def submitted_entry_again(self, entry):
        submit_entry(entry.pk, self.checker)
        return entry

    def test_a_withheld_slip_is_not_paid(self):
        entry = self.submitted()
        SalarySlip.objects.filter(employee=self.people[0]).update(status=SalarySlip.STATUS_WITHHELD)
        payment = post_payment(entry.pk, self.checker2)
        self.assertEqual(payment.total_debit, D('76800.00'))                                 # four people at 19,200: the withheld one stays payable

    def test_reversal_needs_a_reason_and_goes_payment_first(self):
        entry = self.submitted()
        accrual = PayrollJournal.objects.get(entry=entry, kind='accrual')
        payment = post_payment(entry.pk, self.checker2)
        with self.assertRaises(AccountingError):
            reverse_journal(payment.pk, self.checker2, '   ')
        with self.assertRaises(AccountingError) as raised:
            reverse_journal(accrual.pk, self.checker2, 'Wrong month')
        self.assertIn('Reverse the payment entry first', raised.exception.problems[0])
        undo_payment = reverse_journal(payment.pk, self.checker2, 'Bank rejected the file')
        self.assertEqual(self.lines(undo_payment), {('2100-PAYABLE', ''): (D('0'), D('96000')), ('1010-BANK', ''): (D('96000'), D('0'))})   # mirror image
        reverse_journal(accrual.pk, self.checker2, 'Wrong month')
        self.assertEqual(set(PayrollJournal.objects.filter(entry=entry).values_list('kind', 'status')),
                         {('accrual', 'reversed'), ('payment', 'reversed'), ('accrual_reversal', 'posted'), ('payment_reversal', 'posted')})
        with self.assertRaises(AccountingError):
            reverse_journal(accrual.pk, self.checker2, 'again')                              # already reversed

    def test_cancelling_the_entry_reverses_both_journals_and_deletes_nothing(self):
        entry = self.submitted()
        post_payment(entry.pk, self.checker2)
        before = PayrollJournal.objects.count()
        cancel_entry(entry.pk, self.checker2, 'Posted in error')
        self.assertEqual(PayrollJournal.objects.count(), before + 2)
        self.assertFalse(PayrollJournal.objects.filter(status='posted', kind__in=['accrual', 'payment']).exists())
        reversal = PayrollJournal.objects.get(kind='accrual_reversal')
        self.assertEqual((reversal.reason, reversal.reversal_of.kind), ('Posted in error', 'accrual'))
        self.assertEqual(SalarySlip.objects.exclude(status=SalarySlip.STATUS_CANCELLED).count(), 0)
        self.assertEqual(SalarySlip.objects.count(), 5)

    def test_a_cancelled_entry_can_be_made_again_and_posts_a_new_accrual(self):
        entry = self.submitted()
        cancel_entry(entry.pk, self.checker2, 'Redo')
        again = self.run_entry(create_entry(self.maker, START, END))
        submit_entry(again.pk, self.checker)
        self.assertEqual(PayrollJournal.objects.filter(kind='accrual', status='posted').count(), 1)
        self.assertEqual(PayrollJournal.objects.filter(kind='accrual').count(), 2)


class ExportAndReconcileTests(AccountingBase):
    def test_csv_and_json_exports_carry_the_same_lines_and_are_audited(self):
        journal = PayrollJournal.objects.get(entry=self.submitted(), kind='accrual')
        name, content_type, body = export_journal(journal, 'csv', self.checker2)
        rows = list(csv.reader(io.StringIO(body.decode())))
        self.assertEqual((name, content_type, rows[0]), (f'{journal.reference}.csv', 'text/csv', ['reference', 'kind', 'posting_date', 'account', 'cost_centre', 'debit', 'credit', 'narration']))
        self.assertEqual(sum(D(row[5]) for row in rows[1:]), sum(D(row[6]) for row in rows[1:]))
        _name, _type, as_json = export_journal(journal, 'json', self.checker2)
        data = json.loads(as_json)
        self.assertEqual((data['shadow'], data['total_debit'], len(data['lines'])), (True, '105000.00', 4))
        self.assertEqual(AuditLog.objects.filter(action='payroll_journal_exported').count(), 2)
        with self.assertRaises(KeyError):
            export_journal(journal, 'xml', self.checker2)

    def test_the_api_enforces_who_may_do_what(self):
        entry = self.submitted()
        journal = PayrollJournal.objects.get(entry=entry, kind='accrual')
        def call(user, method, url, **extra):
            client = APIClient()
            client.force_authenticate(user)
            return getattr(client, method)(url, **extra)
        self.assertEqual(call(self.maker, 'post', f'/api/payroll/setup/entries/{entry.pk}/payment/').status_code, 403)          # edit is not approve
        self.assertEqual(call(self.checker2, 'post', f'/api/payroll/setup/entries/{entry.pk}/payment/').status_code, 201)
        self.assertEqual(call(self.maker, 'post', f'/api/payroll/setup/journals/{journal.pk}/reverse/', data={'reason': 'x'}, format='json').status_code, 403)
        self.assertEqual(call(self.checker2, 'get', f'/api/payroll/setup/journals/{journal.pk}/export/?as=csv').status_code, 200)
        self.assertEqual(call(self.checker2, 'get', f'/api/payroll/setup/journals/{journal.pk}/export/?as=xml').status_code, 400)
        outsider = make_user('ac-out@test.com', role=make_role('ac_out', permission_codenames=['attendance.view']))
        self.assertEqual(call(outsider, 'get', '/api/payroll/setup/journals/').status_code, 403)
        mapping = call(self.maker, 'post', '/api/payroll/setup/gl-mappings/', data={'component_code': 'BASIC', 'account_code': '5001 - NEW'}, format='json')
        self.assertEqual(mapping.status_code, 200)
        self.assertEqual(call(self.maker, 'post', '/api/payroll/setup/gl-mappings/', data={'component_code': 'BASIC', 'account_code': 'bad;code'}, format='json').status_code, 400)
        self.assertEqual(call(self.checker2, 'post', '/api/payroll/setup/gl-mappings/', data={'component_code': 'BASIC', 'account_code': 'X'}, format='json').status_code, 403)

    def test_reconciliation_agrees_then_shows_a_mismatch_clearly(self):
        self.bank_details()
        entry = self.submitted()
        post_payment(entry.pk, self.checker2)
        report = reconcile(entry)
        self.assertTrue(report['all_ok'])
        self.assertEqual([check['status'] for check in report['checks']], ['ok', 'ok', 'ok'])
        SalarySlip.objects.filter(employee=self.people[1]).update(rounded_total=D('19000'))        # a slip changed after the accrual was posted
        report = reconcile(entry)
        self.assertFalse(report['all_ok'])
        first = report['checks'][0]
        self.assertEqual((first['status'], first['left'], first['right'], first['difference']), ('mismatch', D('95800'), D('96000'), D('-200')))

    def test_before_posting_the_checks_say_not_available(self):
        entry = self.run_entry()
        self.assertEqual([check['status'] for check in reconcile(entry)['checks']][0], 'not_available')

    def test_people_with_no_bank_details_show_up_as_a_shortfall_by_count(self):
        entry = self.submitted()                                                           # nobody has bank details in this test
        report = reconcile(entry)
        self.assertFalse(report['all_ok'])
        self.assertEqual(report['left_out_of_bank_file']['no_bank_details'], 5)
        self.assertEqual((report['checks'][1]['status'], report['checks'][1]['left'], report['checks'][1]['right']), ('mismatch', D('96000'), D('0')))
