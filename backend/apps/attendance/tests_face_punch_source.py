"""The punch `source` can no longer be used to skip Face ID (P0 security fix, 2026-11-30).

Before: verify_for_punch only checked web/voice punches and the punch endpoint accepted mobile/biometric/manual from the
client, so anyone could send source=mobile from a browser and punch with no face while Face ID was on. Now every
self-service punch (web, voice, mobile; IN and OUT) is checked, manual/biometric are refused by the endpoint, and the
service fails closed for any source. Aira's own rules stay: the seat-based exemption (superuser or settings.edit holder),
the Face ID fallback policy, and HR manual punches, which are created server-side and never come through the endpoint.
"""
from __future__ import annotations

import datetime

from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.attendance.models import AttendancePunch, AttendanceRecord, FaceRegistrationRequest
from apps.attendance.services_face_matching import FaceVerificationService
from apps.attendance.services_manual_punches import sync_manual_punches
from apps.attendance.tests_face_id_policy import OFFICE_LAT, OFFICE_LON, FaceIdTestBase, _embedding, set_face_rules

REGISTERED = _embedding(0.1)


def _matching(offset: float) -> list:
    # A tiny, distinct shift per capture: well inside the 0.6 match distance, and a different fingerprint each time so
    # the anti-replay check (identical descriptor) never fires between a punch in and a punch out.
    return [v + offset for v in REGISTERED]


class PunchSourceCannotSkipFaceIdTests(FaceIdTestBase):
    def setUp(self):
        super().setUp()
        set_face_rules(mandatory=True, fallback='none')
        FaceRegistrationRequest.objects.create(
            employee=self.employee, face_embedding=REGISTERED, liveness_passed=True, liveness_score=0.9,
            status=FaceRegistrationRequest.STATUS_APPROVED, is_active=True,
        )

    def _face(self, offset: float, session: str) -> dict:
        return {
            'face_embedding': _matching(offset), 'liveness_passed': True, 'liveness_score': 0.9,
            'capture_session_id': session,
        }

    def test_manual_and_biometric_are_refused_for_punch_in_and_out(self):
        for source in ('manual', 'biometric'):
            for punch_type in ('IN', 'OUT'):
                resp = self._punch(source=source, punch_type=punch_type)
                self.assertEqual(resp.status_code, 422, (source, punch_type, resp.data))
        self.assertFalse(AttendancePunch.objects.exists())

    def test_unknown_source_values_are_refused(self):
        for source in ('system', 'kiosk', 'WEB', ''):
            resp = self._punch(source=source)
            self.assertEqual(resp.status_code, 422, (source, resp.data))
        self.assertFalse(AttendancePunch.objects.exists())

    def test_mobile_without_a_face_is_refused(self):
        # The exact bypass: before the fix this answered 200 and recorded an unverified punch.
        resp = self._punch(source='mobile')
        self.assertEqual(resp.status_code, 400, resp.data)
        self.assertIn('face verification is required', resp.data['message'].lower())
        self.assertFalse(AttendancePunch.objects.exists())

    def test_mobile_with_the_wrong_face_is_refused(self):
        resp = self._punch(source='mobile', **{**self._face(0.0, 'm-bad'), 'face_embedding': _embedding(0.9)})
        self.assertEqual(resp.status_code, 403, resp.data)
        self.assertFalse(AttendancePunch.objects.exists())

    def test_mobile_with_a_matching_face_is_accepted_and_marked_verified(self):
        resp = self._punch(source='mobile', **self._face(0.001, 'm-ok'))
        self.assertEqual(resp.status_code, 200, resp.data)
        punch = AttendancePunch.objects.get(employee=self.employee)
        self.assertEqual(punch.source, AttendancePunch.SOURCE_MOBILE)
        self.assertTrue(punch.face_verified)

    def test_punch_out_is_checked_like_punch_in(self):
        self.assertEqual(self._punch(**self._face(0.001, 's-in')).status_code, 200)
        self.assertEqual(self._punch(punch_type='OUT').status_code, 400)                      # no face
        self.assertEqual(self._punch(punch_type='OUT', source='mobile').status_code, 400)     # no face, other label
        resp = self._punch(punch_type='OUT', **self._face(0.002, 's-out'))
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(AttendancePunch.objects.filter(employee=self.employee, face_verified=True).count(), 2)

    def test_the_service_itself_fails_closed_for_any_source(self):
        # Defence in depth: even a caller that bypassed the serializer cannot skip the check by its source label.
        for source in ('web', 'voice', 'mobile', 'manual', 'biometric', 'system', 'anything'):
            outcome = FaceVerificationService.verify_for_punch(self.employee, source, None)
            self.assertTrue(outcome.required, source)
            self.assertIsNotNone(outcome.rejection_message, source)


class AiraRulesStillApplyTests(FaceIdTestBase):
    """Aira's seat-based hierarchy, not Royal's roles: exemption, fallback and HR entries are unchanged by the fix."""

    # set_face_rules is called once per test (it creates an admin user with a fixed email, so a second call collides).

    def _punch_as(self, email: str, **extra):
        client = APIClient()
        client.post(reverse('login'), {'email': email, 'password': 'TestPass123!'}, format='json')
        payload = {'punch_type': 'IN', 'attendance_mode': 'office', 'latitude': OFFICE_LAT, 'longitude': OFFICE_LON}
        payload.update(extra)
        return client.post(reverse('attendance-punch'), payload, format='json')

    def test_a_system_admin_seat_is_still_exempt_on_mobile(self):
        set_face_rules(mandatory=True, fallback='none')
        make_user(
            'seat-admin@test.com', role=make_role('src_sysadmin', permission_codenames=['settings.edit']),
            branch='Face Test Office', full_name='Seat Admin', employee_id='SA9',
        )
        self.assertEqual(self._punch_as('seat-admin@test.com', source='mobile').status_code, 200)

    def test_an_hr_seat_without_settings_edit_is_not_exempt_on_mobile(self):
        set_face_rules(mandatory=True, fallback='none')
        make_user(
            'seat-hr@test.com', role=make_role('src_hr', permission_codenames=['attendance.edit', 'facial_recognition.approve']),
            branch='Face Test Office', full_name='Seat HR', employee_id='HR9',
        )
        self.assertEqual(self._punch_as('seat-hr@test.com', source='mobile').status_code, 400)

    def test_the_fallback_policy_still_lets_an_unregistered_new_hire_punch_on_mobile_flagged(self):
        set_face_rules(mandatory=True, fallback='until_approved')
        resp = self._punch(source='mobile')
        self.assertEqual(resp.status_code, 200, resp.data)
        punch = AttendancePunch.objects.get(employee=self.employee)
        self.assertTrue(punch.face_fallback)
        self.assertFalse(punch.face_verified)

    def test_hr_manual_entry_still_creates_a_manual_punch_with_face_id_on(self):
        set_face_rules(mandatory=True, fallback='none')
        created = sync_manual_punches(
            self.employee, timezone.localdate(), datetime.time(9, 0), None, AttendanceRecord.STATUS_PRESENT,
        )
        self.assertEqual(created, 1)
        punch = AttendancePunch.objects.get(employee=self.employee)
        self.assertEqual(punch.source, AttendancePunch.SOURCE_MANUAL)
