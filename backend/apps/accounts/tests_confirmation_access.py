"""Confirmation: who may do what, the live preview, the documents, failing e-mail and Resend, and what else follows the employee ID."""
from __future__ import annotations

import datetime
import uuid
from unittest import mock

from django.core import mail
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import AuditLog, EmployeeCodeSeries, EmployeeConfirmation, IssuedLetter, LetterTemplate, User
from apps.accounts.models_personnel_action import PersonnelActionRequest
from apps.accounts.services_confirmation_delivery import deliver, retry_undelivered
from apps.accounts.services_letter import save_template
from apps.accounts.testing_confirmation import ALL_RIGHTS, SMTP, ConfirmationCase, api, broken_mailbox, text_of
from apps.accounts.testing_confirmation import test_mailbox as testing_mailbox
from apps.notifications.models import Notification


class PermissionTests(ConfirmationCase):
    PATHS = ('confirm/', 'confirmation/preview/', 'confirmation/documents/letter/preview/', 'confirmation/resend/', 'confirmation/cancel/',
             'confirmation/apply-now/')

    def assertAllRefused(self, client: APIClient, status_code: int):
        for path in self.PATHS:
            with self.subTest(path=path):
                self.assertEqual(client.post(self.url(path), self.body(), format='json').status_code, status_code)
        self.employee.refresh_from_db()
        self.assertEqual(self.employee.employment_status, 'probation')

    def test_no_login(self):
        self.assertAllRefused(APIClient(), 401)
        self.assertEqual(APIClient().get(self.url('confirmation/')).status_code, 401)
        self.assertEqual(APIClient().get('/api/me/letters/').status_code, 401)

    def test_no_right_to_confirm(self):
        payroll_only = self.person('pay', ['employees.view', 'payroll.view', 'payroll.edit'])
        self.assertAllRefused(api(payroll_only), 403)
        self.assertEqual(api(payroll_only).get(self.url('confirmation/')).status_code, 403)

    def test_the_right_to_confirm_without_access_to_salaries(self):
        branch_hr = self.person('nopay', ['employees.view', 'employees.edit', 'employees.confirm'])
        self.assertAllRefused(api(branch_hr), 403)
        data = api(branch_hr).get(self.url('confirmation/')).data['data']
        self.assertEqual((data['can_apply'], data['structures']), (False, []))
        self.apply()
        self.employee.refresh_from_db()
        self.assertNotIn('annual_ctc', api(branch_hr).get(self.url('confirmation/')).data['data']['confirmation'])
        letter = IssuedLetter.objects.get()
        for user in (branch_hr, self.hr):      # nothing is kept on the record, so there is nothing to open
            self.assertEqual(api(user).get(self.url(f'letters/issued/{letter.pk}/')).status_code, 404)
            self.assertEqual(api(user).get(self.url('letters/')).data['data']['results'], [])
        preview = self.url('letters/confirmation-letter/preview/')
        self.assertEqual(api(branch_hr).post(preview, {}, format='json').status_code, 403)     # it shows the salary
        self.assertEqual(api(self.hr).post(preview, {}, format='json').status_code, 200)

    def test_somebody_from_another_branch(self):
        other = self.person('other', ALL_RIGHTS, branch=self.branch_b.branch_name)
        self.assertAllRefused(api(other), 404)
        self.assertEqual(api(other).get(self.url('confirmation/')).status_code, 404)

    def test_nobody_confirms_themselves(self):
        User.objects.filter(pk=self.hr.pk).update(employment_status='probation', designation='HR')
        self.hr.refresh_from_db()
        self.assertEqual(self.apply(self.hr).status_code, 403)
        own = f'/api/employees/{self.hr.employee_id}/confirm/'
        for reason in ('other', '', 'extended_probation'):
            self.assertEqual(api(self.hr).post(own, {'reason': reason}, format='json').status_code, 403, reason)
        self.hr.refresh_from_db()
        self.assertEqual(self.hr.employment_status, 'probation')
        EmployeeConfirmation.objects.create(request_key=uuid.uuid4(), employee=self.hr, effective_date=self.today, annual_ctc=1, created_by=self.employee)
        self.assertEqual(api(self.hr).post(self.url('confirmation/apply-now/', self.hr)).status_code, 403)


