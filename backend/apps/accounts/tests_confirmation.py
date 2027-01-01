"""Confirming after probation: what is saved, that it is all or nothing, and that it happens once. Made-up people and a test mailbox."""
from __future__ import annotations

import datetime
import json
import logging
from decimal import Decimal
from unittest import mock

from django.core import mail

from apps.accounts.models import (
    AuditLog, EmailLog, EmployeeCodeSeries, EmployeeConfirmation, EmployeeIdChange, IssuedLetter, User,
)
from apps.accounts.services_confirmation import apply_due_confirmations
from apps.accounts.testing_confirmation import CTC, ConfirmationCase, api
from apps.notifications.models import Notification
from apps.payroll.models import EmployeeSalaryConfig, StatutoryConfig


class ApplyTests(ConfirmationCase):
    def test_success_changes_everything_and_keeps_the_old_record(self):
        old_id = self.employee.employee_id
        response = self.apply(designation='Developer', remarks='Good work')
        self.assertEqual(response.status_code, 201, response.data)
        self.employee.refresh_from_db()
        self.assertEqual((self.employee.employment_status, self.employee.employee_type), ('confirmed', 'Permanent'))
        self.assertEqual((self.employee.confirmation_date, self.employee.employee_id), (self.today, '7700001'))
        self.assertEqual(self.employee.legacy_employee_code, old_id)

        change = EmployeeIdChange.objects.get()
        self.assertEqual((change.old_employee_id, change.new_employee_id, change.changed_by), (old_id, '7700001', self.hr))
        confirmation = EmployeeConfirmation.objects.get()
        self.assertEqual(confirmation.before, {'employee_id': old_id, 'employee_type': 'Contract', 'employment_status': 'probation', 'designation': 'Developer'})

        salary = EmployeeSalaryConfig.objects.get(employee=self.employee, is_active=True)
        self.assertEqual((salary.annual_ctc, salary.effective_from, salary.created_by), (CTC, self.today, self.hr))
        self.assertEqual(confirmation.salary_record, salary)
        self.assertEqual(EmployeeSalaryConfig.objects.filter(employee=self.employee).count(), 2)   # the earlier salary stays in history

    def test_the_letter_is_mailed_with_the_figures_payroll_calculated_and_not_kept(self):
        self.apply()
        self.assertEqual([(message.to, len(message.attachments)) for message in mail.outbox], [(['fx0001@example.com'], 1)])
        self.assertTrue(mail.outbox[0].attachments[0][1].startswith(b'%PDF'))
        confirmation = EmployeeConfirmation.objects.get()
        self.assertEqual((confirmation.email_state, confirmation.email_attempts), ('sent', 1))
        letter = IssuedLetter.objects.get()
        self.assertEqual((letter.template.code, letter.has_salary, letter.emailed_to), ('confirmation-letter', True, 'fx0001@example.com'))
        self.assertEqual(bytes(letter.pdf), b'')     # only a note that it was sent; the PDF is drawn from the template each time
        rows = {row['label']: Decimal(row['monthly']) for row in confirmation.salary_breakup['rows']}
        self.assertEqual((rows['Basic'], rows['HRA'], rows['Total Earnings']), (24000, 9600, 60000))
        self.assertNotIn('Total CTC', rows)      # no employer contributions inside this CTC, so it equals the total earnings

    def test_the_old_id_still_finds_the_person_and_is_never_given_out_again(self):
        old_id = self.employee.employee_id
        self.apply()
        found = api(self.hr).get(f'/api/employees/{old_id}/')
        self.assertEqual(found.data['data']['employee_id'], '7700001')
        EmployeeCodeSeries.objects.filter(employment_type='Permanent').update(next_sequence=7700001)
        self.employee.refresh_from_db()
        User.objects.filter(pk=self.employee.pk).update(employee_id='EMP999')      # even when the holder is renumbered by hand
        self.assertEqual(EmployeeCodeSeries.generate_employee_id_for_type('Permanent'), '7700002')

    def test_somebody_who_already_has_a_permanent_id_keeps_it(self):
        User.objects.filter(pk=self.employee.pk).update(employee_id='7700500', employee_type='Permanent')
        self.employee.refresh_from_db()
        response = self.apply()
        self.assertEqual(response.data['data']['confirmation']['new_employee_id'], '7700500')
        self.assertFalse(EmployeeIdChange.objects.exists())

    def test_a_contract_employee_marked_confirmed_can_still_be_made_permanent(self):
        User.objects.filter(pk=self.employee.pk).update(employment_status='confirmed')      # as an import records them
        self.assertFalse(api(self.hr).get(self.url('confirmation/')).data['data']['is_confirmed'])
        self.assertEqual(self.apply().status_code, 201)
        self.employee.refresh_from_db()
        self.assertEqual((self.employee.employee_type, self.employee.employee_id, self.employee.confirmation_date), ('Permanent', '7700001', self.today))
        self.assertTrue(EmployeeSalaryConfig.objects.filter(employee=self.employee, annual_ctc=CTC).exists())
        rows = api(self.hr).get(self.url('action-history/')).data['data']
        self.assertEqual(rows[-1]['reason_display'], 'Contract → Permanent (ID FX0001 → 7700001)')

    def test_a_failing_step_undoes_all_of_them(self):
        before = self.employee.employee_id
        with mock.patch('apps.accounts.services_confirmation._save_salary', side_effect=RuntimeError('database went away')):
            response = self.apply()
        self.assertEqual(response.status_code, 500)
        self.assertNotIn('database went away', str(response.data))
        self.employee.refresh_from_db()
        self.assertEqual((self.employee.employee_id, self.employee.employment_status, self.employee.employee_type), (before, 'probation', 'Contract'))
        self.assertFalse(EmployeeConfirmation.objects.exists() or EmployeeIdChange.objects.exists() or mail.outbox)
        self.assertEqual(EmployeeCodeSeries.objects.get(employment_type='Permanent').next_sequence, 7700001)

    def test_clicking_apply_twice_gives_the_first_result_again(self):
        same = self.body()
        first, second = self.apply(**same), self.apply(**same)
        self.assertEqual((first.status_code, second.status_code), (201, 200))
        self.assertEqual(first.data['data']['confirmation']['id'], second.data['data']['confirmation']['id'])
        self.assertEqual((EmployeeConfirmation.objects.count(), EmployeeIdChange.objects.count(), len(mail.outbox)), (1, 1, 1))
        self.assertEqual(EmployeeSalaryConfig.objects.filter(employee=self.employee, annual_ctc=CTC).count(), 1)
        another_window = self.apply()
        self.assertEqual(another_window.status_code, 400)
        self.assertIn('already confirmed', another_window.data['message'])

    def test_who_did_what_is_recorded_and_the_salary_is_in_no_log(self):
        with self.assertLogs(level=logging.DEBUG) as logs:
            logging.getLogger('test').debug('started')
            self.apply()
        entry = AuditLog.objects.get(action='employee_confirmed')
        self.assertEqual((entry.user, entry.changes['new_employee_id']), (self.hr, {'from': 'FX0001', 'to': '7700001'}))
        self.assertTrue(AuditLog.objects.filter(action='confirmation_letters_sent').exists())
        recorded = json.dumps([list(AuditLog.objects.values_list('changes', flat=True)), list(EmailLog.objects.values_list('context', 'body_html')), logs.output])
        for amount in ('720000', '7,20,000', '720,000', '60000', '60,000'):
            self.assertNotRegex(recorded, rf'(?<![\d.]){amount}(?!\d)')     # whole amounts: a task's running time may contain the same digits

    def test_the_history_shows_the_confirmation_without_the_salary(self):
        self.apply()
        self.employee.refresh_from_db()
        rows = api(self.hr).get(self.url('action-history/')).data['data']
        self.assertEqual((rows[-1]['action_type'], rows[-1]['reason_display']), ('Confirmation', 'Probation → Confirmed (ID FX0001 → 7700001)'))
        self.assertNotIn('720000', json.dumps(rows))


