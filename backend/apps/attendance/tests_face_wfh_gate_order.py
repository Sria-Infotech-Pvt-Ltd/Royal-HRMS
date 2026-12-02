"""The location / work-from-home gate refuses a bad punch BEFORE the face check runs (ported from Royal 3107fbc9, for Aira).

Why the order matters: every face check writes a FaceVerificationAttempt row, and failed attempts count toward the
face lockout. If the face check ran first, an employee punching from the wrong place would leave an audit row and burn
lockout attempts. Every refusal below therefore asserts ZERO attempt rows (the face service never ran) and no punch, and
a positive control proves the same employee, face and descriptor succeed once the WFH requirement is met.

Aira specifics: the WFH request is approved only after the LAST level (REQ_APPROVED); `make_role` creates an Aira seat.
"""
from __future__ import annotations

from django.urls import reverse
from django.utils import timezone

from apps.attendance.models import AttendancePunch, FaceRegistrationRequest, FaceVerificationAttempt
from apps.attendance.tests_face_id_policy import FaceIdTestBase, _embedding, set_face_rules
from apps.hrms.models import REQ_APPROVED, REQ_PENDING, WorkFromHomeRequest

HOME_LAT, HOME_LON = 17.385000, 78.486000
REGISTERED = _embedding(0.1)
MATCHING = [v + 0.001 for v in REGISTERED]
MISMATCHED = _embedding(0.9)


class WfhGateRunsBeforeFaceCheckTests(FaceIdTestBase):
    def setUp(self):
        super().setUp()
        set_face_rules(mandatory=True, fallback='none')
        FaceRegistrationRequest.objects.create(
            employee=self.employee, face_embedding=REGISTERED, liveness_passed=True, liveness_score=0.9,
            status=FaceRegistrationRequest.STATUS_APPROVED, is_active=True,
        )

    def _wfh_request(self, status: str = REQ_APPROVED) -> WorkFromHomeRequest:
        today = timezone.localdate()
        return WorkFromHomeRequest.objects.create(
            employee=self.employee, start_date=today, end_date=today, latitude=HOME_LAT, longitude=HOME_LON,
            status=status, location_source='gps',
        )

    def _wfh_punch(self, **extra):
        payload = {
            'punch_type': 'IN', 'attendance_mode': 'wfh', 'liveness_passed': True, 'liveness_score': 0.9,
            'capture_session_id': 'wfh-gate',
        }
        payload.update(extra)
        return self.client.post(reverse('attendance-punch'), payload, format='json')

    def _assert_refused_before_face_check(self, resp) -> None:
        self.assertIn(resp.status_code, (400, 403), resp.data)
        self.assertFalse(AttendancePunch.objects.filter(employee=self.employee).exists())
        self.assertEqual(
            FaceVerificationAttempt.objects.filter(employee=self.employee).count(), 0,
            'the face check ran even though the WFH gate should have refused first',
        )

    def test_no_approved_wfh_request_is_refused_before_the_face_check(self):
        self._assert_refused_before_face_check(
            self._wfh_punch(face_embedding=MATCHING, latitude=HOME_LAT, longitude=HOME_LON),
        )

    def test_a_wrong_face_leaves_no_attempt_when_wfh_is_not_approved(self):
        # A bad face must not even be evaluated (so it cannot count toward the lockout) when the location gate refused.
        self._assert_refused_before_face_check(
            self._wfh_punch(face_embedding=MISMATCHED, latitude=HOME_LAT, longitude=HOME_LON),
        )

    def test_a_request_still_waiting_for_the_last_approver_is_refused_before_the_face_check(self):
        self._wfh_request(status=REQ_PENDING)
        self._assert_refused_before_face_check(
            self._wfh_punch(face_embedding=MATCHING, latitude=HOME_LAT, longitude=HOME_LON),
        )

    def test_no_gps_is_refused_before_the_face_check(self):
        self._wfh_request()
        self._assert_refused_before_face_check(self._wfh_punch(face_embedding=MATCHING))

    def test_outside_the_declared_location_is_refused_before_the_face_check(self):
        self._wfh_request()
        # About 140 km from the approved point, far outside the WFH radius.
        self._assert_refused_before_face_check(
            self._wfh_punch(face_embedding=MATCHING, latitude=HOME_LAT + 1.0, longitude=HOME_LON + 1.0),
        )

    def test_control_a_valid_wfh_punch_reaches_the_face_check_and_succeeds(self):
        self._wfh_request()
        resp = self._wfh_punch(face_embedding=MATCHING, latitude=HOME_LAT, longitude=HOME_LON)
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertTrue(AttendancePunch.objects.get(employee=self.employee).face_verified)
        attempt = FaceVerificationAttempt.objects.get(employee=self.employee)
        self.assertTrue(attempt.is_match)
