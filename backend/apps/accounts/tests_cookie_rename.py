"""The sign-in cookies were renamed from royal_* to aira_* (apps.accounts.services_session, 2026-12-08).

The old names are no longer read, so a browser holding them signs in once more. That sign-in (or a sign-out) deletes the old
cookies and revokes the old refresh token, so nothing from before the rename stays usable.
"""
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.factories import make_role, make_user
from apps.accounts.services_session import ACCESS_COOKIE, LEGACY_COOKIES, REFRESH_COOKIE

PASSWORD = 'TestPass123!'


class CookieRenameTests(TestCase):

    def setUp(self):
        cache.clear()
        self.user = make_user('cookie-rename@test.com', role=make_role('cookie_rename_role'), password=PASSWORD)
        self.legacy_refresh = RefreshToken.for_user(self.user)

    def _sign_in(self, client):
        response = client.post(reverse('login'), {'email': self.user.email, 'password': PASSWORD}, format='json')
        self.assertEqual(response.status_code, 200, response.content)
        return response

    def _assert_deleted(self, response, name):
        self.assertIn(name, response.cookies)
        self.assertEqual(response.cookies[name].value, '')
        self.assertEqual(response.cookies[name]['max-age'], 0)

    def test_the_new_names(self):
        self.assertEqual((ACCESS_COOKIE, REFRESH_COOKIE), ('aira_access_token', 'aira_refresh_token'))

    def test_an_old_access_cookie_no_longer_signs_anyone_in(self):
        client = APIClient()
        client.cookies['royal_access_token'] = str(self.legacy_refresh.access_token)
        self.assertEqual(client.post(reverse('logout'), {}, format='json').status_code, 401)

    def test_sign_in_sets_the_new_cookies_and_retires_the_old_ones(self):
        client = APIClient()
        for name in LEGACY_COOKIES:
            client.cookies[name] = '1'
        client.cookies['royal_refresh_token'] = str(self.legacy_refresh)

        response = self._sign_in(client)
        self.assertTrue(response.cookies[ACCESS_COOKIE].value)
        self.assertTrue(response.cookies[REFRESH_COOKIE].value)
        for name in LEGACY_COOKIES:
            self._assert_deleted(response, name)
        self.assertTrue(BlacklistedToken.objects.filter(token__jti=self.legacy_refresh['jti']).exists())
        refreshed = APIClient().post(reverse('token-refresh'), {'refresh': str(self.legacy_refresh)}, format='json')
        self.assertEqual(refreshed.status_code, 401, 'The old refresh token cannot be used again.')

    def test_a_browser_without_old_cookies_gets_no_extra_deletions(self):
        response = self._sign_in(APIClient())
        for name in LEGACY_COOKIES:
            self.assertNotIn(name, response.cookies)

    def test_sign_out_clears_the_new_cookies_and_any_old_ones(self):
        client = APIClient()
        self._sign_in(client)
        client.cookies['royal_hrms_user'] = '1'
        response = client.post(reverse('logout'), {}, format='json')
        self.assertEqual(response.status_code, 200, response.content)
        for name in (ACCESS_COOKIE, REFRESH_COOKIE, 'royal_hrms_user'):
            self._assert_deleted(response, name)