class OtherReasonTests(ConfirmationCase):
    def test_extended_probation_changes_nothing_but_the_audit_trail(self):
        response = self.apply(reason='extended_probation')
        self.assertEqual(response.status_code, 200, response.data)
        self.employee.refresh_from_db()
        self.assertEqual((self.employee.employment_status, self.employee.employee_id, self.employee.employee_type), ('probation', 'FX0001', 'Contract'))
        self.assertIsNone(self.employee.confirmation_date)
        self.assertFalse(EmployeeConfirmation.objects.exists() or mail.outbox)
        self.assertTrue(AuditLog.objects.filter(action='probation_extended').exists())

    def test_other_only_marks_the_employee_confirmed(self):
        self.apply(reason='other')
        self.employee.refresh_from_db()
        self.assertEqual((self.employee.employment_status, self.employee.employee_id), ('confirmed', 'FX0001'))
        self.assertFalse(EmployeeConfirmation.objects.exists() or mail.outbox)


class RefusalTests(ConfirmationCase):
    def assertRefused(self, response, words: str):
        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn(words, ' '.join([response.data['message'], *response.data['data'].get('problems', [])]))
        self.employee.refresh_from_db()
        self.assertEqual((self.employee.employment_status, self.employee.employee_id), ('probation', 'FX0001'))
        self.assertFalse(EmployeeConfirmation.objects.exists() or mail.outbox)

    def test_missing_or_wrong_ctc(self):
        body = self.body()
        del body['annual_ctc']
        self.assertRefused(api(self.hr).post(self.url('confirm/'), body, format='json'), 'Enter the annual CTC')
        for wrong in ('0', '-5', 'abc', ''):
            with self.subTest(annual_ctc=wrong):
                self.assertRefused(self.apply(annual_ctc=wrong), 'annual CTC')

    def test_a_missing_payroll_rule_blocks_and_says_which(self):
        StatutoryConfig.objects.all().delete()
        self.assertRefused(self.apply(), 'No statutory rules (PT, ESI, LWF) are set up for Fixture State')

    def test_no_salary_structure(self):
        type(self.structure).objects.update(is_active=False)
        self.assertRefused(self.apply(), 'no salary structure')

    def test_the_designation_is_not_changed_here(self):
        self.assertRefused(self.apply(designation='Director'), 'Change position')

    def test_somebody_who_is_already_confirmed_and_permanent(self):
        User.objects.filter(pk=self.employee.pk).update(employment_status='confirmed', employee_type='Permanent')
        self.assertTrue(api(self.hr).get(self.url('confirmation/')).data['data']['is_confirmed'])
        response = self.apply()
        self.assertEqual(response.status_code, 400)
        self.assertIn('Pay change', response.data['message'])
        self.assertFalse(EmployeeConfirmation.objects.exists() or mail.outbox)

    def test_an_exhausted_id_series(self):
        EmployeeCodeSeries.objects.filter(employment_type='Permanent').update(next_sequence=7710000)
        self.assertRefused(self.apply(), 'no numbers left')

    def test_a_date_before_joining(self):
        self.assertRefused(self.apply(effective_date='2024-06-01'), 'joined on')


