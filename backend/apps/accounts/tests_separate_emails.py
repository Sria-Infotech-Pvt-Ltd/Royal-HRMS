"""Login ID, personal email and work email are three separate addresses: each is saved in its own place and read back from there."""
from __future__ import annotations

from importlib import import_module
from unittest import mock

from django.apps import apps as django_apps
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.factories import TEST_BRANCH_NAME, make_role, make_user
from apps.accounts.models import AuditLog, ContactMethod, EmployeeProfile, HireAction, OrgUnit, Position, User
from apps.accounts.services_employee_emails import save_work_email, work_email

LOGIN, PERSONAL, WORK = 'emails-employee@example.com', 'asha.home@example.com', 'asha@company.example'


class SeparateEmailTests(TestCase):
    def setUp(self):
        cache.clear()
        self.hr = make_user('emails-hr@example.com', role=make_role('emails_hr', permission_codenames=['employees.view', 'employees.edit']),
                            branch=TEST_BRANCH_NAME, employee_id='EMHR')
        self.other = make_user('emails-other@example.com', branch=TEST_BRANCH_NAME, employee_id='EM2')
        self.employee = make_user(LOGIN, branch=TEST_BRANCH_NAME, employee_id='EM1', full_name='Asha Verma', onboarding_status=User.ONBOARDING_COMPLETE)
        self.client = APIClient()
        self.client.force_authenticate(user=self.hr)
        self.url = reverse('employee-detail', args=['EM1'])

    def shown(self) -> tuple[str, str, str]:
        data = self.client.get(self.url).data['data']
        return data['email'], data['profile']['personal_email'], data['work_email']

    def test_each_address_is_saved_and_read_back_from_its_own_place(self):
        response = self.client.put(self.url, {'personal_email': PERSONAL, 'work_email': WORK.upper()}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual((response.data['data']['email'], response.data['data']['work_email']), (LOGIN, WORK))
        self.assertEqual(self.shown(), (LOGIN, PERSONAL, WORK))

    def test_changing_the_login_id_leaves_the_others_alone(self):
        self.client.put(self.url, {'personal_email': PERSONAL, 'work_email': WORK}, format='json')
        with mock.patch('apps.accounts.services_contact_change.send_template_email'):
            self.client.put(self.url, {'email': 'new.login@example.com', 'confirm_login_email_change': True}, format='json')
        self.assertEqual(self.shown(), ('new.login@example.com', PERSONAL, WORK))

    def test_changing_the_personal_email_keeps_the_sign_in(self):
        with mock.patch('apps.accounts.services_contact_change.send_template_email') as sent:
            self.client.put(self.url, {'personal_email': PERSONAL}, format='json')
        sent.assert_not_called()
        self.employee.refresh_from_db()
        self.assertEqual((self.employee.email, self.employee.sessions_revoked_at), (LOGIN, None))

    def test_two_people_never_share_an_address(self):
        EmployeeProfile.objects.update_or_create(user=self.other, defaults={'personal_email': 'taken.home@example.com'})
        save_work_email(self.other, 'taken@company.example')
        for field in ('personal_email', 'work_email'):
            for address in ('emails-other@example.com', 'taken.home@example.com', 'TAKEN@company.example'):
                with self.subTest(field=field, address=address):
                    response = self.client.put(self.url, {field: address}, format='json')
                    self.assertEqual(response.status_code, 400)
                    self.assertIn(field, response.data['data'])
        self.assertEqual(self.client.put(self.url, {'work_email': LOGIN}, format='json').status_code, 200)   # one's own Login ID is fine

    def test_an_invalid_address_is_refused_and_nothing_else_is_saved(self):
        response = self.client.put(self.url, {'work_mode': 'remote', 'work_email': 'not-an-address'}, format='json')
        self.assertEqual((response.status_code, list(response.data['data'])), (400, ['work_email']))
        self.employee.refresh_from_db()
        self.assertEqual(self.employee.work_mode, '')

    def test_an_address_can_be_cleared_and_replaced(self):
        for address, rows in ((WORK, 1), ('second@company.example', 1), ('', 0)):
            self.client.put(self.url, {'work_email': address}, format='json')
            self.assertEqual((work_email(self.employee), ContactMethod.objects.filter(employee=self.employee).count()), (address, rows))

    def test_the_audit_log_names_the_field_but_not_the_address(self):
        self.client.put(self.url, {'personal_email': PERSONAL, 'work_email': WORK}, format='json')
        changes = AuditLog.objects.get(action='employee_updated', object_id=str(self.employee.pk)).changes
        self.assertEqual(changes['profile_fields'], ['personal_email', 'work_email'])
        self.assertNotIn(PERSONAL, str(changes))

    def test_without_permission_nothing_is_saved(self):
        for user, expected in ((None, 401), (self.employee, 403)):
            client = APIClient()
            if user:
                client.force_authenticate(user=user)
            self.assertEqual(client.put(self.url, {'work_email': WORK}, format='json').status_code, expected)
        self.assertEqual(work_email(self.employee), '')

    def test_the_employee_sees_their_own_addresses(self):
        save_work_email(self.employee, WORK)
        client = APIClient()
        client.force_authenticate(user=self.employee)
        data = client.get('/api/employees/me/').data['data']
        self.assertEqual((data['email'], data['work_email'], data['notice']['current_days']), (LOGIN, WORK, 30))

    def test_the_update_fills_the_empty_personal_email_of_hired_employees_only(self):
        seat = Position.objects.create(org_unit=OrgUnit.objects.create(name='Email Unit'), title='Developer', grade='L1')
        for person in (self.employee, self.other):
            HireAction.objects.create(reason=HireAction.REASON_NEW_POSITION, effective_from='2024-01-01', position=seat, status=HireAction.STATUS_COMPLETED,
                                      created_employee=person)
        EmployeeProfile.objects.update_or_create(user=self.employee, defaults={'personal_email': ''})
        EmployeeProfile.objects.update_or_create(user=self.other, defaults={'personal_email': PERSONAL})
        import_module('apps.accounts.migrations.0261_personal_email_of_hired_employees').fill_personal_email(django_apps, None)
        self.assertEqual(EmployeeProfile.objects.get(user=self.employee).personal_email, LOGIN)
        self.assertEqual(EmployeeProfile.objects.get(user=self.other).personal_email, PERSONAL)
