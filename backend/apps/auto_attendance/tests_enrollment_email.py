"""Emailing a phone-registration code: opt-in, never loses the code on failure, never writes the code to the log or audit."""
import uuid
from unittest import mock

from apps.accounts.models import AuditLog, EmailTemplate, User
from apps.accounts.utils import _redact_context
from apps.auto_attendance.models import AutoDeviceRegistry
from apps.auto_attendance.services import admin_branch_ops, device_lifecycle
from apps.auto_attendance.services.eligibility import current_row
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


class BulkTurnOnWithCodesTests(BranchScreenBase):
    def turn_on(self, ids, **extra):
        body = {'isEnabled': True, 'employeeIds': [str(i) for i in ids], 'reason': 'Pilot', 'sendCodes': True, **extra}
        return self.root.post(ADMIN + f'branches/{self.branch.pk}/eligibility/bulk/', body, format='json')

    def test_everyone_without_a_phone_is_switched_on_and_emailed_a_code(self):
        with mock.patch(SEND) as sender:
            data = self.turn_on([person.pk for person in self.staff]).json()['data']
        self.assertEqual((data['updated'], data['codesEmailed'], data['codesSkipped'], data['codesNeedYou']), (3, 3, 0, 0))
        self.assertEqual(sender.call_count, 3)
        self.assertEqual({call.kwargs['recipient_email'] for call in sender.call_args_list}, {person.email for person in self.staff})

    def test_no_code_is_ever_returned_in_the_bulk_answer(self):
        codes = []
        with mock.patch(SEND, side_effect=lambda **kwargs: codes.append(kwargs['context']['enrollment_code'])):
            response = self.turn_on([person.pk for person in self.staff])
        self.assertEqual(len(codes), 3)
        for code in codes:
            self.assertNotIn(code, response.content.decode())
        self.assertNotIn('enrollmentCode', response.content.decode())

    def test_someone_who_already_has_a_phone_gets_no_code(self):
        registry = device_lifecycle.get_registry(self.staff[0])
        AutoDeviceRegistry.objects.filter(pk=registry.pk).update(state=AutoDeviceRegistry.STATE_ACTIVE)
        with mock.patch(SEND) as sender:
            data = self.turn_on([person.pk for person in self.staff]).json()['data']
        self.assertEqual((data['codesEmailed'], data['codesSkipped']), (2, 1))
        self.assertNotIn(self.staff[0].email, {call.kwargs['recipient_email'] for call in sender.call_args_list})

    def test_pressing_it_twice_does_not_cancel_the_codes_just_sent(self):
        ids = [person.pk for person in self.staff]
        with mock.patch(SEND) as sender:
            self.turn_on(ids)
            second = self.turn_on(ids).json()['data']
        self.assertEqual(sender.call_count, 3)
        self.assertEqual((second['codesEmailed'], second['codesSkipped'], second['unchanged']), (0, 3, 3))

    def test_a_failed_email_still_switches_the_person_on_and_is_reported(self):
        with mock.patch(SEND, side_effect=RuntimeError('smtp down')):
            data = self.turn_on([self.staff[0].pk]).json()['data']
        self.assertEqual((data['updated'], data['codesEmailed'], data['codesNeedYou']), (1, 0, 1))
        self.assertEqual(data['results'][0]['codeStatus'], 'email_failed')
        self.assertTrue(current_row(self.staff[0].pk).is_enabled)

    def test_an_employee_with_no_email_address_is_reported(self):
        User.objects.filter(pk=self.staff[0].pk).update(email='')
        with mock.patch(SEND) as sender:
            data = self.turn_on([self.staff[0].pk]).json()['data']
        sender.assert_not_called()
        self.assertEqual(data['results'][0]['codeStatus'], 'no_email')

    def test_a_person_who_could_not_be_switched_on_gets_no_code(self):
        with mock.patch(SEND) as sender:
            data = self.turn_on([self.outsider.pk]).json()['data']
        sender.assert_not_called()
        self.assertEqual((data['failed'], data['codesEmailed']), (1, 0))
        self.assertNotIn('codeStatus', data['results'][0])

    def test_codes_cannot_be_asked_for_when_switching_off(self):
        response = self.turn_on([self.staff[0].pk], isEnabled=False)
        self.assertEqual(response.status_code, 400)

    def test_more_than_the_limit_is_refused_and_nothing_changes(self):
        too_many = [uuid.uuid4() for _ in range(admin_branch_ops.MAX_CODE_EMAILS + 1)]
        with mock.patch(SEND) as sender:
            response = self.turn_on(too_many)
        self.assertEqual(response.status_code, 400)
        sender.assert_not_called()

    def test_without_the_option_nothing_is_emailed(self):
        with mock.patch(SEND) as sender:
            data = self.turn_on([self.staff[0].pk], sendCodes=False).json()['data']
        sender.assert_not_called()
        self.assertNotIn('codesEmailed', data)


