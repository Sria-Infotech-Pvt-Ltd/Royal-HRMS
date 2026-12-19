"""Emailing a phone-registration code: opt-in, never loses the code on failure, never writes the code to the log or audit."""
from unittest import mock

from apps.accounts.models import AuditLog, EmailTemplate, User
from apps.accounts.utils import _redact_context
from apps.auto_attendance.tests_admin_branches import ADMIN, BranchScreenBase

SEND = 'apps.auto_attendance.services.enrollment_email.send_template_email'


class EnrollmentEmailTests(BranchScreenBase):
    def open_code(self, employee, **body):
        return self.root.post(ADMIN + f'employees/{employee.pk}/device/open-enrollment/', {'reason': 'Pilot', **body}, format='json')

    def test_no_email_is_sent_unless_asked(self):
        with mock.patch(SEND) as sender:
            data = self.open_code(self.staff[0]).json()['data']
        sender.assert_not_called()
        self.assertNotIn('emailStatus', data)
        self.assertTrue(data['enrollmentCode'])

    def test_email_goes_to_the_employee_with_the_same_code_HR_sees(self):
        with mock.patch(SEND) as sender:
            data = self.open_code(self.staff[0], sendEmail=True).json()['data']
        self.assertEqual(data['emailStatus'], 'sent')
        kwargs = sender.call_args.kwargs
        self.assertEqual(kwargs['recipient_email'], self.staff[0].email)
        self.assertEqual(kwargs['template_name'], 'smart_geo_enrollment_code')
        self.assertEqual(kwargs['context']['enrollment_code'], data['enrollmentCode'])
        self.assertEqual(kwargs['triggered_by'], self.boss)

    def test_a_failed_email_still_returns_the_code(self):
        with mock.patch(SEND, side_effect=RuntimeError('smtp down')):
            response = self.open_code(self.staff[0], sendEmail=True)
        self.assertEqual(response.status_code, 200)
        data = response.json()['data']
        self.assertEqual(data['emailStatus'], 'failed')
        self.assertTrue(data['enrollmentCode'])

    def test_an_employee_without_an_email_address_gets_no_email(self):
        User.objects.filter(pk=self.staff[0].pk).update(email='')
        with mock.patch(SEND) as sender:
            data = self.open_code(self.staff[0], sendEmail=True).json()['data']
        sender.assert_not_called()
        self.assertEqual(data['emailStatus'], 'no_email')

    def test_the_code_is_never_in_the_audit_trail(self):
        with mock.patch(SEND):
            code = self.open_code(self.staff[0], sendEmail=True).json()['data']['enrollmentCode']
        for row in AuditLog.objects.filter(action__startswith='auto_attendance_enrollment'):
            self.assertNotIn(code, str(row.changes))
        self.assertTrue(AuditLog.objects.filter(action='auto_attendance_enrollment_emailed', changes={'email_status': 'sent'}).exists())

    def test_the_code_is_redacted_in_the_email_log(self):
        self.assertEqual(_redact_context({'enrollment_code': '123456', 'employee_name': 'A'})['enrollment_code'], '[REDACTED]')

    def test_the_seeded_template_renders_the_code_and_expiry(self):
        template = EmailTemplate.objects.get(name='smart_geo_enrollment_code')
        subject, body = template.render({'employee_name': 'Asha', 'enrollment_code': 'K7Q2-M9XD', 'expires_at': '19-12-2026 18:00', 'company_name': 'Acme'})
        self.assertIn('Acme', subject)
        self.assertIn('K7Q2-M9XD', body)
        self.assertIn('19-12-2026 18:00', body)
