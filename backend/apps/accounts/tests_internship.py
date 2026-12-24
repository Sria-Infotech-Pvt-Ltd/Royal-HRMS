"""Internships: HR picks the period, the end date and warnings follow from it, nothing ends by itself, and each outcome sends both letters."""
from __future__ import annotations

from datetime import date, timedelta
from unittest import mock

from django.core.cache import cache
from django.core.mail import get_connection
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import AuditLog, EmailTemplate, User
from apps.accounts.services_internship import (
    STATUS_ENDING_SOON, STATUS_ONGOING, STATUS_OVERDUE, internship_end_date, internship_status, interns_needing_attention,
)

BRANCH = 'Test Branch'
SEND = 'apps.accounts.services_internship.send_template_email'
SMTP = 'apps.accounts.utils._get_smtp_connection'


def outbox_connection():
    return (get_connection('django.core.mail.backends.locmem.EmailBackend'), 'hr@test.invalid', None)


def _api(user):
    client = APIClient()
    client.force_authenticate(user=user)
    return client


def _intern(email='intern@example.com', joined=None, months=3, **extra):
    return make_user(email, full_name='Test Intern', employee_id=extra.pop('employee_id', 'IN1'), branch=BRANCH,
                     employee_type=User.EMPLOYMENT_TYPE_INTERN, date_of_joining=joined or timezone.localdate(),
                     internship_period_months=months, **extra)


class InternshipStatusTests(TestCase):
    def test_end_date_is_joining_date_plus_the_months_hr_chose(self):
        self.assertEqual(internship_end_date(_intern(joined=date(2026, 1, 15), months=3)), date(2026, 4, 15))
        self.assertEqual(internship_end_date(_intern('b@example.com', joined=date(2026, 1, 31), months=1, employee_id='IN2')), date(2026, 2, 28))

    def test_no_period_means_no_internship_on_record(self):
        user = _intern(months=None)
        self.assertIsNone(internship_end_date(user))
        self.assertIsNone(internship_status(user))

    def test_status_follows_the_end_date(self):
        today = timezone.localdate()
        ongoing = _intern(joined=today - timedelta(days=10), months=3)
        soon = _intern('s@example.com', joined=today - timedelta(days=80), months=3, employee_id='IN3')
        overdue = _intern('o@example.com', joined=today - timedelta(days=200), months=3, employee_id='IN4')
        self.assertEqual(internship_status(ongoing), STATUS_ONGOING)
        self.assertEqual(internship_status(soon), STATUS_ENDING_SOON)
        self.assertEqual(internship_status(overdue), STATUS_OVERDUE)

    def test_an_overdue_internship_is_only_flagged_never_closed(self):
        today = timezone.localdate()
        overdue = _intern(joined=today - timedelta(days=200), months=3)
        self.assertEqual([user.pk for user in interns_needing_attention()], [overdue.pk])
        overdue.refresh_from_db()
        self.assertEqual(overdue.internship_outcome, '')
        self.assertEqual(overdue.employee_type, User.EMPLOYMENT_TYPE_INTERN)


