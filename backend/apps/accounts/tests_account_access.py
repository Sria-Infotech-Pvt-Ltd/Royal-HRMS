"""Disabling and enabling an employee's sign-in (services_account_access, views_account_access).

Covers: the administrator action and its guards; a disabled account cannot sign in, keep using an access token, refresh a
session (also with a rotated refresh token) or receive a one-time code; employment and records are untouched; enabling lets
the person sign in again without reviving old sessions; the directory's Account Status filter and payload.
"""
from __future__ import annotations

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import AuditLog, OTPVerification, User
from apps.accounts.services_account_access import (
    DISABLED_MESSAGE, AccountAccessError, account_access, disable_login,
)

PASSWORD = 'CorrectPass123!'
BRANCH = 'Access Branch'
ADMIN_PERMISSIONS = ['employees.view', 'employees.edit', 'employees.reset_password']


def _api(user) -> APIClient:
    client = APIClient()
    client.force_authenticate(user=user)
    return client


def _signed_in(email: str, password: str = PASSWORD):
    """A client holding real session cookies, and the login response."""
    client = APIClient()
    response = client.post(reverse('login'), {'email': email, 'password': password}, format='json')
    if response.status_code == 200:
        client.cookies['aira_access_token'] = response.cookies['aira_access_token'].value
        client.cookies['aira_refresh_token'] = response.cookies['aira_refresh_token'].value
    return client, response


class AccountAccessBase(TestCase):
    def setUp(self):
        cache.clear()
        self.admin = make_user('acc_admin@test.com', role=make_role('acc_hr', permission_codenames=ADMIN_PERMISSIONS),
                               password=PASSWORD, employee_id='ACC-ADM', branch=BRANCH, full_name='Admin Person')
        self.target = make_user('acc_target@test.com', role=make_role('acc_plain'), password=PASSWORD,
                                employee_id='ACC-T1', branch=BRANCH, full_name='Target Person')

    def _disable(self, actor=None, target=None, reason='Security review'):
        target = target or self.target
        return _api(actor or self.admin).post(f'/api/employees/{target.pk}/account/disable/', {'reason': reason}, format='json')

    def _enable(self, actor=None, target=None, reason='Review closed'):
        target = target or self.target
        return _api(actor or self.admin).post(f'/api/employees/{target.pk}/account/enable/', {'reason': reason}, format='json')


class DisableTests(AccountAccessBase):
    def test_admin_disables_and_the_record_says_who_when_and_why(self):
        response = self._disable()
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.data['data']['account_access'], 'disabled')
        self.target.refresh_from_db()
        self.assertTrue(self.target.login_disabled)
        self.assertEqual(self.target.login_disabled_reason, 'Security review')
        self.assertEqual(self.target.login_disabled_by_id, self.admin.pk)
        self.assertIsNotNone(self.target.login_disabled_at)
        entry = AuditLog.objects.get(action='employee_account_disabled', object_id=str(self.target.pk))
        self.assertEqual((entry.user_id, entry.module), (self.admin.pk, 'employees'))
        self.assertEqual(entry.changes['reason'], 'Security review')
        self.assertEqual(entry.changes['account_access'], {'from': 'enabled', 'to': 'disabled'})

    def test_employment_and_records_are_untouched(self):
        before = User.objects.values('is_active', 'employment_status', 'date_of_joining', 'onboarding_status').get(pk=self.target.pk)
        self._disable()
        after = User.objects.values('is_active', 'employment_status', 'date_of_joining', 'onboarding_status').get(pk=self.target.pk)
        self.assertEqual(before, after)
        self.assertTrue(after['is_active'], 'Disabling sign-in must not end employment (payroll and attendance read is_active).')

    def test_a_reason_is_required(self):
        response = self._disable(reason='   ')
        self.assertEqual(response.status_code, 400)
        self.target.refresh_from_db()
        self.assertFalse(self.target.login_disabled)

    def test_disabling_twice_is_refused_without_a_second_audit_entry(self):
        self._disable()
        self.assertEqual(self._disable().status_code, 409)
        self.assertEqual(AuditLog.objects.filter(action='employee_account_disabled').count(), 1)


class DisableGuardTests(AccountAccessBase):
    def test_own_account_is_refused(self):
        self.assertEqual(self._disable(target=self.admin).status_code, 400)

    def test_plain_employee_and_stray_permission_are_refused(self):
        stray = make_user('acc_stray@test.com', role=make_role('acc_stray', permission_codenames=['employees.reset_password']),
                          employee_id='ACC-S', branch=BRANCH)
        self.assertEqual(self._disable(actor=self.target, target=self.admin).status_code, 403)
        self.assertEqual(self._disable(actor=stray).status_code, 403)

    def test_superuser_target_needs_a_superuser(self):
        root = make_user('acc_root@test.com', role=make_role('acc_plain2'), employee_id='ACC-R', branch=BRANCH, is_superuser=True)
        self.assertEqual(self._disable(target=root).status_code, 403)

    def test_target_with_access_the_admin_lacks_is_refused(self):
        payroll = make_user('acc_pay@test.com', role=make_role('acc_payroll', permission_codenames=['payroll.edit']),
                            employee_id='ACC-P', branch=BRANCH)
        response = self._disable(target=payroll)
        self.assertEqual(response.status_code, 403)
        self.assertIn('access you do not have', response.data['message'])

    def test_employee_outside_the_admins_branch_is_not_found(self):
        other = make_user('acc_far@test.com', role=make_role('acc_plain3'), employee_id='ACC-F', branch='Elsewhere')
        self.assertEqual(self._disable(target=other).status_code, 404)

    def test_the_only_full_access_administrator_cannot_be_disabled(self):
        sole = make_user('acc_sole@test.com', role=make_role('acc_full', permission_codenames=['settings.edit']),
                         employee_id='ACC-SOLE', branch=BRANCH)
        with self.assertRaises(AccountAccessError) as raised:
            disable_login(sole, self.admin, 'Leaving the company')
        self.assertEqual(raised.exception.status, 409)


