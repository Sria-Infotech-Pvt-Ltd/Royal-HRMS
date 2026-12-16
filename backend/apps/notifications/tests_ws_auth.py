"""The WebSocket handshake refuses an access token issued before a security sign-out, like the REST API does."""
import time
from unittest import mock

from asgiref.sync import async_to_sync
from django.core.cache import cache
from django.test import TestCase
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.factories import make_user
from apps.accounts.services_sessions import _SESSION_CUTOFF_KEY
from apps.notifications.ws_auth import _get_user_from_token


def _resolve(raw_token: str):
    # close_old_connections (ours and channels') would end the TestCase transaction; the real handshake runs outside one.
    with mock.patch('django.db.close_old_connections'), mock.patch('channels.db.close_old_connections'):
        return async_to_sync(_get_user_from_token)(raw_token)


class WsAuthCutoffTests(TestCase):
    def setUp(self):
        self.user = make_user('ws-auth@test.com', full_name='Ws Auth', employee_id='WSA1')
        self.token = str(RefreshToken.for_user(self.user).access_token)
        self.addCleanup(cache.delete, _SESSION_CUTOFF_KEY.format(self.user.pk))

    def test_a_valid_token_opens_the_socket(self):
        self.assertEqual(_resolve(self.token).pk, self.user.pk)

    def test_a_token_issued_before_a_security_sign_out_is_refused(self):
        cache.set(_SESSION_CUTOFF_KEY.format(self.user.pk), int(time.time()) + 5, timeout=60)
        self.assertFalse(_resolve(self.token).is_authenticated)

    def test_a_token_issued_after_the_sign_out_still_works(self):
        cache.set(_SESSION_CUTOFF_KEY.format(self.user.pk), int(time.time()) - 60, timeout=60)
        self.assertEqual(_resolve(self.token).pk, self.user.pk)

    def test_no_token_is_anonymous(self):
        self.assertFalse(_resolve('').is_authenticated)
