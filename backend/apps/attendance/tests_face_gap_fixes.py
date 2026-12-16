"""
Tests for the Face ID gap fixes (December 2026 gap analysis):

  * the main face descriptor is checked for plausibility at registration and at punch time;
  * an approver cannot register their own Face ID through the HR register endpoint, and every HR registration is audited;
  * face evidence that has authorised a punch cannot authorise another (replay), whatever capture session it carries;
  * two simultaneous punches cannot both pass the In/Out order check.
"""
from __future__ import annotations

import datetime
from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import AuditLog
from apps.attendance.models import AttendancePunch, FaceRegistrationRequest, FaceVerificationAttempt
from apps.attendance.serializers_face_registration import FaceRegistrationSubmitSerializer
from apps.attendance.serializers_my_attendance import PunchWriteSerializer
from apps.attendance.services_attendance import PunchService
from apps.attendance.services_face_descriptor import descriptor_problem
from apps.attendance.tests_face_verification import (
    MATCHING_EMBEDDING, _login, _make_approved_request, _set_face_verification_mandatory,
)


class DescriptorCheckTests(TestCase):
    def test_a_plausible_descriptor_passes(self):
        self.assertIsNone(descriptor_problem([0.1, 0.2, 0.3, 0.4]))
        self.assertIsNone(descriptor_problem([0.01 * i for i in range(128)]))

    def test_nan_infinity_zero_and_junk_are_refused(self):
        for bad in ([float('nan')] * 4, [float('inf')] * 4, [0.0] * 128, [50.0, 0.1], [True, 0.2], ['x', 0.2], [], None):
            self.assertIsNotNone(descriptor_problem(bad), bad)

    def test_too_long_is_refused(self):
        self.assertIsNotNone(descriptor_problem([0.1] * 1025))

    def test_length_is_enforced_only_when_a_dimension_is_set(self):
        self.assertIsNone(descriptor_problem([0.1] * 5))
        with override_settings(FACE_EMBEDDING_DIMENSION=128):
            self.assertIsNotNone(descriptor_problem([0.1] * 127))
            self.assertIsNone(descriptor_problem([0.1] * 128))

    def test_registration_serializer_refuses_bad_descriptors(self):
        payload = {'liveness_passed': True, 'consent_acknowledged': True}
        for bad in ([float('nan')] * 4, [0.0] * 4):
            serializer = FaceRegistrationSubmitSerializer(data={**payload, 'face_embedding': bad})
            self.assertFalse(serializer.is_valid())
            self.assertIn('face_embedding', serializer.errors)
        self.assertTrue(FaceRegistrationSubmitSerializer(data={**payload, 'face_embedding': [0.1, 0.2, 0.3]}).is_valid())

    def test_punch_serializer_refuses_bad_descriptors_but_allows_none(self):
        self.assertFalse(PunchWriteSerializer(data={'punch_type': 'IN', 'face_embedding': [float('inf')] * 4}).is_valid())
        self.assertTrue(PunchWriteSerializer(data={'punch_type': 'IN'}).is_valid())
        self.assertTrue(PunchWriteSerializer(data={'punch_type': 'IN', 'face_embedding': [0.1, 0.2]}).is_valid())


class HRRegistrationGuardTests(TestCase):
    def setUp(self):
        cache.clear()
        _set_face_verification_mandatory(True)
        self.client = APIClient()
        role = make_role('hr', permission_codenames=['facial_recognition.approve'])
        self.hr_user = make_user('gapfix-hr@test.com', role=role)
        self.target = make_user('gapfix-target@test.com')
        _login(self.client, 'gapfix-hr@test.com')

    def tearDown(self):
        cache.clear()

    def _register(self, employee, **overrides):
        payload = {
            'employee_uuid': str(employee.pk), 'face_embedding': [0.1, 0.2, 0.3, 0.4], 'liveness_passed': True,
            'liveness_score': 0.95, 'consent_acknowledged': True, 'consent_text_version': 'v2',
        }
        payload.update(overrides)
        return self.client.post(reverse('face-registration-hr-register'), payload, format='json')

    def test_an_approver_cannot_register_their_own_face(self):
        resp = self._register(self.hr_user)
        self.assertEqual(resp.status_code, 403, resp.data)
        self.assertFalse(FaceRegistrationRequest.objects.filter(employee=self.hr_user).exists())

    def test_a_bad_descriptor_is_refused(self):
        resp = self._register(self.target, face_embedding=[0.0, 0.0, 0.0, 0.0])
        self.assertEqual(resp.status_code, 422, resp.data)
        self.assertFalse(FaceRegistrationRequest.objects.filter(employee=self.target).exists())

    def test_registering_someone_else_is_audited_with_the_reason(self):
        resp = self._register(self.target, reason='Witnessed at the front desk')
        self.assertEqual(resp.status_code, 201, resp.data)
        entry = AuditLog.objects.get(action='face_registered_by_hr')
        self.assertEqual(entry.user_id, self.hr_user.pk)
        self.assertEqual(entry.changes['employee_id'], str(self.target.pk))
        self.assertFalse(entry.changes['replaced_active_face_id'])
        self.assertEqual(entry.changes['reason'], 'Witnessed at the front desk')
        self.assertIn('Witnessed at the front desk', FaceRegistrationRequest.objects.get(employee=self.target).notes)

    def test_replacing_a_working_face_is_flagged_in_the_audit_entry(self):
        self._register(self.target)
        self._register(self.target, face_embedding=[0.2, 0.3, 0.4, 0.5])
        flags = list(AuditLog.objects.filter(action='face_registered_by_hr').order_by('created_at').values_list(
            'changes__replaced_active_face_id', flat=True,
        ))
        self.assertEqual(flags, [False, True])

    def test_the_reason_stays_optional(self):
        self.assertEqual(self._register(self.target).status_code, 201)


class EvidenceReplayTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.employee = make_user(
            'gapfix-replay@test.com', role=make_role('employee'), password='TestPass123!',
            date_of_joining=datetime.date(2020, 1, 1),
        )
        _login(self.client, 'gapfix-replay@test.com')
        _set_face_verification_mandatory(True)
        _make_approved_request(self.employee)

    def tearDown(self):
        cache.clear()

    def _punch(self, punch_type, embedding, session='session-aaaa-1111'):
        return self.client.post(reverse('attendance-punch'), {
            'punch_type': punch_type, 'attendance_mode': 'office', 'face_embedding': embedding,
            'liveness_passed': True, 'capture_session_id': session,
        }, format='json')

    def test_the_same_evidence_cannot_authorise_a_second_punch_even_in_the_same_session(self):
        self.assertEqual(self._punch('IN', MATCHING_EMBEDDING).status_code, 200)
        replay = self._punch('OUT', MATCHING_EMBEDDING)  # same numbers, same session id: used to slip past the replay check
        self.assertNotEqual(replay.status_code, 200, replay.data)
        self.assertEqual(AttendancePunch.objects.filter(employee=self.employee).count(), 1)
        self.assertTrue(FaceVerificationAttempt.objects.filter(
            employee=self.employee, rejection_reason=FaceVerificationAttempt.REJECTION_REPLAY,
        ).exists())

    def test_a_fresh_capture_still_works_for_the_next_punch(self):
        self.assertEqual(self._punch('IN', MATCHING_EMBEDDING).status_code, 200)
        fresh = [value + 0.0002 for value in MATCHING_EMBEDDING]
        self.assertEqual(self._punch('OUT', fresh, session='session-bbbb-2222').status_code, 200)

    def test_evidence_is_not_spent_when_the_punch_was_not_saved(self):
        # A punch refused before it is saved (here: an OUT with nobody clocked in) must not burn the capture.
        self.assertEqual(self._punch('OUT', MATCHING_EMBEDDING).status_code, 400)
        self.assertEqual(self._punch('IN', MATCHING_EMBEDDING).status_code, 200)


class DuplicatePunchTests(TestCase):
    def setUp(self):
        cache.clear()
        self.employee = make_user('gapfix-dup@test.com', role=make_role('employee'), date_of_joining=datetime.date(2020, 1, 1))

    def tearDown(self):
        cache.clear()

    def _record(self, punch_type='IN'):
        return PunchService.record_punch(self.employee, {'punch_type': punch_type, 'attendance_mode': 'office', 'is_secure': True})

    def test_a_second_in_is_refused_normally(self):
        self._record()
        with self.assertRaises(ValueError):
            self._record()

    def test_the_order_is_checked_again_under_the_lock(self):
        # Simulates two simultaneous requests: the early check of the second one ran before the first was saved, so it
        # passes; the re-check under the per-employee lock, just before saving, must still refuse it.
        self._record()
        real_check = PunchService._check_punch_sequence
        calls = []

        def early_check_passes_later_checks_are_real(*args, **kwargs):
            calls.append(1)
            return None if len(calls) == 1 else real_check(*args, **kwargs)

        with patch.object(PunchService, '_check_punch_sequence', side_effect=early_check_passes_later_checks_are_real):
            with self.assertRaises(ValueError) as caught:
                self._record()
        self.assertEqual(len(calls), 2)
        self.assertIn('already clocked in', str(caught.exception))
        self.assertEqual(AttendancePunch.objects.filter(employee=self.employee).count(), 1)