class PreviewTests(ConfirmationCase):
    def preview(self, employee=None, **changes):
        return api(self.hr).post(self.url('confirmation/preview/', employee), self.body(**changes), format='json')

    def test_the_breakup_is_payrolls_own_and_nothing_is_saved(self):
        data = self.preview().data['data']
        self.assertEqual((data['problems'], data['documents'], data['gets_new_id']), ([], ['letter'], True))
        self.assertEqual({row['label']: row['monthly'] for row in data['breakup']['earnings']}, {'Basic': 24000, 'HRA': 9600, 'Special Allowance': 26400})
        self.assertFalse(EmployeeConfirmation.objects.exists() or AuditLog.objects.filter(module='employees').exists())

    def test_every_problem_is_listed_together(self):
        EmployeeCodeSeries.objects.filter(employment_type='Permanent').delete()
        User.objects.filter(pk=self.employee.pk).update(designation='')
        problems = ' '.join(self.preview().data['data']['problems'])
        self.assertIn('no position', problems)
        self.assertIn('series is not set up', problems)

    def test_the_documents_can_be_read_before_applying(self):
        url = self.url('confirmation/documents/letter/preview/')
        response = api(self.hr).post(url, self.body(), format='json')
        self.assertTrue(response.content.startswith(b'%PDF'))
        self.assertEqual(response['Cache-Control'], 'no-store')
        self.assertEqual(api(self.hr).post(self.url('confirmation/documents/certificate/preview/'), self.body(), format='json').status_code, 400)
        intern = self.intern()
        certificate = api(self.hr).post(self.url('confirmation/documents/certificate/preview/', intern), self.body(), format='json')
        self.assertTrue(certificate.content.startswith(b'%PDF'))
        self.assertFalse(IssuedLetter.objects.exists())

    def test_the_dialog_gets_its_choices(self):
        data = api(self.hr).get(self.url('confirmation/')).data['data']
        self.assertEqual((data['can_apply'], data['designation'], data['default_structure']), (True, 'Developer', str(self.structure.pk)))
        self.assertIsNone(data['confirmation'])