class InternshipActionTests(TestCase):
    def setUp(self):
        cache.clear()
        hr_role = make_role('intern_hr', permission_codenames=['employees.view', 'employees.confirm'])
        plain_role = make_role('intern_plain', permission_codenames=['employees.view'])
        self.hr = make_user('intern_hr@example.com', role=hr_role, employee_id='IH1', branch=BRANCH)
        self.plain = make_user('intern_plain@example.com', role=plain_role, employee_id='IP1', branch=BRANCH)
        self.intern = _intern(joined=timezone.localdate() - timedelta(days=90), months=3)

    def url(self, action):
        return f'/api/employees/{self.intern.employee_id}/internship/{action}/'

    def test_the_four_letters_are_seeded_and_editable(self):
        names = set(EmailTemplate.objects.filter(name__startswith='internship_').values_list('name', flat=True))
        self.assertEqual(names, {'internship_offer_letter', 'internship_completion_letter',
                                 'internship_employment_offer', 'internship_termination_letter'})

    def test_convert_makes_an_employee_and_sends_offer_and_completion_letters(self):
        with mock.patch(SEND) as send:
            response = _api(self.hr).post(self.url('convert'), {}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.intern.refresh_from_db()
        self.assertEqual(self.intern.employee_type, User.EMPLOYMENT_TYPE_PERMANENT)
        self.assertEqual(self.intern.internship_outcome, 'converted')
        self.assertEqual([call.args[1] for call in send.call_args_list], ['internship_employment_offer', 'internship_completion_letter'])
        self.assertTrue(AuditLog.objects.filter(action='internship_converted', object_id=str(self.intern.id)).exists())

    def test_end_sends_both_the_completion_and_the_termination_letter(self):
        with mock.patch(SEND) as send:
            response = _api(self.hr).post(self.url('end'), {}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.intern.refresh_from_db()
        self.assertEqual(self.intern.internship_outcome, 'ended')
        self.assertEqual(self.intern.employee_type, User.EMPLOYMENT_TYPE_INTERN)
        self.assertEqual([call.args[1] for call in send.call_args_list], ['internship_completion_letter', 'internship_termination_letter'])

    def test_a_letter_that_fails_is_reported_and_does_not_stop_the_other(self):
        with mock.patch(SEND, side_effect=[RuntimeError('smtp down'), None]):
            response = _api(self.hr).post(self.url('end'), {}, format='json')
        self.assertEqual(response.status_code, 200)
        letters = response.data['data']['letters']
        self.assertEqual([letter['is_sent'] for letter in letters], [False, True])
        self.assertIn('could not be sent', response.data['message'])

    def test_real_letters_go_out_by_email_with_the_interns_details(self):
        from django.core import mail
        with mock.patch(SMTP, outbox_connection):
            _api(self.hr).post(self.url('end'), {}, format='json')
        self.assertEqual(len(mail.outbox), 2)
        self.assertTrue(all(self.intern.email in message.to for message in mail.outbox))
        self.assertIn('Test Intern', mail.outbox[0].body)
        self.assertNotIn('{employee_name}', mail.outbox[0].body)

    def test_each_letter_email_carries_its_pdf(self):
        from django.core import mail
        with mock.patch(SMTP, outbox_connection):
            _api(self.hr).post(self.url('end'), {}, format='json')
        # The completion email carries its letter and the certificate; the termination email carries its letter.
        self.assertEqual(sorted(len(message.attachments) for message in mail.outbox), [1, 2])
        for message in mail.outbox:
            for name, content, mime in message.attachments:
                self.assertEqual(mime, 'application/pdf')
                self.assertTrue(content.startswith(b'%PDF'))

    def test_the_emailed_pdfs_are_kept_on_the_employees_record(self):
        from apps.accounts.models import IssuedLetter
        with mock.patch(SMTP, outbox_connection):
            _api(self.hr).post(self.url('end'), {}, format='json')
        kept = IssuedLetter.objects.filter(employee=self.intern)
        self.assertEqual(sorted(kept.values_list('letter_name', flat=True)), ['Internship certificate', 'Internship completion letter', 'Internship termination letter'])
        self.assertTrue(all(bytes(item.pdf).startswith(b'%PDF') and item.emailed_to == self.intern.email for item in kept))

    def test_a_mail_that_fails_leaves_no_kept_copy(self):
        from apps.accounts.models import IssuedLetter
        with mock.patch(SEND, side_effect=RuntimeError('smtp down')):
            _api(self.hr).post(self.url('end'), {}, format='json')
        self.assertEqual(IssuedLetter.objects.count(), 0)

    def test_an_archived_pdf_letter_is_not_attached(self):
        from django.core import mail
        from apps.accounts.models import LetterTemplate
        LetterTemplate.objects.filter(code='internship-completion-letter').update(is_active=False)
        with mock.patch(SMTP, outbox_connection):
            _api(self.hr).post(self.url('end'), {}, format='json')
        self.assertEqual(sorted(len(m.attachments) for m in mail.outbox), [1, 1])   # the certificate still goes with the completion email

    def test_an_archived_certificate_is_not_attached(self):
        from django.core import mail
        from apps.accounts.models import LetterTemplate
        LetterTemplate.objects.filter(code='internship-certificate').update(is_active=False)
        with mock.patch(SMTP, outbox_connection):
            _api(self.hr).post(self.url('end'), {}, format='json')
        self.assertEqual(sorted(len(m.attachments) for m in mail.outbox), [1, 1])

    def test_a_pdf_that_cannot_be_drawn_stops_that_mail_and_is_reported(self):
        from django.core import mail
        with mock.patch(SMTP, outbox_connection), mock.patch('apps.accounts.services_internship.letter_for_employee', side_effect=RuntimeError('boom')):
            response = _api(self.hr).post(self.url('end'), {}, format='json')
        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual([letter['is_sent'] for letter in response.data['data']['letters']], [False, False])

    def test_a_closed_internship_cannot_be_decided_twice(self):
        with mock.patch(SEND):
            _api(self.hr).post(self.url('end'), {}, format='json')
            again = _api(self.hr).post(self.url('convert'), {}, format='json')
        self.assertEqual(again.status_code, 400)

    def test_only_an_intern_with_a_period_can_be_decided(self):
        with mock.patch(SEND):
            employee = make_user('emp@example.com', employee_id='EM1', branch=BRANCH)
            response = _api(self.hr).post(f'/api/employees/{employee.employee_id}/internship/end/', {}, format='json')
        self.assertEqual(response.status_code, 400)

    def test_people_without_the_confirm_permission_are_refused(self):
        self.assertEqual(_api(self.plain).post(self.url('end'), {}, format='json').status_code, 403)
        self.assertEqual(_api(self.plain).get('/api/employees/internships/attention/').status_code, 403)

    def test_setting_the_period_validates_it_and_sends_the_offer_letter_once(self):
        fresh = make_user('fresh@example.com', employee_id='IN9', branch=BRANCH, employee_type=User.EMPLOYMENT_TYPE_INTERN)
        url = f'/api/employees/{fresh.employee_id}/internship/period/'
        self.assertEqual(_api(self.hr).post(url, {'months': 0}, format='json').status_code, 400)
        self.assertEqual(_api(self.hr).post(url, {'months': 'abc'}, format='json').status_code, 400)
        with mock.patch(SEND) as send:
            self.assertEqual(_api(self.hr).post(url, {'months': 6}, format='json').status_code, 200)
            self.assertEqual(_api(self.hr).post(url, {'months': 4}, format='json').status_code, 200)
        fresh.refresh_from_db()
        self.assertEqual(fresh.internship_period_months, 4)
        self.assertEqual(send.call_count, 1)

    def test_attention_list_shows_only_interns_awaiting_a_decision(self):
        today = timezone.localdate()
        _intern('late@example.com', joined=today - timedelta(days=200), months=3, employee_id='IN7')
        _intern('new@example.com', joined=today, months=6, employee_id='IN8')
        response = _api(self.hr).get('/api/employees/internships/attention/')
        self.assertEqual(response.status_code, 200)
        ids = {row['employee_id'] for row in response.data['data']['results']}
        self.assertEqual(ids, {'IN1', 'IN7'})

    def test_the_profile_carries_the_internship_summary(self):
        response = _api(self.hr).get(f'/api/employees/{self.intern.employee_id}/')
        self.assertEqual(response.status_code, 200)
        summary = response.data['data'].get('internship') or {}
        self.assertEqual(summary.get('status'), STATUS_ENDING_SOON)
        self.assertEqual(summary.get('period_months'), 3)