class ScheduledTests(ConfirmationCase):
    def setUp(self):
        super().setUp()
        self.later = self.today + datetime.timedelta(days=20)
        self.response = self.apply(effective_date=self.later.isoformat())

    def run_job(self, day: datetime.date) -> dict:
        with self.captureOnCommitCallbacks(execute=True):
            return apply_due_confirmations(day)

    def test_nothing_happens_before_the_date_and_everything_on_it(self):
        self.assertEqual(self.response.data['data']['confirmation']['status'], 'scheduled')
        self.assertEqual(self.run_job(self.today), {'applied': 0, 'failed': 0, 'skipped': 0})
        self.employee.refresh_from_db()
        self.assertEqual((self.employee.employment_status, self.employee.employee_id, len(mail.outbox)), ('probation', 'FX0001', 0))
        self.assertFalse(EmployeeSalaryConfig.objects.filter(annual_ctc=CTC).exists())

        self.assertEqual(self.run_job(self.later)['applied'], 1)
        self.assertEqual(self.run_job(self.later)['applied'], 0)      # running the job again does nothing
        self.employee.refresh_from_db()
        self.assertEqual((self.employee.employment_status, self.employee.employee_id, self.employee.confirmation_date), ('confirmed', '7700001', self.later))
        self.assertEqual((EmployeeSalaryConfig.objects.get(annual_ctc=CTC).effective_from, len(mail.outbox)), (self.later, 1))

    def test_it_waits_when_the_account_of_the_person_who_scheduled_it_was_disabled(self):
        User.objects.filter(pk=self.hr.pk).update(login_disabled=True)
        self.assertEqual(self.run_job(self.later)['applied'], 0)
        self.employee.refresh_from_db()
        self.assertEqual((self.employee.employment_status, self.employee.employee_id), ('probation', 'FX0001'))
        self.assertFalse(EmployeeSalaryConfig.objects.filter(annual_ctc=CTC).exists())

    def test_a_rule_that_went_missing_keeps_it_waiting_and_says_why_once(self):
        rules = list(StatutoryConfig.objects.all())
        StatutoryConfig.objects.all().delete()
        self.run_job(self.later), self.run_job(self.later)
        waiting = EmployeeConfirmation.objects.get()
        self.assertEqual(waiting.status, 'scheduled')
        self.assertIn('No statutory rules', waiting.apply_error)
        self.assertEqual(AuditLog.objects.filter(action='employee_confirmation_not_applied').count(), 1)
        notice = Notification.objects.get(user=self.hr, title='Confirmation Could Not Take Effect')     # one, not one for every try
        self.assertEqual((notice.module, notice.reference_id), ('system', f'employee:{self.employee.employee_id}'))
        StatutoryConfig.objects.bulk_create(rules)
        self.assertEqual(self.run_job(self.later)['applied'], 1)

    def test_a_structure_that_was_removed_is_never_replaced_by_the_default(self):
        EmployeeConfirmation.objects.update(salary_structure=None)
        self.assertEqual(self.run_job(self.later)['failed'], 1)
        type(self.structure).objects.update(is_active=False)
        EmployeeConfirmation.objects.update(salary_structure=self.structure)
        self.run_job(self.later)
        self.assertIn('switched off', EmployeeConfirmation.objects.get().apply_error)

    def test_it_is_not_applied_for_somebody_who_lost_the_right(self):
        User.objects.filter(pk=self.hr.pk).update(is_active=False)
        self.assertEqual(self.run_job(self.later)['failed'], 1)

    def test_a_second_one_is_refused_until_the_first_is_cancelled(self):
        self.assertEqual(self.apply().status_code, 409)
        self.assertEqual(api(self.hr).post(self.url('confirmation/cancel/')).status_code, 200)
        self.assertEqual(self.run_job(self.later)['applied'], 0)
        self.assertEqual(self.apply().status_code, 201)