class DisabledSignInTests(AccountAccessBase):
    def test_disabled_account_cannot_sign_in_and_sees_the_message(self):
        self._disable()
        _, response = _signed_in('acc_target@test.com')
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.data['message'], DISABLED_MESSAGE)

    def test_wrong_password_on_a_disabled_account_gives_the_usual_answer(self):
        self._disable()
        _, response = _signed_in('acc_target@test.com', 'WrongPass999!')
        self.assertEqual(response.status_code, 401)
        self.assertNotIn('disabled', response.data['message'])

    def test_an_open_session_stops_at_once(self):
        client, login = _signed_in('acc_target@test.com')
        self.assertEqual(login.status_code, 200)
        self.assertEqual(client.get('/api/employees/me/').status_code, 200)
        self._disable()
        self.assertEqual(client.get('/api/employees/me/').status_code, 401)
        self.assertEqual(client.post(reverse('token-refresh')).status_code, 401)

    def test_a_rotated_refresh_token_cannot_bring_the_session_back(self):
        client, _ = _signed_in('acc_target@test.com')
        refreshed = client.post(reverse('token-refresh'))      # rotation: this new refresh token is never on the blacklist
        self.assertEqual(refreshed.status_code, 200, refreshed.content)
        rotated = refreshed.cookies['aira_refresh_token'].value
        self._disable()
        retry = APIClient()
        retry.cookies['aira_refresh_token'] = rotated
        self.assertEqual(retry.post(reverse('token-refresh')).status_code, 401)

    def test_forgot_password_sends_no_code_to_a_disabled_account(self):
        self._disable()
        response = APIClient().post(reverse('forgot-password'), {'email': 'acc_target@test.com'}, format='json')
        self.assertEqual(response.status_code, 200)   # same answer as an unknown address
        self.assertFalse(OTPVerification.objects.filter(user=self.target).exists())


class EnableTests(AccountAccessBase):
    def test_enable_lets_the_person_sign_in_again_but_not_with_an_old_session(self):
        old_client, _ = _signed_in('acc_target@test.com')
        self._disable()
        response = self._enable()
        self.assertEqual(response.status_code, 200, response.content)
        self.target.refresh_from_db()
        self.assertFalse(self.target.login_disabled)
        self.assertEqual(self.target.login_disabled_reason, '')
        self.assertEqual(old_client.post(reverse('token-refresh')).status_code, 401, 'Revoked sessions are not restored.')
        _, login = _signed_in('acc_target@test.com')
        self.assertEqual(login.status_code, 200)
        entry = AuditLog.objects.get(action='employee_account_enabled', object_id=str(self.target.pk))
        self.assertEqual(entry.changes['reason'], 'Review closed')
        self.assertEqual(entry.changes['previous']['disabled_reason'], 'Security review')

    def test_enable_needs_a_reason_and_a_disabled_account(self):
        self.assertEqual(self._enable().status_code, 409)
        self._disable()
        self.assertEqual(self._enable(reason='').status_code, 400)


class DirectoryAccountStatusTests(AccountAccessBase):
    def setUp(self):
        super().setUp()
        self.other = make_user('acc_other@test.com', role=make_role('acc_plain4'), employee_id='ACC-T2', branch=BRANCH)
        self._disable()

    def _ids(self, **params):
        response = _api(self.admin).get('/api/employees/', params)
        self.assertEqual(response.status_code, 200, response.content)
        return {row['employee_id'] for row in response.data['data']['results']}

    def test_filter_by_account_status(self):
        self.assertIn('ACC-T1', self._ids(account_access='disabled'))
        self.assertNotIn('ACC-T2', self._ids(account_access='disabled'))
        self.assertIn('ACC-T2', self._ids(account_access='enabled'))
        self.assertNotIn('ACC-T1', self._ids(account_access='enabled'))

    def test_filter_combines_with_search(self):
        self.assertEqual(self._ids(account_access='disabled', search='Target'), {'ACC-T1'})
        self.assertEqual(self._ids(account_access='disabled', search='Admin'), set())

    def test_unknown_value_is_rejected(self):
        self.assertEqual(_api(self.admin).get('/api/employees/', {'account_access': 'maybe'}).status_code, 400)

    def test_rows_carry_the_account_status_separately_from_employment(self):
        response = _api(self.admin).get('/api/employees/', {'search': 'Target'})
        row = response.data['data']['results'][0]
        self.assertEqual((row['account_access'], row['login_disabled']), ('disabled', True))
        self.assertNotEqual(row.get('status'), 'inactive', 'Employment status is not changed by disabling sign-in.')

    def test_exited_employee_counts_as_disabled_access(self):
        self.other.is_active = False
        self.other.save(update_fields=['is_active'])
        self.assertEqual(account_access(self.other), 'disabled')

    def test_detail_shows_the_disable_record_to_account_administrators_only(self):
        detail = _api(self.admin).get(f'/api/employees/{self.target.employee_id}/').data['data']
        self.assertEqual(detail['account_access_details']['login_disabled_reason'], 'Security review')
        self.assertTrue(detail['can_manage_account'])
        viewer = make_user('acc_view@test.com', role=make_role('acc_viewer', permission_codenames=['employees.view']),
                           employee_id='ACC-V', branch=BRANCH)
        self.assertNotIn('account_access_details', _api(viewer).get(f'/api/employees/{self.target.employee_id}/').data['data'])
