"""Issuing a PDF letter to an employee from their record."""
from unittest import mock

from django.core import mail
from django.core.mail import get_connection
from django.test import TestCase
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import AuditLog, IssuedLetter, LetterTemplate

SMTP = 'apps.accounts.utils._get_smtp_connection'


def outbox_connection():
    return (get_connection('django.core.mail.backends.locmem.EmailBackend'), 'hr@test.invalid', None)


def _api(user):
    client = APIClient()
    client.force_authenticate(user=user)
    return client


class IssueLetterTests(TestCase):
    def setUp(self):
        role = make_role('letter_hr', permission_codenames=['employees.edit', 'employees.view', 'payroll.view'])
        self.hr = make_user('hr.letters@example.com', role=role, full_name='HR Person', employee_id='H1', branch='B1')
        self.employee = make_user('staff.letters@example.com', full_name='Asha Verma', employee_id='E1', branch='B1', designation='Developer')
        self.base = f'/api/employees/{self.employee.employee_id}/letters/'

    def test_lists_what_can_be_issued_and_what_was(self):
        data = _api(self.hr).get(self.base).data['data']
        self.assertIn('appointment-letter', [item['code'] for item in data['available']])
        self.assertEqual(data['results'], [])

    def test_preview_returns_a_pdf_and_records_nothing(self):
        response = _api(self.hr).post(f'{self.base}relieving-letter/preview/', {'values': {'last_working_date': '2026-11-30'}}, format='json')
        self.assertEqual(response['Content-Type'], 'application/pdf')
        self.assertTrue(response.content.startswith(b'%PDF'))
        self.assertEqual(IssuedLetter.objects.count(), 0)

    def test_issue_keeps_the_exact_pdf_and_it_survives_later_edits(self):
        response = _api(self.hr).post(f'{self.base}relieving-letter/issue/', {}, format='json')
        self.assertEqual(response.status_code, 201)
        record = IssuedLetter.objects.get()
        kept = bytes(record.pdf)
        LetterTemplate.objects.filter(code='relieving-letter').update(data={'blocks': []})
        download = _api(self.hr).get(f'{self.base}issued/{record.pk}/')
        self.assertEqual(download.content, kept)
        self.assertTrue(AuditLog.objects.filter(action='letter_issued', module='employees').exists())

    def test_email_goes_out_with_the_pdf(self):
        with mock.patch(SMTP, outbox_connection):
            response = _api(self.hr).post(f'{self.base}relieving-letter/issue/', {'send_email': True}, format='json')
        self.assertTrue(response.data['data']['emailed'])
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].attachments[0][2], 'application/pdf')
        self.assertIn(self.employee.email, mail.outbox[0].to)

    def test_a_failed_email_still_keeps_the_letter_and_says_so(self):
        with mock.patch('apps.accounts.services_letter_issue.send_template_email', side_effect=RuntimeError('smtp down')):
            response = _api(self.hr).post(f'{self.base}relieving-letter/issue/', {'send_email': True}, format='json')
        self.assertEqual(response.status_code, 201)
        self.assertFalse(response.data['data']['emailed'])
        self.assertIn('smtp down', response.data['data']['email_problem'])
        self.assertEqual(IssuedLetter.objects.count(), 1)

    def test_people_without_permission_are_refused(self):
        plain = make_user('plain.letters@example.com', full_name='Plain', employee_id='P1', branch='B1')
        self.assertEqual(_api(plain).get(self.base).status_code, 403)
        self.assertEqual(_api(plain).post(f'{self.base}relieving-letter/issue/', {}, format='json').status_code, 403)

    def test_a_letter_with_salary_needs_payroll_access(self):
        role = make_role('letter_hr_nosalary', permission_codenames=['employees.edit', 'employees.view'])
        hr = make_user('hr.nosalary@example.com', role=role, full_name='HR2', employee_id='H2', branch='B1')
        self.assertEqual(_api(hr).post(f'{self.base}appointment-letter/issue/', {}, format='json').status_code, 403)
        self.assertNotIn('appointment-letter', [item['code'] for item in _api(hr).get(self.base).data['data']['available']])

    def test_bad_date_is_refused(self):
        response = _api(self.hr).post(f'{self.base}relieving-letter/issue/', {'values': {'last_working_date': 'soon'}}, format='json')
        self.assertEqual(response.status_code, 400)

    def test_another_employees_letter_cannot_be_downloaded_through_this_one(self):
        other = make_user('other.letters@example.com', full_name='Other', employee_id='E2', branch='B1')
        record = IssuedLetter.objects.create(employee=other, letter_name='X', file_name='x.pdf', pdf=b'%PDF-1')
        self.assertEqual(_api(self.hr).get(f'{self.base}issued/{record.pk}/').status_code, 404)
