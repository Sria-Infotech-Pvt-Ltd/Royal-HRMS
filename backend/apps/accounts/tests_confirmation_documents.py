"""Confirming after probation: the offer letter and the internship certificate. Whose details they carry, when each one is sent, and that
neither can stop the confirmation. Made-up people and a test mailbox."""
from __future__ import annotations

import datetime
import threading
from unittest import mock

from django.core import mail

from apps.accounts import services_confirmation
from apps.accounts.models import AuditLog, EmployeeConfirmation, EmployeeProfile, IssuedLetter, LetterTemplate, User
from apps.accounts.services_confirmation import apply_due_confirmations
from apps.accounts.testing_confirmation import ConfirmationCase, api, text_of


class LetterContentTests(ConfirmationCase):
    def letter_text(self, employee: User | None = None, **changes) -> str:
        mail.outbox.clear()
        self.apply(employee, **changes)
        return text_of(mail.outbox[0].attachments[0][1])     # the offer letter goes first

    def test_the_offer_letter_carries_this_persons_details_and_payrolls_figures(self):
        EmployeeProfile.objects.update_or_create(user=self.employee, defaults={
            'salutation': 'Ms.', 'current_address': '12 Sample Street,', 'current_district': 'Hyderabad', 'current_pin_code': '500001'})
        text = self.letter_text()
        for expected in ('Dear Ms. Asha Verma', 'position of Developer', '7700001', '12 Sample Street, Hyderabad, 500001', 'INR 7,20,000',
                         'Basic INR 24,000.00', 'HRA INR 9,600.00', 'Total Earnings INR 60,000.00',
                         'WELCOME TO', 'APPOINTMENT LETTER', 'ANNEXURE I ', 'ANNEXURE II ', 'ANNEXURE III ', 'ANNEXURE IV'):
            with self.subTest(expected=expected):
                self.assertIn(expected, text)
        self.assertNotRegex(text, r'\{[a-z_]+\}')          # nothing left unfilled
        self.assertNotIn('Band', text)                      # no band on this position: the row is left out, not printed empty

    def test_each_person_gets_their_own_letter(self):
        intern = self.intern()
        first, second = self.letter_text(annual_ctc='720000'), self.letter_text(intern, annual_ctc='360000')
        self.assertIn('Asha Verma', first)
        self.assertIn('Ravi Kumar', second)
        self.assertIn('INR 3,60,000', second)
        self.assertNotIn('Asha Verma', second)
        self.assertNotIn('7,20,000', second)
        certificate = text_of(mail.outbox[1].attachments[0][1])
        self.assertIn('Ravi Kumar', certificate)
        self.assertIn('Design Intern', certificate)
        self.assertNotIn('INR', certificate)


    def test_issue_letter_prints_the_same_two_documents_from_the_templates(self):
        intern = self.intern(period=None)
        start, end = self.today - datetime.timedelta(days=400), self.today - datetime.timedelta(days=220)
        self.apply(intern, internship_start=start.isoformat(), internship_end=end.isoformat())
        intern.refresh_from_db()

        def printed(code: str, employee: User) -> str:
            return text_of(api(self.hr).post(self.url(f'letters/{code}/preview/', employee), {}, format='json').content)
        letter = printed('confirmation-letter', intern)
        for expected in ('INR 7,20,000.00', '7700001', 'Total Earnings INR 60,000.00', self.today.strftime('%d %B %Y')):
            self.assertIn(expected, letter)
        certificate = printed('internship-certificate', intern)
        self.assertIn(start.strftime('%d %B %Y'), certificate)
        self.assertIn(end.strftime('%d %B %Y'), certificate)
        self.assertNotIn('INR', certificate)
        self.assertNotIn('7,20,000', printed('confirmation-letter', self.employee))     # not confirmed: nothing of somebody else's


