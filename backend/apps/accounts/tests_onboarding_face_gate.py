"""
Tests for the onboarding submit gate on Face ID registration
(OnboardingView._submit — apps/accounts/views.py) — only enforced when the
org-wide Face ID Verification toggle (AttendanceFaceVerificationRules, see
apps.attendance) is mandatory. Split out of tests.py to keep it under the
300-line convention.
"""
from __future__ import annotations

from unittest import mock

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import EmployeeDocument, EmployeeProfile, User
from apps.attendance.models import (
    AttendanceFaceVerificationRules,
    AttendanceSettings,
    FaceRegistrationRequest,
)
from config.test_runner import TEST_COMPANY_CODE


def _login(client: APIClient, email: str, password: str = 'TestPass123!'):
    resp = client.post(
        reverse('login'),
        {'company_code': TEST_COMPANY_CODE, 'email': email, 'password': password},
        format='json',
    )
    assert resp.status_code == 200, resp.data
    return resp


def _set_face_verification_mandatory(is_mandatory: bool) -> None:
    settings, _ = AttendanceSettings.objects.get_or_create(is_active=True)
    AttendanceFaceVerificationRules.objects.update_or_create(
        settings=settings, defaults={'is_mandatory': is_mandatory},
    )


def _complete_profile(user) -> EmployeeProfile:
    """Fills every field _submit() requires, except documents/face ID."""
    return EmployeeProfile.objects.create(
        user=user,
        date_of_birth='1995-01-01', gender=EmployeeProfile.GENDER_MALE,
        marital_status=EmployeeProfile.MARITAL_SINGLE, father_name='Test Father',
        current_address='123 Test Street',
        highest_qualification='B.Tech', institution='Test University', year_of_passing=2017,
        account_holder_name='Test User', account_type=EmployeeProfile.ACCOUNT_SAVINGS,
        account_number='1234567890', ifsc_code='SBIN0001234',
        bank_name='State Bank', bank_branch_name='Main Branch',
        emergency_name='Emergency Contact', emergency_relationship='Parent',
        emergency_phone='9999999999',
        # The PAN card is uploaded below, so its number is mandatory too.
        pan_number='ABCDE1234F',
    )


def _upload_required_documents(user) -> None:
    for doc_type in (EmployeeDocument.TYPE_PAN, EmployeeDocument.TYPE_AADHAAR, EmployeeDocument.TYPE_DEGREE):
        EmployeeDocument.objects.create(
            user=user, document_type=doc_type,
            file='documents/2026/01/dummy.pdf', file_name='dummy.pdf', file_size=1024,
        )


class OnboardingFaceGateTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.user   = make_user('onboard-face@test.com', role=make_role('employee_onboard_face'),
                             onboarding_status=User.ONBOARDING_PENDING)
        _login(self.client, 'onboard-face@test.com')
        _complete_profile(self.user)
        _upload_required_documents(self.user)

    def _submit(self):
        return self.client.post(reverse('onboarding'), {}, format='json')

    def test_submit_succeeds_without_face_registration_when_toggle_is_off(self):
        _set_face_verification_mandatory(False)
        resp = self._submit()
        self.assertEqual(resp.status_code, 200, resp.data)

    def test_submit_is_blocked_without_face_registration_when_mandatory(self):
        _set_face_verification_mandatory(True)
        resp = self._submit()
        self.assertEqual(resp.status_code, 400, resp.data)
        self.assertIn('face id registration', resp.data['message'].lower())

        self.user.refresh_from_db()
        self.assertNotEqual(self.user.onboarding_status, self.user.ONBOARDING_SUBMITTED)

    def test_submit_succeeds_with_pending_face_registration_when_mandatory(self):
        _set_face_verification_mandatory(True)
        FaceRegistrationRequest.objects.create(
            employee=self.user, face_embedding=[0.1, 0.2, 0.3], liveness_passed=True,
        )
        resp = self._submit()
        self.assertEqual(resp.status_code, 200, resp.data)

        self.user.refresh_from_db()
        self.assertEqual(self.user.onboarding_status, self.user.ONBOARDING_SUBMITTED)

    # ── Face ID statuses ────────────────────────────────────────────────────

    def _face(self, status):
        return FaceRegistrationRequest.objects.create(
            employee=self.user, face_embedding=[0.1, 0.2, 0.3], liveness_passed=True, status=status,
        )

    def test_approved_face_registration_allows_submission(self):
        _set_face_verification_mandatory(True)
        self._face(FaceRegistrationRequest.STATUS_APPROVED)
        self.assertEqual(self._submit().status_code, 200)

    def test_rejected_face_registration_must_be_registered_again(self):
        _set_face_verification_mandatory(True)
        self._face(FaceRegistrationRequest.STATUS_REJECTED)
        resp = self._submit()
        self.assertEqual(resp.status_code, 400, resp.data)
        self.assertIn('rejected', resp.data['message'].lower())
        self.assertEqual(resp.data['data']['step'], 5)     # the portal jumps to the Face ID step
        self.user.refresh_from_db()
        self.assertNotEqual(self.user.onboarding_status, self.user.ONBOARDING_SUBMITTED)

        self._face(FaceRegistrationRequest.STATUS_PENDING)  # registered again, awaiting HR
        self.assertEqual(self._submit().status_code, 200)

    def test_face_id_never_blocks_when_the_face_attendance_module_is_off(self):
        # Mandatory toggle left on, but without the module the candidate can't register at all.
        _set_face_verification_mandatory(True)
        with mock.patch('apps.tenants.access.module_enabled', return_value=False):
            state = self.client.get(reverse('onboarding')).data['data']
            self.assertFalse(state['face_required'])
            self.assertEqual(self._submit().status_code, 200)

    def test_portal_state_reports_the_face_requirement_and_status(self):
        _set_face_verification_mandatory(True)
        state = self.client.get(reverse('onboarding')).data['data']
        self.assertTrue(state['face_required'])
        self.assertFalse(state['face_complete'])
        self.assertIsNone(state['face_status'])

        self._face(FaceRegistrationRequest.STATUS_REJECTED)
        state = self.client.get(reverse('onboarding')).data['data']
        self.assertEqual(state['face_status'], 'rejected')
        self.assertFalse(state['face_complete'])

        self._face(FaceRegistrationRequest.STATUS_PENDING)
        state = self.client.get(reverse('onboarding')).data['data']
        self.assertEqual(state['face_status'], 'pending')
        self.assertTrue(state['face_complete'])

        _set_face_verification_mandatory(False)
        cache.clear()
        state = self.client.get(reverse('onboarding')).data['data']
        self.assertFalse(state['face_required'])
        self.assertTrue(state['face_complete'])