class PhoneCodeRequestTests(BranchScreenBase):
    URL = '/api/attendance/auto/device/request-code/'

    def employee_client(self, employee):
        from rest_framework.test import APIClient
        client = APIClient()
        client.force_authenticate(employee)
        return client

    def switch_on(self, employee):
        self.assertEqual(self.bulk(self.root, self.branch, [employee.pk]).status_code, 200)

    def listed(self, employee):
        rows = self.root.get(ADMIN + f'branches/{self.branch.pk}/employees/').json()['data']['results']
        return next(row for row in rows if row['employeeId'] == str(employee.pk))

    def test_request_reaches_HR_and_issues_no_code(self):
        person = self.staff[0]
        self.switch_on(person)
        with mock.patch(SEND) as sender:
            response = self.employee_client(person).post(self.URL, {'reason': '  Lost my phone on the bus  '}, format='json')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['data']['status'], 'requested')
        sender.assert_not_called()
        self.assertFalse(AutoDeviceRegistry.objects.filter(employee=person).exclude(enrollment_code_hash='').exists())
        row = self.listed(person)
        self.assertIsNotNone(row['codeRequestedAt'])
        self.assertEqual(row['codeRequestReason'], 'Lost my phone on the bus')
        entry = AuditLog.objects.get(action='auto_attendance_phone_code_requested', object_id=str(person.pk))
        self.assertEqual(entry.changes, {'reason': 'Lost my phone on the bus'})

    def test_rows_without_a_request_show_no_reason(self):
        self.switch_on(self.staff[0])
        self.assertIsNone(self.listed(self.staff[0])['codeRequestReason'])

    def test_the_reason_is_required_and_bounded(self):
        person = self.staff[0]
        self.switch_on(person)
        client = self.employee_client(person)
        for body in ({}, {'reason': ''}, {'reason': '   '}, {'reason': 'ab'}, {'reason': ' a '}, {'reason': 'x' * 301}):
            response = client.post(self.URL, body, format='json')
            self.assertEqual(response.status_code, 400, body)
            self.assertEqual(response.json()['code'] if 'code' in response.json() else 'INVALID_REQUEST', 'INVALID_REQUEST')
        self.assertEqual(client.post(self.URL, {'reason': 'x' * 300}, format='json').status_code, 200)
        self.assertEqual(AuditLog.objects.filter(action='auto_attendance_phone_code_requested', object_id=str(person.pk)).count(), 1)

    def test_an_extra_field_is_refused(self):
        person = self.staff[0]
        self.switch_on(person)
        response = self.employee_client(person).post(self.URL, {'reason': 'Lost phone', 'employeeId': 'x'}, format='json')
        self.assertEqual(response.status_code, 400)
        self.assertFalse(AuditLog.objects.filter(action='auto_attendance_phone_code_requested').exists())

    def test_asking_twice_keeps_one_request_and_the_first_reason(self):
        person = self.staff[0]
        self.switch_on(person)
        client = self.employee_client(person)
        client.post(self.URL, {'reason': 'Lost phone'}, format='json')
        second = client.post(self.URL, {'reason': 'Different reason'}, format='json').json()
        self.assertEqual(second['data']['status'], 'already_requested')
        self.assertEqual(AuditLog.objects.filter(action='auto_attendance_phone_code_requested', object_id=str(person.pk)).count(), 1)
        self.assertEqual(self.listed(person)['codeRequestReason'], 'Lost phone')

    def test_giving_a_code_closes_the_request_and_a_new_one_can_follow(self):
        person = self.staff[0]
        self.switch_on(person)
        client = self.employee_client(person)
        client.post(self.URL, {'reason': 'Lost phone'}, format='json')
        self.root.post(ADMIN + f'employees/{person.pk}/device/open-enrollment/', {'reason': 'Lost phone'}, format='json')
        self.assertIsNone(self.listed(person)['codeRequestedAt'])
        self.assertIsNone(self.listed(person)['codeRequestReason'])
        self.assertEqual(client.post(self.URL, {'reason': 'Lost it again'}, format='json').json()['data']['status'], 'requested')

    def test_someone_not_switched_on_is_told_to_contact_HR(self):
        response = self.employee_client(self.staff[1]).post(self.URL, {'reason': 'Lost phone'}, format='json')
        self.assertEqual(response.status_code, 403)
        self.assertIn('contact HR', response.json()['message'])

    def test_unknown_fields_and_anonymous_callers_are_refused(self):
        from rest_framework.test import APIClient
        person = self.staff[0]
        self.switch_on(person)
        self.assertEqual(self.employee_client(person).post(self.URL, {'employeeId': 'x', 'reason': 'Lost phone'}, format='json').status_code, 400)
        self.assertIn(APIClient().post(self.URL, {}, format='json').status_code, (401, 403))