class InternshipTests(ConfirmationCase):
    def test_a_completed_internship_adds_the_certificate_with_its_own_dates(self):
        intern = self.intern()
        response = self.apply(intern)
        self.assertEqual(response.status_code, 201, response.data)
        confirmation = EmployeeConfirmation.objects.get()
        self.assertEqual((confirmation.internship_start, confirmation.internship_role), (intern.date_of_joining, 'Design Intern'))
        self.assertLess(confirmation.internship_end, self.today)
        self.assertEqual(self.mailed(), [('Offer letter', 1), ('Internship certificate', 1)])
        self.assertEqual(set(confirmation.letters.values_list('template__code', 'has_salary')), {('confirmation-letter', True), ('internship-certificate', False)})
        intern.refresh_from_db()
        self.assertEqual((intern.employee_type, intern.internship_outcome), ('Permanent', 'converted'))

    def test_no_internship_record_means_no_certificate(self):
        self.apply()
        self.assertFalse(EmployeeConfirmation.objects.get().has_internship)
        self.assertEqual(IssuedLetter.objects.count(), 1)

    def test_an_intern_without_internship_dates_is_confirmed_without_a_certificate_and_hr_is_told(self):
        intern = self.intern(period=None)
        User.objects.filter(pk=intern.pk).update(employment_status='confirmed')
        plan = api(self.hr).post(self.url('confirmation/preview/', intern), self.body(), format='json').data['data']
        self.assertEqual((plan['problems'], plan['documents'], plan['employee']['employment_status']), ([], ['letter'], 'confirmed'))
        details = api(self.hr).get(self.url('confirmation/', intern)).data['data']
        self.assertEqual((details['needs_internship_dates'], details['date_of_joining']), (True, intern.date_of_joining))
        self.assertEqual(self.apply(intern).status_code, 201)
        self.assertEqual(IssuedLetter.objects.count(), 1)

    def dates(self, start_days_ago: int = 400, end_days_ago: int = 220) -> dict:
        return {'internship_start': (self.today - datetime.timedelta(days=start_days_ago)).isoformat(),
                'internship_end': (self.today - datetime.timedelta(days=end_days_ago)).isoformat()}

    def test_dates_typed_in_by_hr_give_the_certificate(self):
        intern = self.intern(period=None)
        self.assertEqual(self.apply(intern, **self.dates()).status_code, 201)
        confirmation = EmployeeConfirmation.objects.get()
        self.assertEqual(confirmation.internship_dates, tuple(self.today - datetime.timedelta(days=days) for days in (400, 220)))
        self.assertEqual(self.mailed(), [('Offer letter', 1), ('Internship certificate', 1)])
        self.assertEqual(AuditLog.objects.get(action='employee_confirmed').changes['internship_dates_entered'],
                         {'from': self.dates()['internship_start'], 'to': self.dates()['internship_end']})

    def test_impossible_or_half_filled_dates_are_refused(self):
        intern = self.intern(period=None)
        for dates, words in (
            (self.dates(200, 300), 'must end after it starts'), (self.dates(100, -10), 'over by the effective date'),
            (self.dates(2000, 100), 'at most 24 months'), ({'internship_start': self.dates()['internship_start']}, 'Enter both internship dates'),
            ({'internship_start': 'yesterday', 'internship_end': 'today'}, 'YYYY-MM-DD'),
        ):
            with self.subTest(words=words):
                response = self.apply(intern, **dates)
                self.assertEqual(response.status_code, 400)
                self.assertIn(words, response.data['message'])
        self.assertFalse(EmployeeConfirmation.objects.exists() or mail.outbox)

    def test_typed_dates_never_replace_the_ones_on_record_or_invent_an_internship(self):
        intern = self.intern()
        self.assertFalse(api(self.hr).get(self.url('confirmation/', intern)).data['data']['needs_internship_dates'])
        self.apply(intern, **self.dates(900, 800))
        self.assertEqual(EmployeeConfirmation.objects.get().internship_start, intern.date_of_joining)
        self.apply(**self.dates())                       # a contract employee who never was an intern
        self.assertFalse(EmployeeConfirmation.objects.get(employee=self.employee).has_internship)

    def test_typed_dates_are_kept_for_a_scheduled_confirmation(self):
        intern, later = self.intern(period=None), self.today + datetime.timedelta(days=5)
        self.apply(intern, effective_date=later.isoformat(), **self.dates())
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(apply_due_confirmations(later)['applied'], 1)
        self.assertEqual(self.mailed(), [('Offer letter', 1), ('Internship certificate', 1)])

    def test_an_internship_that_was_ended_or_is_still_running(self):
        intern = self.intern(months_ago=2)
        self.assertIn('internship runs until', self.apply(intern).data['message'])
        User.objects.filter(pk=intern.pk).update(internship_outcome='ended', employee_type='Contract')
        self.assertEqual(self.apply(intern).status_code, 201)
        self.assertFalse(EmployeeConfirmation.objects.get().has_internship)

    def test_a_certificate_with_a_last_day_still_to_come_is_mentioned(self):
        intern, later = self.intern(months_ago=2, period=3), self.today + datetime.timedelta(days=60)
        plan = api(self.hr).post(self.url('confirmation/preview/', intern), self.body(effective_date=later.isoformat()), format='json').data['data']
        self.assertEqual((plan['problems'], plan['documents']), ([], ['letter', 'certificate']))
        self.assertIn('which is still to come', ' '.join(plan['warnings']))

    def test_a_converted_intern_whose_joining_date_was_moved_gets_no_wrong_certificate(self):
        intern = self.intern()
        User.objects.filter(pk=intern.pk).update(
            employee_type='Permanent', internship_outcome='converted', internship_outcome_date=self.today - datetime.timedelta(days=30),
            date_of_joining=self.today - datetime.timedelta(days=30))
        self.assertTrue(api(self.hr).get(self.url('confirmation/', intern)).data['data']['needs_internship_dates'])
        self.apply(intern)
        self.assertEqual(list(IssuedLetter.objects.values_list('template__code', flat=True)), ['confirmation-letter'])


