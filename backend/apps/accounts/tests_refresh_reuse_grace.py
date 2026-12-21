"""
A refresh token rotated moments ago is accepted again for a short while (services_refresh_grace), so a refresh whose response
never reached the browser (a reload mid-refresh) does not sign the person out. Nothing else that refuses a token is relaxed.
"""
from datetime import timedelta
from unittest.mock import MagicMock, patch

import jwt
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.utils import aware_utcnow

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import User
from apps.accounts.services_refresh_grace import REUSE_GRACE_SECONDS, forget_rotation, note_rotation
from apps.accounts.services_session import apply_remember_choice
from apps.accounts.services_sessions import end_sessions_now


class RefreshReuseGraceTests(TestCase):
    def setUp(self):
        self.user = make_user('refresh-grace@test.com', role=make_role('refresh_grace_role'), employee_id='EMP00131')
        token = RefreshToken.for_user(self.user)
        token.set_iat(at_time=aware_utcnow() - timedelta(minutes=2))   # signed in a little while ago
        self.token = token
        self.refresh = str(token)
        self.url = reverse('token-refresh')

    def post(self, refresh: str):
        client = APIClient(raise_request_exception=False)
        client.cookies['aira_refresh_token'] = refresh
        return client.post(self.url, {}, format='json')

    def rotate_and_lose_the_response(self):
        """The server rotates the token; the browser never receives the new cookies and keeps the old one."""
        response = self.post(self.refresh)
        self.assertEqual(response.status_code, 200, response.content)
        return response

    def test_a_token_rotated_moments_ago_is_accepted_again(self):
        lost = self.rotate_and_lose_the_response()
        retried = self.post(self.refresh)                                 # the reloaded page's refresh
        self.assertEqual(retried.status_code, 200, retried.content)
        self.assertIn('aira_access_token', retried.cookies)
        new_refresh = retried.cookies['aira_refresh_token'].value
        self.assertNotEqual(new_refresh, lost.cookies['aira_refresh_token'].value)
        self.assertNotEqual(new_refresh, self.refresh)
        self.assertEqual(self.post(new_refresh).status_code, 200)        # and the session carries on from it

    def test_the_reissued_tokens_keep_the_remember_choice_and_carry_fresh_claims(self):
        apply_remember_choice(self.token, False)                         # "Remember me" unticked at sign-in
        self.refresh = str(self.token)
        self.rotate_and_lose_the_response()
        User.objects.filter(pk=self.user.pk).update(onboarding_status='complete')
        retried = self.post(self.refresh)
        self.assertEqual(retried.status_code, 200, retried.content)
        cookie = retried.cookies['aira_refresh_token']
        self.assertEqual(cookie['max-age'], '')                          # still a session cookie
        refresh = RefreshToken(cookie.value)
        self.assertFalse(refresh['remember'])
        self.assertAlmostEqual(refresh['exp'] - refresh['iat'], 12 * 60 * 60, delta=2)   # the 12-hour life, not 7 days
        access = jwt.decode(retried.cookies['aira_access_token'].value, options={'verify_signature': False})
        self.assertEqual(access['onboarding_status'], 'complete')         # re-read from the user row
        self.assertEqual(access['token_type'], 'access')

    def test_once_the_grace_period_has_passed_it_is_refused(self):
        self.rotate_and_lose_the_response()
        forget_rotation(self.refresh)                                     # what the cache does after REUSE_GRACE_SECONDS
        self.assertEqual(self.post(self.refresh).status_code, 401)

    def test_a_signed_out_token_gets_no_grace(self):
        self.rotate_and_lose_the_response()
        client = APIClient(raise_request_exception=False)
        client.cookies['aira_access_token'] = str(self.token.access_token)
        client.cookies['aira_refresh_token'] = self.refresh
        self.assertEqual(client.post(reverse('logout'), {}, format='json').status_code, 200)
        self.assertEqual(self.post(self.refresh).status_code, 401)

    def test_a_forged_token_gets_no_grace(self):
        self.rotate_and_lose_the_response()
        forged = jwt.encode(self.token.payload, 'not-the-server-key', algorithm='HS256')   # same id, wrong signature
        self.assertEqual(self.post(forged).status_code, 401)

    def test_an_expired_token_gets_no_grace(self):
        expired = RefreshToken.for_user(self.user)
        expired.set_exp(lifetime=-timedelta(seconds=10))
        note_rotation(expired)
        self.assertEqual(self.post(str(expired)).status_code, 401)

    def test_an_access_token_is_not_accepted_as_a_refresh_token(self):
        access = self.token.access_token
        note_rotation(access)                                             # even with a marker under its id
        self.assertEqual(self.post(str(access)).status_code, 401)

    def test_a_session_ended_by_a_security_event_gets_no_grace(self):
        self.rotate_and_lose_the_response()
        end_sessions_now([self.user.pk])                                  # password reset, sign out everyone, ...
        self.assertEqual(self.post(self.refresh).status_code, 401)

    def test_a_disabled_account_gets_no_grace(self):
        self.rotate_and_lose_the_response()
        User.objects.filter(pk=self.user.pk).update(login_disabled=True)
        self.assertEqual(self.post(self.refresh).status_code, 401)

    def test_a_token_that_was_never_rotated_but_is_blacklisted_gets_no_grace(self):
        self.token.blacklist()                                            # blacklisted some other way (no rotation)
        self.assertEqual(self.post(self.refresh).status_code, 401)


class RotationMarkerTests(SimpleTestCase):
    def test_the_marker_lasts_the_grace_period_and_holds_no_token(self):
        fake_cache = MagicMock()
        with patch('apps.accounts.services_refresh_grace.cache', fake_cache):
            note_rotation({'jti': 'abc123'})
        fake_cache.set.assert_called_once_with('auth:refresh_rotated:abc123', 1, timeout=REUSE_GRACE_SECONDS)
        self.assertEqual(REUSE_GRACE_SECONDS, 60)

    def test_a_malformed_token_at_sign_out_is_ignored(self):
        fake_cache = MagicMock()
        with patch('apps.accounts.services_refresh_grace.cache', fake_cache):
            forget_rotation('not-a-token')
        fake_cache.delete.assert_not_called()
