"""Phase 2 of the Dec 2026 Face ID plan: the server-issued head-turn direction for each punch capture session."""
from __future__ import annotations

from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.attendance.models import AttendancePunch, FaceVerificationAttempt
from apps.attendance.services_face_challenge import MISSING_CHALLENGE_MESSAGE, issue_challenge
from apps.attendance.tests_face_id_policy import _login
from apps.attendance.tests_face_templates import FaceUpgradeTestBase, _capture

ENFORCED = {'FACE_DIRECTED_TURN_CHALLENGE': True}


class FaceChallengeEndpointTests(FaceUpgradeTestBase):
    def _ask(self, client, session='a1b2c3d4-0000'):
        return client.post(reverse('face-challenge'), {'capture_session_id': session}, format='json')

    def test_issues_left_or_right(self):
        directions = {self._ask(self.client, f'sess-{n:04d}-x').data['data']['direction'] for n in range(30)}
        self.assertTrue(directions <= {'left', 'right'})
        self.assertEqual(directions, {'left', 'right'})   # 30 draws: both directions (chance of failing ~2e-9)

    def test_rejects_a_malformed_session_id(self):
        for bad in ('', 'short', 'has spaces in it', 'x' * 65, '<script>'):
            self.assertEqual(self._ask(self.client, bad).status_code, 422, bad)

    def test_needs_a_signed_in_user(self):
        self.assertIn(self._ask(APIClient()).status_code, (401, 403))


class FaceChallengeEnforcementTests(FaceUpgradeTestBase):
    def _punch_with_challenge(self, *, issue_for=None, punch_type='IN'):
        self.session += 1
        session = f'challenge-session-{self.session}'
        issue_challenge(issue_for or self.employee, session)
        return self._punch(
            face_embedding=_capture(0.30, axis=self.session), liveness_passed=True, liveness_score=0.9,
            capture_session_id=session, punch_type=punch_type,
        )

    def test_switch_off_a_punch_without_a_challenge_is_accepted(self):
        self.assertEqual(self._face_punch(_capture(0.30)).status_code, 200)

    @override_settings(**ENFORCED)
    def test_switch_on_a_punch_without_a_challenge_is_refused_and_recorded(self):
        resp = self._face_punch(_capture(0.30))
        self.assertEqual(resp.status_code, 403, resp.data)
        self.assertEqual(resp.data['message'], MISSING_CHALLENGE_MESSAGE)
        self.assertFalse(AttendancePunch.objects.exists())
        self.assertTrue(FaceVerificationAttempt.objects.filter(rejection_reason='liveness_failed').exists())

    @override_settings(**ENFORCED)
    def test_switch_on_a_punch_with_its_challenge_is_accepted(self):
        self.assertEqual(self._punch_with_challenge().status_code, 200)

    @override_settings(**ENFORCED)
    def test_a_challenge_is_spent_once(self):
        session = 'reused-session-0001'
        issue_challenge(self.employee, session)
        first = self._punch(face_embedding=_capture(0.30, axis=1), liveness_passed=True, capture_session_id=session)
        self.assertEqual(first.status_code, 200)
        second = self._punch(face_embedding=_capture(0.30, axis=2), liveness_passed=True, capture_session_id=session,
                             punch_type='OUT')
        self.assertEqual(second.status_code, 403)

    @override_settings(**ENFORCED)
    def test_another_employees_challenge_does_not_count(self):
        other = make_user('challenge-other@test.com', role=make_role('chal_other'), branch='Face Test Office')
        self.assertEqual(self._punch_with_challenge(issue_for=other).status_code, 403)

    @override_settings(**ENFORCED)
    def test_an_expired_challenge_does_not_count(self):
        session = 'expired-session-0001'
        issue_challenge(self.employee, session)
        cache.clear()   # what the TTL does after CHALLENGE_TTL_SECONDS
        resp = self._punch(face_embedding=_capture(0.30), liveness_passed=True, capture_session_id=session)
        self.assertEqual(resp.status_code, 403)

    @override_settings(**ENFORCED)
    def test_the_endpoint_and_the_punch_work_together(self):
        client = APIClient()
        _login(client, 'new-hire@test.com')
        session = 'end-to-end-session-01'
        direction = client.post(reverse('face-challenge'), {'capture_session_id': session}, format='json')
        self.assertIn(direction.data['data']['direction'], ('left', 'right'))
        resp = client.post(reverse('attendance-punch'), {
            'punch_type': 'IN', 'attendance_mode': 'office', 'latitude': 17.46, 'longitude': 78.36,
            'face_embedding': _capture(0.30), 'liveness_passed': True, 'capture_session_id': session,
        }, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