class SwitchedOffTests(ConfirmationCase):
    """Whether a document is switched on never stops a confirmation: one that is off is left out, and HR is told."""
    def switch(self, code: str, is_on: bool) -> None:
        LetterTemplate.objects.filter(code=code).update(is_active=is_on)

    def preview(self, employee=None) -> dict:
        return api(self.hr).post(self.url('confirmation/preview/', employee), self.body(), format='json').data['data']

    def test_the_offer_letter_is_on_from_the_start(self):
        plan = self.preview()
        self.assertEqual((plan['problems'], plan['documents']), ([], ['letter']))
        self.assertNotIn('switched off', ' '.join(plan['warnings']))
        self.assertTrue(LetterTemplate.objects.get(code='confirmation-letter').is_active)

    def test_one_that_is_off_is_left_out_and_sent_once_it_is_on_again(self):
        intern = self.intern()
        self.switch('internship-certificate', False)
        plan = self.preview(intern)
        self.assertEqual((plan['problems'], plan['documents']), ([], ['letter']))
        self.assertIn('internship certificate was switched off', ' '.join(plan['warnings']))
        self.assertEqual(self.apply(intern).status_code, 201)
        self.assertEqual(self.mailed(), [('Offer letter', 1)])
        self.switch('internship-certificate', True)
        intern.refresh_from_db()
        self.assertEqual(api(self.hr).post(self.url('confirmation/resend/', intern)).status_code, 200)
        self.assertEqual(self.mailed(), [('Offer letter', 1), ('Internship certificate', 1)])     # only what was missing

    def test_without_any_document_the_employee_is_still_confirmed(self):
        self.switch('confirmation-letter', False)
        self.assertEqual(self.apply().status_code, 201)
        confirmation = EmployeeConfirmation.objects.get()
        self.assertEqual((confirmation.status, confirmation.email_state, len(mail.outbox)), ('applied', 'failed', 0))
        self.assertIn('switched off', confirmation.email_error)


class BackgroundTests(ConfirmationCase):
    def test_the_letters_are_sent_on_a_thread_of_their_own_that_closes_its_connection(self):
        mock.patch.stopall()                                  # the real one, not the in-place version the other tests use
        ran_on, closed = [], []
        with mock.patch.object(services_confirmation, 'connection') as connection:
            connection.close.side_effect = lambda: closed.append(threading.current_thread().name)
            services_confirmation._in_background(lambda: ran_on.append(threading.current_thread().name))
            for thread in [item for item in threading.enumerate() if item.name == 'confirmation-letters']:
                thread.join(timeout=5)
        self.assertEqual((ran_on, closed), (['confirmation-letters'], ['confirmation-letters']))

    def test_a_crash_while_sending_does_not_undo_the_confirmation(self):
        with mock.patch('apps.accounts.services_confirmation_delivery.deliver', side_effect=RuntimeError('salary 720000')):
            with self.assertLogs('apps.accounts.services_confirmation', 'ERROR') as logs:
                self.assertEqual(self.apply().status_code, 201)
        self.assertNotIn('720000', ' '.join(logs.output))
        self.assertEqual(EmployeeConfirmation.objects.get().email_state, 'waiting')      # the hourly job sends them
