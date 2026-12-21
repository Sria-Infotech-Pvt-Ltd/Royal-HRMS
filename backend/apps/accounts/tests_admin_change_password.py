"""Change Password (Employees > Actions): an administrator sets an employee's password directly (views_admin_change_password).

Covers: the read-only details the dialog shows; the exact success message; the new password signs in at once with no change
asked for, the old one stops working; every session and refresh token ends; the password rules and the confirmation; the
audit entry (who, whom, when; never the password); the e-mail that tells the employee (never the password); a disabled
account stays disabled; refusals (permission, own account, higher access, branch scope). A temporary password issued
before the administrator Reset Password action was removed still has to be changed at sign-in and still expires, and
Change Password replaces it with a normal one.
"""
from __future__ import annotations

import time
from datetime import timedelta
from unittest import mock

from django.core import mail
from django.core.cache import cache
from django.core.mail import get_connection
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import AuditLog, EmailLog, User
from apps.accounts.services_account_access import (
    CHANGE_TEMPORARY_PASSWORD_FIRST, TEMPORARY_PASSWORD_EXPIRED_MESSAGE, disable_login,
)
from apps.accounts.views_admin_change_password import SUCCESS_MESSAGE

OLD_PASSWORD = 'CorrectPass123!'
NEW_PASSWORD = 'Assigned#Pass2026'
BRANCH = 'Change Branch'
SMTP = 'apps.accounts.utils._get_smtp_connection'


def _api(user) -> APIClient:
    client = APIClient()
    client.force_authenticate(user=user)
    return client


def _signed_in(email: str, password: str):
    client = APIClient()
    response = client.post(reverse('login'), {'email': email, 'password': password}, format='json')
    if response.status_code == 200:
        client.cookies['aira_access_token'] = response.cookies['aira_access_token'].value
        client.cookies['aira_refresh_token'] = response.cookies['aira_refresh_token'].value
    return client, response


def _smtp_to_outbox():
    return (get_connection('django.core.mail.backends.locmem.EmailBackend'), 'hr@test.invalid', None)


class AdminChangePasswordBase(TestCase):
    def setUp(self):
        cache.clear()
        role = make_role('cp_hr', permission_codenames=['employees.view', 'employees.edit', 'employees.reset_password'])
        self.admin = make_user('cp_admin@test.com', role=role, employee_id='CP-ADM', branch=BRANCH, full_name='Change Admin')
        self.target = make_user('cp_target@test.com', role=make_role('cp_plain'), password=OLD_PASSWORD, employee_id='CP-T1',
                                branch=BRANCH, full_name='Change Target', must_change_password=False)
        self.url = reverse('employee-change-password', args=[self.target.pk])

    def change(self, password=NEW_PASSWORD, confirm=None, actor=None):
        body = {'password': password, 'confirm_password': password if confirm is None else confirm}
        with mock.patch(SMTP, _smtp_to_outbox):
            return _api(actor or self.admin).post(self.url, body, format='json')


class ChangePasswordTests(AdminChangePasswordBase):
    def test_dialog_shows_the_employee_read_only(self):
        response = _api(self.admin).get(self.url)
        self.assertEqual(response.status_code, 200, response.content)
        employee = response.data['data']['employee']
        self.assertEqual((employee['full_name'], employee['employee_id'], employee['email']),
                         ('Change Target', 'CP-T1', 'cp_target@test.com'))

    def test_new_password_works_at_once_and_the_old_one_stops(self):
        with self.assertLogs('apps.accounts', level='INFO') as logs:
            response = self.change()
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.data['message'], SUCCESS_MESSAGE)
        self.assertEqual(response['Cache-Control'], 'no-store')
        self.assertNotIn(NEW_PASSWORD, str(response.data))
        self.assertFalse(any(NEW_PASSWORD in line for line in logs.output))
        self.target.refresh_from_db()
        self.assertNotEqual(self.target.password, NEW_PASSWORD, 'Stored hashed, never as plain text.')
        self.assertFalse(self.target.must_change_password, 'Not a temporary password: no change at the next sign-in.')
        self.assertIsNone(self.target.temporary_password_expires_at)
        _, old = _signed_in('cp_target@test.com', OLD_PASSWORD)
        self.assertNotEqual(old.status_code, 200)
        client, login = _signed_in('cp_target@test.com', NEW_PASSWORD)
        self.assertEqual(login.status_code, 200, login.content)
        self.assertFalse(login.data['data']['user']['must_change_password'])
        self.assertEqual(client.get('/api/employees/me/').status_code, 200)

    def test_existing_sessions_and_a_rotated_refresh_token_end(self):
        client, _ = _signed_in('cp_target@test.com', OLD_PASSWORD)
        refreshed = client.post(reverse('token-refresh'))
        self.assertEqual(refreshed.status_code, 200)
        rotated = refreshed.cookies['aira_refresh_token'].value
        time.sleep(1.1)   # token times are whole seconds; the change must come after the session's second
        self.assertEqual(self.change().status_code, 200)
        retry = APIClient()
        retry.cookies['aira_refresh_token'] = rotated
        self.assertEqual(retry.post(reverse('token-refresh')).status_code, 401)

    def test_password_rules_and_confirmation_are_checked_and_nothing_changes(self):
        mismatch = self.change(confirm='Other#Pass2026')
        self.assertEqual((mismatch.status_code, mismatch.data['message']), (400, 'The two passwords do not match.'))
        self.assertEqual(self.change(password='').data['message'], 'Enter a new password.')
        weak = self.change(password='password')
        self.assertEqual(weak.status_code, 400)
        self.assertTrue(weak.data['message'])   # the validators' own words
        self.target.refresh_from_db()
        self.assertTrue(self.target.check_password(OLD_PASSWORD))
        self.assertFalse(AuditLog.objects.filter(action='password_changed_by_admin').exists())

    def test_audit_entry_says_who_whom_and_when_never_the_password(self):
        self.change()
        entry = AuditLog.objects.get(action='password_changed_by_admin', object_id=str(self.target.pk))
        self.assertEqual(entry.user, self.admin)
        self.assertEqual(entry.changes['action'], 'Password Changed by Admin')
        self.assertEqual((entry.changes['employee_name'], entry.changes['employee_id'], entry.changes['changed_by']),
                         ('Change Target', 'CP-T1', 'Change Admin'))
        self.assertTrue(entry.changes['changed_at'])
        self.assertNotIn(NEW_PASSWORD, str(entry.changes))

    def test_employee_is_emailed_that_it_changed_but_never_the_password(self):
        response = self.change()
        self.assertTrue(response.data['data']['email_sent'])
        message = mail.outbox[-1]
        self.assertEqual(message.to, ['cp_target@test.com'])
        body = message.alternatives[0][0] if message.alternatives else message.body
        self.assertIn('changed by an administrator', body)
        self.assertNotIn(NEW_PASSWORD, body + message.subject)
        log = EmailLog.objects.filter(recipient_email='cp_target@test.com').latest('created_at')
        self.assertEqual(log.template_name, 'password_changed_by_admin')
        self.assertNotIn(NEW_PASSWORD, log.body_html + str(log.context))

    def test_a_disabled_account_stays_disabled(self):
        disable_login(self.target, self.admin, 'Under investigation')
        response = self.change()
        self.assertEqual(response.status_code, 200, response.content)
        self.assertIn('account is disabled', response.data['message'])
        self.target.refresh_from_db()
        self.assertTrue(self.target.login_disabled)
        _, login = _signed_in('cp_target@test.com', NEW_PASSWORD)
        self.assertEqual(login.status_code, 403)