class ApplyNowTests(ConfirmationCase):
    """The effective date is still to come, but HR does not wait: everything happens today and only the salary starts on that date."""
    def setUp(self):
        super().setUp()
        self.later = self.today + datetime.timedelta(days=20)

    def assertConfirmedToday(self):
        self.employee.refresh_from_db()
        self.assertEqual((self.employee.employment_status, self.employee.employee_type, self.employee.employee_id), ('confirmed', 'Permanent', '7700001'))
        self.assertEqual(self.employee.confirmation_date, self.later)
        self.assertEqual(EmployeeSalaryConfig.objects.get(annual_ctc=CTC).effective_from, self.later)
        self.assertEqual(EmployeeIdChange.objects.get().effective_date, self.today)
        self.assertEqual((len(mail.outbox), mail.outbox[0].to), (1, [self.employee.email]))
        self.assertEqual(IssuedLetter.objects.count(), 1)

    def test_everything_happens_at_once(self):
        response = self.apply(effective_date=self.later.isoformat(), apply_now=True)
        self.assertEqual((response.status_code, response.data['data']['confirmation']['status']), (201, 'applied'))
        self.assertIn('7700001', response.data['message'])
        self.assertIn('The new salary counts from', response.data['message'])
        self.assertConfirmedToday()
        self.assertEqual(apply_due_confirmations(self.later), {'applied': 0, 'failed': 0, 'skipped': 0})   # nothing is left for the day itself

    def test_it_takes_the_place_of_a_scheduled_one(self):
        self.apply(effective_date=self.later.isoformat())
        self.assertEqual(self.apply(effective_date=self.later.isoformat(), apply_now=True).status_code, 201)
        self.assertConfirmedToday()
        self.assertEqual(sorted(EmployeeConfirmation.objects.values_list('status', flat=True)), ['applied', 'cancelled'])
        self.assertEqual(AuditLog.objects.filter(action='employee_confirmation_cancelled', user=self.hr).count(), 1)

    def test_a_refused_one_leaves_the_scheduled_one_alone(self):
        self.apply(effective_date=self.later.isoformat())
        StatutoryConfig.objects.all().delete()
        self.assertEqual(self.apply(effective_date=self.later.isoformat(), apply_now=True).status_code, 400)
        self.assertEqual(EmployeeConfirmation.objects.get().status, 'scheduled')

    def test_a_scheduled_one_is_applied_from_the_record(self):
        self.apply(effective_date=self.later.isoformat())
        for expected in (200, 404):   # the second click finds nothing waiting any more
            with self.captureOnCommitCallbacks(execute=True):
                response = api(self.hr).post(self.url('confirmation/apply-now/'))
            self.assertEqual(response.status_code, expected, response.data)
        self.assertConfirmedToday()
        self.assertEqual(AuditLog.objects.get(action='employee_confirmed').user, self.hr)

    def test_a_missing_rule_still_stops_it(self):
        self.apply(effective_date=self.later.isoformat())
        StatutoryConfig.objects.all().delete()
        response = api(self.hr).post(self.url('confirmation/apply-now/'))
        self.assertEqual(response.status_code, 400)
        self.assertIn('No statutory rules', response.data['message'])
        self.assertEqual((EmployeeConfirmation.objects.get().status, len(mail.outbox)), ('scheduled', 0))
