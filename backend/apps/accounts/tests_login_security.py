"""Breach-response protections on sign-in: sessions end everywhere on a password reset, change or deactivation; the sign-in and
forgot-password forms do not reveal which emails have accounts; a lockout is recorded and the owner is told."""
from __future__ import annotations

from datetime import timedelta
from unittest import mock

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import AuditLog, PasswordResetToken

PASSWORD = 'CorrectPass123!'
NEW_PASSWORD = 'BrandNewPass456!'


def _sign_in(email: str, password: str = PASSWORD):
    client = APIClient()
    return client, client.post(reverse('login'), {'email': email, 'password': password}, format='json')


def _live_tokens(user) -> int:
    return OutstandingToken.objects.filter(user=user, blacklistedtoken__isnull=True).count()


class SessionRevocationTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = make_user('revoke@test.com', role=make_role('employee'), password=PASSWORD)

    def test_password_reset_signs_out_every_device(self):
        _sign_in('revoke@test.com')
        _sign_in('revoke@test.com')
        self.assertEqual(_live_tokens(self.user), 2)
        token = PasswordResetToken.objects.create(user=self.user, expires_at=timezone.now() + timedelta(minutes=10))
        resp = APIClient().post(reverse('reset-password'), {
            'reset_token': str(token.id), 'new_password': NEW_PASSWORD, 'confirm_password': NEW_PASSWORD,
        }, format='json')
        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertEqual(_live_tokens(self.user), 0)

    def test_password_change_signs_out_other_devices_too(self):
        _sign_in('revoke@test.com')                       # another device
        client, login = _sign_in('revoke@test.com')     # this device
        client.cookies['royal_access_token'] = login.cookies['royal_access_token'].value
        client.cookies['royal_refresh_token'] = login.cookies['royal_refresh_token'].value
        resp = client.post(reverse('change-password'), {
            'old_password': PASSWORD, 'new_password': NEW_PASSWORD, 'confirm_password': NEW_PASSWORD,
        }, format='json')
        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertEqual(_live_tokens(self.user), 0)

    def test_deactivation_signs_out(self):
        _sign_in('revoke@test.com')
        with self.captureOnCommitCallbacks(execute=True):
            self.user.is_active = False
            self.user.save(update_fields=['is_active'])
        self.assertEqual(_live_tokens(self.user), 0)
        self.assertTrue(BlacklistedToken.objects.filter(token__user=self.user).exists())


class EnumerationTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = make_user('known@test.com', role=make_role('employee'), password=PASSWORD)

    def test_unknown_wrong_and_locked_answer_alike(self):
        _, unknown = _sign_in('nobody@test.com', 'whatever')
        _, wrong = _sign_in('known@test.com', 'wrong')
        self.user.locked_until = timezone.now() + timedelta(minutes=30)
        self.user.save(update_fields=['locked_until'])
        _, locked = _sign_in('known@test.com', PASSWORD)
        for resp in (unknown, wrong, locked):
            self.assertEqual(resp.status_code, 401)
            self.assertEqual(resp.json()['message'], 'Invalid email or password.')

    def test_deactivated_is_only_revealed_with_the_right_password(self):
        self.user.is_active = False
        self.user.save(update_fields=['is_active'])
        self.assertEqual(_sign_in('known@test.com', 'wrong')[1].status_code, 401)
        self.assertEqual(_sign_in('known@test.com', PASSWORD)[1].status_code, 403)

    def test_unknown_email_still_spends_a_password_check(self):
        with mock.patch('apps.accounts.services_login_security.check_password') as dummy_check:
            _sign_in('nobody@test.com', 'whatever')
        dummy_check.assert_called_once()

    def test_forgot_password_hides_email_failures(self):
        with mock.patch('apps.accounts.views.auth.send_otp_email', side_effect=RuntimeError('smtp down')):
            known = APIClient().post(reverse('forgot-password'), {'email': 'known@test.com'}, format='json')
        unknown = APIClient().post(reverse('forgot-password'), {'email': 'nobody@test.com'}, format='json')
        self.assertEqual(known.status_code, 200)
        self.assertEqual(known.json()['message'], unknown.json()['message'])


class LockoutNoticeTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = make_user('lock@test.com', role=make_role('employee'), password=PASSWORD)

    def test_lockout_is_audited_and_emailed_once(self):
        with self.settings(LOGIN_MAX_ATTEMPTS=3), mock.patch('apps.accounts.utils.send_template_email') as send:
            for _ in range(4):
                _sign_in('lock@test.com', 'wrong')
        self.assertEqual(AuditLog.objects.filter(user=self.user, action='account_locked').count(), 1)
        send.assert_called_once()
        self.assertEqual(send.call_args.args[1], 'account_locked')