class ChangePasswordRefusalTests(AdminChangePasswordBase):
    def test_a_user_without_the_permission_is_refused(self):
        clerk = make_user('cp_clerk@test.com', role=make_role('cp_clerk', permission_codenames=['employees.edit']),
                          employee_id='CP-C', branch=BRANCH)
        self.assertEqual(self.change(actor=clerk).status_code, 403)
        self.assertEqual(_api(clerk).get(self.url).status_code, 403)

    def test_own_account_and_higher_access_are_refused(self):
        own = _api(self.admin).post(reverse('employee-change-password', args=[self.admin.pk]),
                                    {'password': NEW_PASSWORD, 'confirm_password': NEW_PASSWORD}, format='json')
        self.assertEqual(own.status_code, 400)
        payroll = make_user('cp_pay@test.com', role=make_role('cp_payroll', permission_codenames=['payroll.edit']),
                            employee_id='CP-P', branch=BRANCH)
        higher = _api(self.admin).post(reverse('employee-change-password', args=[payroll.pk]),
                                       {'password': NEW_PASSWORD, 'confirm_password': NEW_PASSWORD}, format='json')
        self.assertEqual(higher.status_code, 403)

    def test_an_employee_outside_the_admins_branch_is_refused(self):
        outsider = make_user('cp_out@test.com', role=make_role('cp_out'), employee_id='CP-O', branch='Other Branch')
        response = _api(self.admin).post(reverse('employee-change-password', args=[outsider.pk]),
                                         {'password': NEW_PASSWORD, 'confirm_password': NEW_PASSWORD}, format='json')
        self.assertEqual(response.status_code, 403)
        outsider.refresh_from_db()
        self.assertFalse(outsider.check_password(NEW_PASSWORD))


class ExistingTemporaryPasswordTests(AdminChangePasswordBase):
    """Temporary passwords can no longer be issued, but one issued before the removal keeps its rules until it is used up."""

    TEMPORARY = 'Temporary#Pass2026'

    def _issue_temporary(self, expires_in: timedelta):
        self.target.set_password(self.TEMPORARY)
        self.target.must_change_password = True
        self.target.temporary_password_expires_at = timezone.now() + expires_in
        self.target.save()

    def test_it_must_still_be_changed_before_anything_else(self):
        self._issue_temporary(timedelta(hours=1))
        client, login = _signed_in('cp_target@test.com', self.TEMPORARY)
        self.assertEqual(login.status_code, 200, login.content)
        blocked = client.get('/api/employees/')
        self.assertEqual((blocked.status_code, blocked.data['message']), (403, CHANGE_TEMPORARY_PASSWORD_FIRST))

    def test_once_expired_it_no_longer_signs_in(self):
        self._issue_temporary(-timedelta(minutes=1))
        _, login = _signed_in('cp_target@test.com', self.TEMPORARY)
        self.assertEqual((login.status_code, login.data['message']), (403, TEMPORARY_PASSWORD_EXPIRED_MESSAGE))

    def test_change_password_replaces_it_with_a_normal_password(self):
        self._issue_temporary(timedelta(hours=1))
        self.assertEqual(self.change().status_code, 200)
        target = User.objects.get(pk=self.target.pk)
        self.assertFalse(target.must_change_password)
        self.assertIsNone(target.temporary_password_expires_at)
        client, login = _signed_in('cp_target@test.com', NEW_PASSWORD)
        self.assertEqual(login.status_code, 200, login.content)
        self.assertEqual(client.get('/api/employees/me/').status_code, 200)
