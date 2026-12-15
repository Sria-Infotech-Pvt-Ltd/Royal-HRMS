"""Request-wide onboarding gate (core/onboarding_gate.py).

Until HR approves onboarding, a user reaches only the onboarding portal's own
APIs — through the web cookie or a mobile Bearer token alike. Approved
employees, admin-tier users and managers are unaffected.
"""
from __future__ import annotations

import uuid

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import User
from apps.accounts.tests_onboarding_face_gate import _login
from core.onboarding_gate import ONBOARDING_NOT_APPROVED_CODE, path_allowed_before_approval

# Employee self-service APIs that must be closed before approval.
SELF_SERVICE = [
    '/api/announcements/',
    '/api/attendance/today/',
    '/api/leave/requests/',
    '/api/separation/requests/',
    '/api/training/my/',
    '/api/notifications/',
    '/api/payroll/my-payslips/',
    '/api/employees/me/',
    '/api/dashboard/employee/kpis/',
]

EMPLOYEE_PERMS = ['attendance.view', 'leave.view', 'leave.create', 'payroll.view_own', 'training.view']


class OnboardingApiGateTests(TestCase):
    def setUp(self):
        cache.clear()
        self.employee_role = make_role('gate_employee', permission_codenames=EMPLOYEE_PERMS)

    def _client_for(self, email, *, status, role=None):
        make_user(email, role=role or self.employee_role, onboarding_status=status,
                  must_change_password=False)
        client = APIClient()
        _login(client, email)
        return client

    def _assert_gated(self, client, path):
        resp = client.get(path)
        self.assertEqual(resp.status_code, 403, f'{path} -> {resp.status_code}')
        self.assertEqual(resp.data['data'].get('code'), ONBOARDING_NOT_APPROVED_CODE, path)

    def test_self_service_apis_closed_for_every_unapproved_status(self):
        for i, st in enumerate((User.ONBOARDING_PENDING, User.ONBOARDING_DRAFT,
                                User.ONBOARDING_SUBMITTED, User.ONBOARDING_REJECTED)):
            client = self._client_for(f'gate{i}@test.com', status=st)
            for path in SELF_SERVICE:
                self._assert_gated(client, path)

    def test_writes_are_closed_too(self):
        client = self._client_for('gate.write@test.com', status=User.ONBOARDING_SUBMITTED)
        resp = client.post('/api/leave/requests/', {}, format='json')
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(resp.data['data'].get('code'), ONBOARDING_NOT_APPROVED_CODE)

    def test_mobile_bearer_token_is_gated_the_same_way(self):
        # The authentication class itself (used by every API view) refuses a
        # Bearer token — the mobile app's header — exactly like the cookie.
        from rest_framework.request import Request
        from rest_framework.test import APIRequestFactory
        from apps.accounts.authentication import CookieJWTAuthentication
        from core.onboarding_gate import OnboardingNotApproved
        client = self._client_for('gate.mobile@test.com', status=User.ONBOARDING_SUBMITTED)
        access = client.cookies['royal_access_token'].value
        factory = APIRequestFactory()
        auth = CookieJWTAuthentication()
        gated = Request(factory.get('/api/attendance/today/', HTTP_AUTHORIZATION=f'Bearer {access}'))
        with self.assertRaises(OnboardingNotApproved):
            auth.authenticate(gated)
        portal = Request(factory.get('/api/onboarding/', HTTP_AUTHORIZATION=f'Bearer {access}'))
        user, _ = auth.authenticate(portal)
        self.assertEqual(user.email, 'gate.mobile@test.com')

    def test_onboarding_portal_apis_stay_open(self):
        client = self._client_for('gate.portal@test.com', status=User.ONBOARDING_SUBMITTED)
        for path in ('/api/onboarding/', '/api/onboarding/documents/', '/api/onboarding/field-config/',
                     '/api/onboarding/document-type-config/', '/api/onboarding/custom-file-fields/',
                     '/api/assessments/my/', '/api/attendance/face-registration/me/'):
            resp = client.get(path)
            self.assertNotEqual(resp.data.get('data', {}).get('code') if isinstance(resp.data.get('data'), dict) else None,
                                ONBOARDING_NOT_APPROVED_CODE, path)
            self.assertNotEqual(resp.status_code, 403, f'{path} -> {resp.status_code}')
        # Session renewal and sign-out still work.
        self.assertEqual(client.post(reverse('token-refresh'), {}, format='json').status_code, 200)
        self.assertEqual(client.post(reverse('logout'), {}, format='json').status_code, 200)

    def test_status_is_read_live_not_from_the_token(self):
        client = self._client_for('gate.live@test.com', status=User.ONBOARDING_SUBMITTED)
        self._assert_gated(client, '/api/announcements/')
        User.objects.filter(email='gate.live@test.com').update(onboarding_status=User.ONBOARDING_COMPLETE)
        self.assertEqual(client.get('/api/announcements/').status_code, 200)   # same, older token

    def test_approved_employee_is_not_restricted(self):
        client = self._client_for('gate.approved@test.com', status=User.ONBOARDING_COMPLETE)
        for path in ('/api/announcements/', '/api/leave/requests/', '/api/training/my/',
                     '/api/notifications/', '/api/employees/me/'):
            resp = client.get(path)
            self.assertNotEqual(resp.status_code, 403, f'{path} -> {resp.status_code}')

    def test_admins_and_managers_are_never_gated(self):
        roles = {
            'hr': make_role('gate_hr', permission_codenames=['employees.view']),
            'sysadmin': make_role('gate_sysadmin', permission_codenames=['settings.edit']),
            'manager': make_role('gate_manager', permission_codenames=EMPLOYEE_PERMS, can_manage_team=True),
        }
        for name, role in roles.items():
            client = self._client_for(f'gate.{name}@test.com', status=User.ONBOARDING_PENDING, role=role)
            resp = client.get('/api/announcements/')
            self.assertNotEqual(resp.status_code, 403, name)

    def test_superuser_is_never_gated(self):
        make_user('gate.root@test.com', role=None, onboarding_status=User.ONBOARDING_PENDING,
                  must_change_password=False, is_superuser=True, is_staff=True)
        client = APIClient()
        _login(client, 'gate.root@test.com')
        self.assertNotEqual(client.get('/api/announcements/').status_code, 403)


class AllowlistShapeTests(TestCase):
    """The allowlist is exact: lookalike paths are not let through."""

    def test_allowed(self):
        a, b = uuid.uuid4(), uuid.uuid4()
        for path in ('/api/login/', '/api/logout/', '/api/token/refresh/', '/api/change-password/',
                     '/api/forgot-password/', '/api/verify-otp/', '/api/reset-password/',
                     '/api/onboarding/', '/api/onboarding/step/2/', '/api/onboarding/documents/x/',
                     '/api/assessments/my/', f'/api/assessments/{a}/complete/', f'/api/assessments/{a}/retry/',
                     f'/api/assessments/{a}/respond/{b}/', '/api/attendance/face-registration/',
                     '/api/attendance/face-registration/me/', '/api/attendance/face-capture-telemetry/'):
            self.assertTrue(path_allowed_before_approval(path), path)

    def test_not_allowed(self):
        a = uuid.uuid4()
        for path in ('/api/onboardingX/', '/api/announcements/', '/api/attendance/today/',
                     '/api/attendance/face-registration/pending/', f'/api/attendance/face-registration/{a}/review/',
                     '/api/attendance/face-registration/register/', '/api/assessments/', f'/api/assessments/{a}/',
                     '/api/assessments/assign/', '/api/employees/me/', '/api/login/extra/'):
            self.assertFalse(path_allowed_before_approval(path), path)