class SignOutEveryoneTests(TestCase):
    def setUp(self):
        cache.clear()
        self.admin = make_user('admin@test.com', role=make_role('it_admin', permission_codenames=['settings.view', 'settings.edit']), password=PASSWORD)
        self.staff = make_user('staff@test.com', role=make_role('employee'), password=PASSWORD)
        self.url = reverse('security-sign-out-everyone')

    def _client(self, email):
        client, login = _sign_in(email)
        client.cookies['royal_access_token'] = login.cookies['royal_access_token'].value
        return client

    def test_needs_settings_edit(self):
        resp = self._client('staff@test.com').post(self.url, {'confirmation': 'SIGN OUT EVERYONE', 'reason': 'test'}, format='json')
        self.assertEqual(resp.status_code, 403)
        self.assertGreater(_live_tokens(self.staff), 0)

    def test_other_admins_are_told(self):
        other = make_user('admin2@test.com', role=make_role('it_admin2', permission_codenames=['settings.view', 'settings.edit']), password=PASSWORD)
        resp = self._client('admin@test.com').post(self.url, {'confirmation': 'SIGN OUT EVERYONE', 'reason': 'Drill'}, format='json')
        self.assertEqual(resp.status_code, 200, resp.content)
        from apps.notifications.models import Notification
        self.assertTrue(Notification.objects.filter(user=other, notification_type='security_sign_out_everyone').exists())

    def test_needs_the_typed_confirmation(self):
        resp = self._client('admin@test.com').post(self.url, {'confirmation': 'yes', 'reason': 'test'}, format='json')
        self.assertEqual(resp.status_code, 400)

    def test_signs_everyone_out_and_is_audited(self):
        _sign_in('staff@test.com')
        resp = self._client('admin@test.com').post(self.url, {'confirmation': 'sign out everyone', 'reason': 'Leaked password list'}, format='json')
        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertEqual(_live_tokens(self.staff), 0)
        self.assertEqual(_live_tokens(self.admin), 0)
        from apps.notifications.models import Notification
        self.assertFalse(Notification.objects.filter(user=self.admin, notification_type='security_sign_out_everyone').exists())
        entry = AuditLog.objects.get(action='sign_out_everyone')
        self.assertEqual(entry.user, self.admin)
        self.assertEqual(entry.changes['reason'], 'Leaked password list')


class SignInAuditTrailTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = make_user('trail@test.com', role=make_role('employee'), password=PASSWORD)

    def test_failed_and_refused_sign_ins_are_audited(self):
        _sign_in('trail@test.com', 'wrong')
        self.assertTrue(AuditLog.objects.filter(user=self.user, action='login_failed').exists())
        self.user.locked_until = timezone.now() + timedelta(minutes=30)
        self.user.save(update_fields=['locked_until'])
        _sign_in('trail@test.com', PASSWORD)
        self.assertTrue(AuditLog.objects.filter(user=self.user, action='login_refused_locked').exists())

    def test_deactivation_sign_out_is_audited(self):
        _sign_in('trail@test.com')
        with self.captureOnCommitCallbacks(execute=True):
            self.user.is_active = False
            self.user.save(update_fields=['is_active'])
        self.assertTrue(AuditLog.objects.filter(user=self.user, action='sessions_revoked').exists())


class ImmediateCutoffTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = make_user('cutoff@test.com', role=make_role('employee'), password=PASSWORD)

    def test_other_devices_access_token_stops_at_once_after_password_change(self):
        other, other_login = _sign_in('cutoff@test.com')              # another device, still holding a live access token
        other.cookies['royal_access_token'] = other_login.cookies['royal_access_token'].value
        me = reverse('my-profile')
        self.assertEqual(other.get(me).status_code, 200)
        client, login = _sign_in('cutoff@test.com')
        client.cookies['royal_access_token'] = login.cookies['royal_access_token'].value
        with mock.patch('time.time', return_value=__import__('time').time() + 2):   # the change happens after both sign-ins
            resp = client.post(reverse('change-password'), {
                'old_password': PASSWORD, 'new_password': NEW_PASSWORD, 'confirm_password': NEW_PASSWORD,
            }, format='json')
        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertEqual(other.get(me).status_code, 401)
        _, fresh = _sign_in('cutoff@test.com', NEW_PASSWORD)                # signing in again works
        self.assertEqual(fresh.status_code, 200)
