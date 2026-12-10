"""Phase 2 of the Dec 2026 Face ID plan: per-capture signals and the passive liveness gate (web and voice alike)."""
from __future__ import annotations

import math

from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse

from apps.accounts.factories import make_role, make_user
from apps.attendance.models import AttendancePunch, FaceVerificationAttempt
from apps.attendance.services_face_gates import PASSIVE_LIVENESS_MESSAGE
from apps.attendance.services_face_matching import FaceVerificationService
from apps.attendance.services_face_signals import SignalsError, clean_signals, store_signals, take_signals
from apps.attendance.tests_face_templates import FaceUpgradeTestBase, _capture

UNIT_128 = [1 / math.sqrt(128)] * 128
ENFORCED = {'FACE_PASSIVE_LIVENESS_MIN_SCORE': 0.8}


class SignalsStoreTests(FaceUpgradeTestBase):
    def test_round_trip_is_single_use_and_per_employee(self):
        store_signals(self.employee, 'sess-0001', {'passive_liveness_score': 0.9, 'passive_liveness_model': 'm1'})
        other = make_user('signals-other@test.com', role=make_role('sig_other'), branch='Face Test Office')
        self.assertEqual(take_signals(other, 'sess-0001'), {})
        self.assertEqual(take_signals(self.employee, 'sess-0001')['passive_liveness_score'], 0.9)
        self.assertEqual(take_signals(self.employee, 'sess-0001'), {})

    def test_the_cached_value_is_encrypted(self):
        store_signals(self.employee, 'sess-0002', {'shadow_embedding': UNIT_128, 'shadow_model_version': 'v2'})
        raw = cache.get(f'face-capture-signals:{self.employee.pk}:sess-0002')
        self.assertIsInstance(raw, str)
        self.assertNotIn('shadow_embedding', raw)
        self.assertNotIn('0.0883', raw)

    def test_validation(self):
        bad = [
            {'passive_liveness_score': 1.5}, {'passive_liveness_score': -0.1}, {'passive_liveness_score': True},
            {'shadow_embedding': [0.1] * 10, 'shadow_model_version': 'v'},
            {'shadow_embedding': [0.5] * 128, 'shadow_model_version': 'v'},        # not unit length
            {'shadow_embedding': UNIT_128},                                         # no version
            {'shadow_embedding': UNIT_128[:-1] + [float('nan')], 'shadow_model_version': 'v'},
        ]
        for payload in bad:
            with self.assertRaises(SignalsError, msg=str(payload)[:60]):
                clean_signals(payload)
        self.assertEqual(clean_signals({'unknown': 1}), {})

    def test_endpoint(self):
        url = reverse('face-capture-signals')
        ok = self.client.post(url, {'capture_session_id': 'sess-endpoint-1', 'passive_liveness_score': 0.7}, format='json')
        self.assertEqual(ok.status_code, 200, ok.data)
        self.assertEqual(ok.data['data']['signals'], ['passive_liveness_model', 'passive_liveness_score'])
        bad = self.client.post(url, {'capture_session_id': 'bad id', 'passive_liveness_score': 0.7}, format='json')
        self.assertEqual(bad.status_code, 422)
        not_unit = self.client.post(url, {
            'capture_session_id': 'sess-endpoint-2', 'shadow_embedding': [0.5] * 128, 'shadow_model_version': 'v',
        }, format='json')
        self.assertEqual(not_unit.status_code, 422)


class PassiveLivenessGateTests(FaceUpgradeTestBase):
    def _punch_with_score(self, score):
        self.session += 1
        session = f'passive-session-{self.session}'
        if score is not None:
            store_signals(self.employee, session, {'passive_liveness_score': score, 'passive_liveness_model': 'fas-v1'})
        return self._punch(face_embedding=_capture(0.30, axis=self.session), liveness_passed=True,
                           capture_session_id=session)

    def test_switch_off_the_score_is_recorded_but_never_decides(self):
        self.assertEqual(self._punch_with_score(0.05).status_code, 200)
        attempt = FaceVerificationAttempt.objects.get()
        self.assertEqual(attempt.passive_liveness_score, 0.05)
        self.assertEqual(attempt.passive_liveness_model, 'fas-v1')

    @override_settings(**ENFORCED)
    def test_switch_on_a_low_score_is_refused(self):
        resp = self._punch_with_score(0.5)
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(resp.data['message'], PASSIVE_LIVENESS_MESSAGE)
        attempt = FaceVerificationAttempt.objects.get()
        self.assertEqual(attempt.rejection_reason, 'liveness_failed')
        self.assertEqual(attempt.passive_liveness_score, 0.5)
        self.assertFalse(AttendancePunch.objects.exists())

    @override_settings(**ENFORCED)
    def test_switch_on_a_missing_score_is_refused(self):
        self.assertEqual(self._punch_with_score(None).status_code, 403)

    @override_settings(**ENFORCED)
    def test_switch_on_a_good_score_is_accepted(self):
        self.assertEqual(self._punch_with_score(0.95).status_code, 200)

    @override_settings(**ENFORCED)
    def test_the_voice_path_is_held_to_the_same_rule(self):
        outcome = FaceVerificationService.verify_for_punch(
            self.employee, 'voice', _capture(0.30), capture_session_id='voice-sess-01', liveness_passed=True,
        )
        self.assertFalse(outcome.is_match)
        self.assertEqual(outcome.rejection_message, PASSIVE_LIVENESS_MESSAGE)
        store_signals(self.employee, 'voice-sess-02', {'passive_liveness_score': 0.99})
        outcome = FaceVerificationService.verify_for_punch(
            self.employee, 'voice', _capture(0.30, axis=3), capture_session_id='voice-sess-02', liveness_passed=True,
        )
        self.assertTrue(outcome.is_match)
