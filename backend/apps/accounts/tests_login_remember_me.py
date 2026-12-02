"""Sign-in page: "Remember me" decides whether the token cookies outlive the browser, and the public branding carries the
optional support email shown as the help contact."""
from __future__ import annotations

import time

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import Company

PASSWORD = 'CorrectPass123!'


class RememberMeTests(TestCase):
    def setUp(self):
        cache.clear()  # the login throttle is cached
        self.client = APIClient()
        make_user('remember@test.com', role=make_role('employee'), password=PASSWORD)

    def _login(self, **extra):
        return self.client.post(reverse('login'), {'email': 'remember@test.com', 'password': PASSWORD, **extra}, format='json')

    def test_remembered_by_default(self):
        resp = self._login()
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.cookies['royal_refresh_token']['max-age'], 604800)
        self.assertEqual(resp.cookies['royal_access_token']['max-age'], 900)

    def test_unticked_gives_session_cookies(self):
        resp = self._login(remember_me=False)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.cookies['royal_refresh_token']['max-age'], '')
        self.assertEqual(resp.cookies['royal_access_token']['max-age'], '')
        self.assertTrue(resp.cookies['royal_refresh_token']['httponly'])
        lifetime = RefreshToken(resp.cookies['royal_refresh_token'].value)['exp'] - time.time()
        self.assertLess(lifetime, 12 * 3600 + 60)   # the token itself, not only its cookie, is short-lived

    def test_refresh_keeps_the_choice(self):
        for remember, expected in ((False, ''), (True, 604800)):
            with self.subTest(remember=remember):
                cache.clear()
                client = APIClient()
                login = client.post(reverse('login'), {'email': 'remember@test.com', 'password': PASSWORD,
                                                       'remember_me': remember}, format='json')
                client.cookies['royal_refresh_token'] = login.cookies['royal_refresh_token'].value
                resp = client.post(reverse('token-refresh'), {}, format='json')
                self.assertEqual(resp.status_code, 200)
                self.assertEqual(resp.cookies['royal_access_token']['max-age'], 900 if remember else '')
                self.assertEqual(resp.cookies['royal_refresh_token']['max-age'], expected)   # rotation is on: always re-set
                lifetime = RefreshToken(resp.cookies['royal_refresh_token'].value)['exp'] - time.time()
                if remember:
                    self.assertGreater(lifetime, 6 * 86400)
                else:
                    self.assertLess(lifetime, 12 * 3600 + 60)   # a session-only token stays short after rotating

    def test_rejects_non_boolean(self):
        self.assertEqual(self._login(remember_me='maybe').status_code, 400)


class PublicBrandingSupportEmailTests(TestCase):
    def test_support_email_published_only_when_set(self):
        company = Company.objects.create(company_name='Test Co')
        url = reverse('company-public-branding')
        self.assertIsNone(APIClient().get(url).json()['data']['support_email'])
        company.support_email = 'help@example.com'
        company.save()
        cache.clear()  # the company row is cached
        self.assertEqual(APIClient().get(url).json()['data']['support_email'], 'help@example.com')

    def test_trade_name_and_it_support_email_published(self):
        Company.objects.create(company_name='Test Co Private Limited', trade_name='TESTCO', it_support_email='it@example.com')
        data = APIClient().get(reverse('company-public-branding')).json()['data']
        self.assertEqual((data['trade_name'], data['it_support_email']), ('TESTCO', 'it@example.com'))