class DeliveryTests(ConfirmationCase):
    def fail_first(self) -> EmployeeConfirmation:
        with mock.patch(SMTP, broken_mailbox), self.assertLogs('apps.accounts.services_confirmation_delivery', 'ERROR') as logs:
            self.assertEqual(self.apply().status_code, 201)     # the confirmation itself stands
        self.assertNotIn('staff@example.com', ' '.join(logs.output))
        self.employee.refresh_from_db()
        return EmployeeConfirmation.objects.get()

    def test_a_failed_email_keeps_the_confirmation(self):
        confirmation = self.fail_first()
        self.assertEqual((confirmation.status, confirmation.email_state, self.employee.employment_status), ('applied', 'failed', 'confirmed'))
        self.assertIn('could not be sent', confirmation.email_error)
        self.assertEqual((IssuedLetter.objects.count(), len(mail.outbox)), (1, 0))
        notice = Notification.objects.get(user=self.hr, title='Confirmation Letters Not Sent')
        self.assertEqual((notice.module, notice.reference_id), ('system', f'employee:{self.employee.employee_id}'))   # opens the employee, not HR's own page

    def test_resend_draws_the_letter_from_the_template_as_it_is_now(self):
        self.fail_first()
        earlier = timezone.now() - datetime.timedelta(days=40)
        EmployeeConfirmation.objects.update(applied_at=earlier)
        template = LetterTemplate.objects.get(code='confirmation-letter')
        save_template(template, {'blocks': [{'id': 'b1', 'type': 'paragraph', 'props': {'html': '<p>New wording, {letter_date}, {annual_ctc}, {employee_id}</p>'}}]}, self.hr)
        response = api(self.hr).post(self.url('confirmation/resend/'))
        self.assertEqual((response.status_code, response.data['data']['email_state']), (200, 'sent'))
        self.assertEqual(IssuedLetter.objects.count(), 1)
        text = text_of(mail.outbox[0].attachments[0][1])
        self.assertIn(f"New wording, {timezone.localdate(earlier).strftime('%d %B %Y')}, INR 7,20,000.00, 7700001", text)     # the day it was given, not today
        entry = AuditLog.objects.filter(action='confirmation_letters_sent').get()
        self.assertEqual((entry.user, entry.changes['resent_by_hand']), (self.hr, True))

    def test_a_letter_that_went_out_is_not_sent_again_when_the_next_one_failed(self):
        intern, working = self.intern(), testing_mailbox()
        with mock.patch(SMTP, side_effect=[working, ConnectionError('gone')]), self.assertLogs('apps.accounts.services_confirmation_delivery', 'ERROR'):
            self.apply(intern)
        self.assertEqual((self.mailed(), EmployeeConfirmation.objects.get().email_state), ([('Offer letter', 1)], 'failed'))
        self.assertEqual(retry_undelivered(timezone.now() + datetime.timedelta(hours=1)), {'sent': 1, 'failed': 0})
        both = [('Offer letter', 1), ('Internship certificate', 1)]
        self.assertEqual((self.mailed(), EmployeeConfirmation.objects.get().email_state), (both, 'sent'))
        self.assertEqual(IssuedLetter.objects.exclude(emailed_to=intern.email).count(), 0)
        intern.refresh_from_db()
        self.assertEqual(api(self.hr).post(self.url('confirmation/resend/', intern)).status_code, 200)     # all went out before: HR wants all of them again
        self.assertEqual(self.mailed(), both + both)

    def test_it_is_tried_again_by_itself_until_it_is_sent(self):
        confirmation = self.fail_first()
        now = timezone.now()
        self.assertEqual(retry_undelivered(now), {'sent': 0, 'failed': 0})                       # too early
        self.assertEqual(retry_undelivered(now + datetime.timedelta(hours=1)), {'sent': 1, 'failed': 0})
        self.assertEqual(retry_undelivered(now + datetime.timedelta(hours=9)), {'sent': 0, 'failed': 0})
        self.assertIsNone(deliver(confirmation.pk))                                              # a late queued job sends nothing twice
        self.assertEqual(len(mail.outbox), 1)

    def test_it_gives_up_after_five_tries(self):
        confirmation = self.fail_first()
        with mock.patch(SMTP, broken_mailbox):
            for hours in range(1, 60):
                EmployeeConfirmation.objects.update(email_started_at=timezone.now() - datetime.timedelta(hours=20))
                retry_undelivered(timezone.now() + datetime.timedelta(hours=1))
        confirmation.refresh_from_db()
        self.assertEqual(confirmation.email_attempts, 5)

    def test_one_that_is_being_sent_is_left_alone(self):
        confirmation = self.fail_first()
        EmployeeConfirmation.objects.update(email_state='sending', email_started_at=timezone.now())
        self.assertEqual(api(self.hr).post(self.url('confirmation/resend/')).status_code, 409)
        EmployeeConfirmation.objects.update(email_started_at=timezone.now() - datetime.timedelta(hours=1))
        self.assertIsNone(deliver(confirmation.pk))              # interrupted: nobody knows whether it went out, so only a person resends it
        self.assertEqual(api(self.hr).get(self.url('confirmation/')).data['data']['confirmation']['email_state'], 'interrupted')
        self.assertEqual(api(self.hr).post(self.url('confirmation/resend/')).status_code, 200)

    def test_the_employee_finds_only_letters_hr_issued_in_their_documents(self):
        self.apply()
        self.employee.refresh_from_db()
        self.assertEqual(api(self.employee).get('/api/me/letters/').data['data']['results'], [])     # the confirmation keeps none
        self.assertEqual(api(self.hr).post(self.url('letters/confirmation-letter/issue/'), {'send_email': True}, format='json').status_code, 201)
        rows = api(self.employee).get('/api/me/letters/').data['data']['results']
        self.assertEqual(len(rows), 1)
        self.assertTrue(api(self.employee).get(f"/api/me/letters/{rows[0]['id']}/").content.startswith(b'%PDF'))
        colleague = self.person('mate', [])
        self.assertEqual(api(colleague).get('/api/me/letters/').data['data']['results'], [])
        self.assertEqual(api(colleague).get(f"/api/me/letters/{rows[0]['id']}/").status_code, 404)


