"""A token cookie over ~4096 bytes is silently dropped by browsers, so sign-in "works" and every call then returns 401."""
from __future__ import annotations

from django.http import HttpResponse
from django.test import TestCase

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import Permission
from apps.accounts.services_session import ACCESS_COOKIE, MAX_COOKIE_BYTES, set_access_cookie
from apps.accounts.tokens import RoleBasedRefreshToken

BROWSER_COOKIE_LIMIT = 4096


class TokenSizeTests(TestCase):
    def setUp(self):
        # Make sure the catalogue is as large as a real installation's, so the test fails if the token ever carries all of it again.
        for index in range(140):
            Permission.objects.get_or_create(codename=f'sizetest{index % 7}.action_number_{index}', defaults={'module': f'sizetest{index % 7}', 'action': f'action_number_{index}'[:20]})

    def test_a_superuser_token_carries_no_permission_list_and_fits_in_a_cookie(self):
        user = make_user('bigAdmin@test.com', role=make_role('big_admin', permission_codenames=['settings.edit']), password='TestPass123!')
        user.is_superuser = True
        user.save()
        refresh = RoleBasedRefreshToken.for_user(user)
        self.assertEqual(refresh['permissions'], [])
        self.assertTrue(refresh['is_superuser'])
        for token in (str(refresh), str(refresh.access_token)):
            self.assertLess(len(ACCESS_COOKIE) + 1 + len(token), MAX_COOKIE_BYTES)

    def test_an_ordinary_users_token_still_lists_their_permissions(self):
        user = make_user('plainUser@test.com', role=make_role('plain_user', permission_codenames=['settings.edit']), password='TestPass123!')
        self.assertIn('settings.edit', RoleBasedRefreshToken.for_user(user)['permissions'])

    def test_an_oversized_cookie_is_reported_in_the_log(self):
        with self.assertLogs('apps.accounts.services_session', level='ERROR') as logged:
            set_access_cookie(HttpResponse(), 'x' * BROWSER_COOKIE_LIMIT)
        self.assertIn('browsers will drop it', logged.output[0])

    def test_a_normal_cookie_is_not_reported(self):
        with self.assertNoLogs('apps.accounts.services_session', level='ERROR'):
            set_access_cookie(HttpResponse(), 'x' * 1200)
