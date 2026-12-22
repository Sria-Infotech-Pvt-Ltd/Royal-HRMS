"""
My Profile → Documents shows the PAN / Aadhaar number under the PAN Card / Aadhaar
Card documents from data My Profile already returns (no new field or API):
  * PAN — EmployeeProfile.pan_number (stored encrypted), only for the signed-in user;
  * Aadhaar — a company's custom onboarding field value, if any (masked in the UI).
"""
from __future__ import annotations

from django.core.cache import cache
from django.db import connection
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import EmployeeProfile
from apps.accounts.tests import _login


class MyProfileIdentityNumbersTests(TestCase):
    def setUp(self):
        cache.clear()
        role = make_role('idn_employee')
        self.a = make_user('idn.a@test.com', role=role, employee_id='IDNA', full_name='Staff A', branch='Suryapet')
        self.b = make_user('idn.b@test.com', role=role, employee_id='IDNB', full_name='Staff B', branch='Suryapet')
        EmployeeProfile.objects.update_or_create(user=self.a, defaults={
            'pan_number': 'ABCDE1234F', 'custom_field_values': {'cf_aadhaar_no': '1234 5678 9012'}})
        EmployeeProfile.objects.update_or_create(user=self.b, defaults={'pan_number': 'PQRSX6789Z'})

    def _me(self, user):
        api = APIClient()
        _login(api, user.email)
        resp = api.get(reverse('my-profile'))
        self.assertEqual(resp.status_code, 200, resp.data)
        return resp.data['data']['profile']

    def test_own_numbers_only(self):
        a = self._me(self.a)
        self.assertEqual(a['pan_number'], 'ABCDE1234F')
        self.assertEqual(a['custom_field_values'].get('cf_aadhaar_no'), '1234 5678 9012')
        b = self._me(self.b)
        self.assertEqual(b['pan_number'], 'PQRSX6789Z')
        self.assertNotIn('cf_aadhaar_no', b['custom_field_values'] or {})

    def test_pan_is_stored_encrypted(self):
        with connection.cursor() as cur:
            cur.execute('SELECT pan_number FROM ' + EmployeeProfile._meta.db_table + ' WHERE user_id = %s', [self.a.pk])
            raw = cur.fetchone()[0]
        self.assertNotIn('ABCDE1234F', raw or '')

    def test_not_signed_in_gets_nothing(self):
        self.assertIn(APIClient().get(reverse('my-profile')).status_code, (401, 403))
