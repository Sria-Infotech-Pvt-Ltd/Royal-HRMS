"""Every refused /token/refresh/ leaves a safe reason code in the log (recurring-401 investigation, docs/auth-401.md)."""
from datetime import timedelta

from django.test import TestCase, override_settings
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.models import User
from apps.accounts.services_session import REFRESH_COOKIE
from apps.accounts.tokens import RoleBasedRefreshToken

URL = '/api/token/refresh/'
LOGGER = 'apps.accounts.views.auth'


@override_settings(DEBUG=True)
class RefreshRejectionLogTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email='refresh-log@example.com', password='Test@12345')
        self.client = APIClient()

    def _post(self, token):
        if token is not None:
            self.client.cookies[REFRESH_COOKIE] = token
        return self.client.post(URL, {}, format='json')

    def _reasons(self, logs):
        return [line for line in logs.output if 'Token refresh rejected' in line]

    def test_no_cookie_is_logged(self):
        with self.assertLogs(LOGGER, 'WARNING') as logs:
            self.assertEqual(self._post(None).status_code, 401)
        self.assertIn('reason=no_refresh_cookie', self._reasons(logs)[0])

    def test_reusing_a_rotated_token_is_logged_as_already_rotated(self):
        token = str(RoleBasedRefreshToken.for_user(self.user))
        self.assertEqual(self._post(token).status_code, 200)       # rotates: the presented token is now blacklisted
        self.client.cookies[REFRESH_COOKIE] = token
        with self.assertLogs(LOGGER, 'WARNING') as logs:
            self.assertEqual(self.client.post(URL, {}, format='json').status_code, 401)
        self.assertIn('reason=already_rotated', self._reasons(logs)[0])

    def test_expired_token_is_logged_as_expired(self):
        token = RoleBasedRefreshToken.for_user(self.user)
        token.set_exp(lifetime=-timedelta(seconds=5))
        with self.assertLogs(LOGGER, 'WARNING') as logs:
            self.assertEqual(self._post(str(token)).status_code, 401)
        self.assertIn('reason=expired', self._reasons(logs)[0])

    def test_garbage_is_logged_as_invalid_and_the_log_never_holds_the_token(self):
        garbage = 'not-a-real-token-value'
        with self.assertLogs(LOGGER, 'WARNING') as logs:
            self.assertEqual(self._post(garbage).status_code, 401)
        self.assertIn('reason=invalid', self._reasons(logs)[0])
        self.assertNotIn(garbage, ' '.join(logs.output))

    def test_a_good_refresh_logs_no_rejection(self):
        token = str(RoleBasedRefreshToken.for_user(self.user))
        with self.assertNoLogs(LOGGER, 'WARNING'):
            self.assertEqual(self._post(token).status_code, 200)