class ConnectedRecordsTests(ConfirmationCase):
    def test_a_managers_request_is_completed(self):
        manager = self.person('boss', ['employees.view', 'employees.raise_action'], full_name='Team Lead')
        User.objects.filter(pk=self.employee.pk).update(reporting_manager=manager)
        raised = api(manager).post(self.url('action-requests/'), {
            'action_type': 'confirmation', 'reason': 'probation_completed', 'effective_from': self.today.isoformat()}, format='json')
        self.assertEqual(raised.status_code, 201, raised.data)
        self.apply()
        request = PersonnelActionRequest.objects.get()
        self.assertEqual((request.status, request.steps[-1]['decided_by_name']), ('applied', 'Hr Person'))

    def test_projects_attendance_devices_and_uploads_still_find_the_person_by_the_old_id(self):
        from apps.accounts.services_employee_id_history import current_id_for, employee_for_old_id, people_by_old_id
        from apps.hrms.models import ProjectAssignment
        from apps.hrms.services_project_sync import sync_employee_snapshot

        ProjectAssignment.objects.create(assignment_id=1, project_id=1, employee_code='FX0001', project_name='Test project', assignment_start_date=self.today)
        self.apply()
        self.assertEqual(ProjectAssignment.objects.get().employee_code, '7700001')
        # Project Budgeting still pushes under the old ID: the list lands on the same person and nobody is reported as unknown.
        self.assertTrue(sync_employee_snapshot('FX0001', [], source='webhook', triggered_by='test')['is_matched'])
        self.assertEqual(ProjectAssignment.objects.get().assignment_status, 'removed')
        self.assertEqual(current_id_for('FX0001'), '7700001')
        self.assertEqual((employee_for_old_id('FX0001'), people_by_old_id({'FX0001', 'NOBODY'})), (self.employee, {'FX0001': self.employee}))
        self.assertEqual(current_id_for('NOBODY'), 'NOBODY')

    def test_a_record_that_was_open_still_finds_the_salary_by_the_old_id(self):
        path = '/api/payroll/employee-salary/history/FX0001/'
        self.apply()
        self.employee.refresh_from_db()
        self.assertEqual(self.employee.employee_id, '7700001')
        response = api(self.hr).get(path)
        self.assertEqual((response.status_code, response.data['data'][0]['effective_from']), (200, self.today.isoformat()))
        self.assertEqual(APIClient().get(path).status_code, 401)
        self.assertEqual(api(self.person('nopay', ['employees.view'])).get(path).status_code, 403)
        self.assertEqual(api(self.person('other', ALL_RIGHTS, branch=self.branch_b.branch_name)).get(path).status_code, 403)

    def test_an_id_given_up_on_confirmation_cannot_be_typed_in_for_somebody_else(self):
        intern = self.intern()
        self.apply(intern)
        colleague = self.person('mate', [])
        User.objects.filter(pk=intern.pk).update(employee_id='70000001')
        from apps.accounts.services_employee_id_history import was_given_up_on_confirmation
        self.assertTrue(was_given_up_on_confirmation('INT0001', colleague))
        self.assertFalse(was_given_up_on_confirmation('INT0001', intern))
