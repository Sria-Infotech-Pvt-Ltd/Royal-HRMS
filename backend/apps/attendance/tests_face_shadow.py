"""Phase 3 of the Dec 2026 Face ID plan: the new recognition model, run silently, enrolled without re-registration."""
from __future__ import annotations

import math
from datetime import timedelta
from io import StringIO

from django.core.management import call_command
from django.test import override_settings
from django.utils import timezone

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import AuditLog
from apps.attendance.models import (
    AttendancePunch, FaceRegistrationRequest, FaceShadowSample, FaceTemplate, FaceVerificationAttempt,
)
from apps.attendance.services_face_matching import activate_registration
from apps.attendance.services_face_signals import store_signals
from apps.attendance.tests_face_templates import REGISTERED, FaceUpgradeTestBase, _capture

V2 = 'v2-test-model'
SHADOW_ON = {'FACE_SHADOW_MODEL_VERSION': V2}
PRIMARY_ON = {**SHADOW_ON, 'FACE_SHADOW_PRIMARY': True, 'FACE_SHADOW_MATCH_MAX_DISTANCE': 0.6, 'FACE_SHADOW_REJECT_BAND': 0.05}


def unit_at(distance: float, axis: int = 1, length: int = 128) -> list:
    """Unit vector exactly `distance` (Euclidean) away from the base unit vector e0, tilted towards `axis`."""
    angle = 2 * math.asin(distance / 2)
    vector = [0.0] * length
    vector[0] = math.cos(angle)
    vector[axis] = math.sin(angle)
    return vector


BASE = unit_at(0.0)


class ShadowTestBase(FaceUpgradeTestBase):
    def _punch_with_shadow(self, legacy_distance: float, shadow: list | None, *, version: str = V2, axis: int = 0,
                           punch_type: str = 'IN'):
        self.session += 1
        session = f'shadow-session-{self.session:04d}'
        if shadow is not None:
            store_signals(self.employee, session, {'shadow_embedding': shadow, 'shadow_model_version': version})
        return self._punch(face_embedding=_capture(legacy_distance, axis=axis or self.session), liveness_passed=True,
                           capture_session_id=session, punch_type=punch_type)

    def _reference(self, vector=None) -> FaceTemplate:
        return FaceTemplate.objects.create(
            employee=self.employee, registration=self.registration, model_version=V2,
            source=FaceTemplate.SOURCE_SHADOW_ENROLMENT, embedding=vector or BASE, anchor_distance=0.3,
        )

    def _sample(self, vector, days_ago: int) -> FaceShadowSample:
        sample = FaceShadowSample.objects.create(
            employee=self.employee, registration=self.registration, model_version=V2, embedding=vector, legacy_distance=0.3,
        )
        FaceShadowSample.objects.filter(pk=sample.pk).update(created_at=timezone.now() - timedelta(days=days_ago))
        return sample


class SilentEnrolmentTests(ShadowTestBase):
    def test_nothing_happens_without_a_configured_model(self):
        self.assertEqual(self._punch_with_shadow(0.30, unit_at(0.1)).status_code, 200)
        self.assertFalse(FaceShadowSample.objects.exists())

    @override_settings(**SHADOW_ON)
    def test_a_confident_punch_stores_a_sample(self):
        self.assertEqual(self._punch_with_shadow(0.30, unit_at(0.1)).status_code, 200)
        sample = FaceShadowSample.objects.get()
        self.assertEqual(sample.model_version, V2)
        self.assertAlmostEqual(sample.legacy_distance, 0.30, places=3)
        self.assertFalse(FaceTemplate.objects.filter(source=FaceTemplate.SOURCE_SHADOW_ENROLMENT).exists())

    @override_settings(**SHADOW_ON)
    def test_an_only_good_punch_or_another_model_stores_nothing(self):
        self.assertEqual(self._punch_with_shadow(0.50, unit_at(0.1)).status_code, 200)
        self.assertEqual(self._punch_with_shadow(0.30, unit_at(0.1), version='other', punch_type='OUT').status_code, 200)
        self.assertFalse(FaceShadowSample.objects.exists())

    @override_settings(**SHADOW_ON)
    def test_three_consistent_samples_on_two_days_become_the_reference(self):
        self._sample(unit_at(0.10, axis=2), days_ago=2)
        self._sample(unit_at(0.10, axis=3), days_ago=1)
        self.assertEqual(self._punch_with_shadow(0.30, unit_at(0.10, axis=4)).status_code, 200)
        reference = FaceTemplate.objects.get(source=FaceTemplate.SOURCE_SHADOW_ENROLMENT)
        self.assertEqual(reference.model_version, V2)
        self.assertAlmostEqual(math.sqrt(sum(v * v for v in reference.embedding)), 1.0, places=6)
        self.assertFalse(FaceShadowSample.objects.exists())       # data minimisation: samples go once enrolled
        self.assertTrue(AuditLog.objects.filter(action='face_shadow_enrolled').exists())

    @override_settings(**SHADOW_ON)
    def test_samples_from_one_day_only_are_not_enough(self):
        self._sample(unit_at(0.1, axis=2), days_ago=0)
        self._sample(unit_at(0.1, axis=3), days_ago=0)
        self._punch_with_shadow(0.30, unit_at(0.1, axis=4))
        self.assertFalse(FaceTemplate.objects.filter(source=FaceTemplate.SOURCE_SHADOW_ENROLMENT).exists())

    @override_settings(**SHADOW_ON, FACE_SHADOW_ENROL_MAX_SPREAD=0.3)
    def test_samples_that_disagree_are_not_enrolled(self):
        self._sample(unit_at(0.0), days_ago=2)
        self._sample(unit_at(1.2, axis=3), days_ago=1)
        self._punch_with_shadow(0.30, unit_at(0.1, axis=4))
        self.assertFalse(FaceTemplate.objects.filter(source=FaceTemplate.SOURCE_SHADOW_ENROLMENT).exists())
        self.assertEqual(FaceShadowSample.objects.count(), 3)

    @override_settings(**SHADOW_ON)
    def test_a_registration_carrying_the_new_model_descriptor_enrols_on_approval(self):
        request = FaceRegistrationRequest.objects.create(
            employee=self.employee, face_embedding=REGISTERED, liveness_passed=True,
            status=FaceRegistrationRequest.STATUS_APPROVED, shadow_embedding=unit_at(0.05), shadow_model_version=V2,
        )
        activate_registration(request)
        reference = FaceTemplate.objects.get(source=FaceTemplate.SOURCE_SHADOW_ENROLMENT)
        self.assertEqual(reference.registration, request)


class ShadowLoggingAndCutoverTests(ShadowTestBase):
    @override_settings(**SHADOW_ON)
    def test_the_new_models_distance_is_logged_but_does_not_decide(self):
        self._reference()
        self.assertEqual(self._punch_with_shadow(0.30, unit_at(1.5)).status_code, 200)   # new model: far; old: fine
        attempt = FaceVerificationAttempt.objects.get()
        self.assertAlmostEqual(attempt.shadow_distance, 1.5, places=4)
        self.assertEqual(attempt.shadow_model_version, V2)

    @override_settings(**PRIMARY_ON)
    def test_after_cutover_the_new_model_decides_for_an_enrolled_employee(self):
        self._reference()
        self.assertEqual(self._punch_with_shadow(0.80, unit_at(0.20)).status_code, 200)   # old says no, new says yes
        self.assertEqual(
            self._punch_with_shadow(0.30, unit_at(1.20), punch_type='OUT').status_code, 403,  # old says yes, new says no
        )

    @override_settings(**PRIMARY_ON)
    def test_the_new_models_reject_band_is_a_hard_reject(self):
        self._reference()
        resp = self._punch_with_shadow(0.30, unit_at(0.57))
        self.assertEqual(resp.status_code, 403)
        self.assertTrue(resp.data['data']['blocked'])
        self.assertFalse(AttendancePunch.objects.exists())

    @override_settings(**PRIMARY_ON)
    def test_without_a_new_descriptor_or_a_reference_the_old_model_still_decides(self):
        self.assertEqual(self._punch_with_shadow(0.30, unit_at(1.5)).status_code, 200)   # no reference yet
        self._reference()
        self.assertEqual(self._punch_with_shadow(0.30, None, punch_type='OUT').status_code, 200)  # e.g. an older client

    @override_settings(**SHADOW_ON, FACE_SHADOW_PRIMARY=True, FACE_SHADOW_MATCH_MAX_DISTANCE=0.0)
    def test_primary_without_a_calibrated_threshold_never_decides(self):
        self._reference()
        self.assertEqual(self._punch_with_shadow(0.30, unit_at(1.5)).status_code, 200)


@override_settings(**SHADOW_ON, FACE_SHADOW_AGREE_DISTANCE=1.05)
class BothModelsMustAgreeTests(ShadowTestBase):
    def _reason(self) -> str:
        return FaceVerificationAttempt.objects.order_by('-created_at').first().rejection_reason

    def test_someone_else_the_old_model_accepts_is_refused_with_the_mismatch_message(self):
        self._reference()
        resp = self._punch_with_shadow(0.484, unit_at(1.30))
        self.assertEqual(resp.status_code, 403)
        self.assertIn("couldn't match your face to your registered Face ID", str(resp.data))
        self.assertEqual(self._reason(), FaceVerificationAttempt.REJECTION_SECOND_MODEL)
        self.assertFalse(AttendancePunch.objects.exists())

    def test_the_employee_is_accepted_when_both_agree(self):
        self._reference()
        self.assertEqual(self._punch_with_shadow(0.223, unit_at(0.60)).status_code, 200)

    def test_the_limit_itself(self):
        self._reference()
        self.assertEqual(self._punch_with_shadow(0.30, unit_at(1.049)).status_code, 200)
        self.assertEqual(self._punch_with_shadow(0.30, unit_at(1.051), punch_type='OUT').status_code, 403)

    def test_leaving_the_second_result_out_is_refused_once_enrolled(self):
        self._reference()
        self.assertEqual(self._punch_with_shadow(0.30, None).status_code, 403)
        self.assertEqual(self._reason(), FaceVerificationAttempt.REJECTION_SECOND_MODEL_MISSING)
        self.assertEqual(self._punch_with_shadow(0.30, BASE, version='other').status_code, 403)
        self.assertFalse(AttendancePunch.objects.exists())

    def test_it_never_accepts_what_the_old_model_refuses(self):
        self._reference()
        self.assertEqual(self._punch_with_shadow(0.80, BASE).status_code, 403)
        self.assertEqual(self._punch_with_shadow(0.57, BASE).status_code, 403)

    def test_an_employee_without_a_reference_can_still_punch(self):
        self.assertEqual(self._punch_with_shadow(0.30, None).status_code, 200)

    def test_a_refused_face_is_never_learned_from(self):
        self._reference()
        self._punch_with_shadow(0.30, unit_at(1.30))
        self.assertFalse(FaceShadowSample.objects.exists())

    @override_settings(FACE_SHADOW_ALLOW_MISSING=True)
    def test_transition_mode_lets_an_old_app_punch_without_the_second_result(self):
        self._reference()
        self.assertEqual(self._punch_with_shadow(0.30, None).status_code, 200)

    @override_settings(FACE_SHADOW_ALLOW_MISSING=True)
    def test_transition_mode_still_refuses_a_second_result_that_disagrees(self):
        self._reference()
        self.assertEqual(self._punch_with_shadow(0.30, unit_at(1.30)).status_code, 403)
        self.assertEqual(self._reason(), FaceVerificationAttempt.REJECTION_SECOND_MODEL)

    @override_settings(FACE_SHADOW_ALLOW_MISSING=True)
    def test_transition_mode_still_refuses_a_second_result_that_cannot_be_compared(self):
        self._reference()
        self.assertEqual(self._punch_with_shadow(0.30, [1.0] + [0.0] * 63).status_code, 403)

    @override_settings(FACE_SHADOW_ALLOW_MISSING=True)
    def test_transition_mode_keeps_the_old_models_own_limits(self):
        self._reference()
        self.assertEqual(self._punch_with_shadow(0.57, None).status_code, 403)
        self.assertEqual(self._punch_with_shadow(0.80, None).status_code, 403)


class ShadowCommandTests(ShadowTestBase):
    def _run(self, name, *args):
        out = StringIO()
        call_command(name, *args, stdout=out)
        return out.getvalue()

    def test_commands_explain_when_no_model_is_configured(self):
        self.assertIn('No new model configured', self._run('face_shadow_calibration'))
        self.assertIn('No new model configured', self._run('face_shadow_status'))

    @override_settings(**SHADOW_ON)
    def test_calibration_refuses_to_suggest_without_enough_data(self):
        self._reference()
        self.assertIn('NOT ENOUGH DATA', self._run('face_shadow_calibration'))

    @override_settings(**SHADOW_ON)
    def test_calibration_suggests_a_threshold_from_genuine_and_impostor_data(self):
        reference = self._reference()
        for n in range(30):
            FaceVerificationAttempt.objects.create(
                employee=self.employee, source='web', embedding_fingerprint=f'{n:064d}', is_match=True, distance=0.3,
                shadow_distance=0.2 + n * 0.005, shadow_model_version=V2,
            )
        for n in range(60):
            other = make_user(f'cal-{n}@test.com', role=make_role(f'cal_{n}'), branch='Face Test Office')
            registration = FaceRegistrationRequest.objects.create(
                employee=other, face_embedding=REGISTERED, liveness_passed=True, status=FaceRegistrationRequest.STATUS_APPROVED,
            )
            FaceTemplate.objects.create(
                employee=other, registration=registration, model_version=V2, source=FaceTemplate.SOURCE_SHADOW_ENROLMENT,
                embedding=unit_at(1.0 + (n % 20) * 0.02, axis=2 + n), anchor_distance=0.3,
            )
        self.assertIsNotNone(reference)
        out = self._run('face_shadow_calibration', '--target-fmr', '0.01')
        self.assertIn('Suggested FACE_SHADOW_MATCH_MAX_DISTANCE=', out)
        self.assertNotIn('@test.com', out)

    @override_settings(**SHADOW_ON)
    def test_status_shows_punches_without_a_second_result_per_source(self):
        for n, (source, version, matched) in enumerate([
            ('web', V2, True), ('mobile', '', True), ('mobile', V2, True), ('mobile', '', False),
        ]):
            FaceVerificationAttempt.objects.create(
                employee=self.employee, source=source, embedding_fingerprint=f'{n:064d}', is_match=matched, distance=0.3,
                shadow_model_version=version,
            )
        out = self._run('face_shadow_status')
        self.assertIn('mobile: 1 of 2 (50.0%)', out)
        self.assertIn('web: 0 of 1 (0.0%)', out)

    @override_settings(**SHADOW_ON)
    def test_status_counts_and_lists_stragglers_by_employee_id_only(self):
        FaceRegistrationRequest.objects.filter(pk=self.registration.pk).update(
            created_at=timezone.now() - timedelta(days=60),
        )
        out = self._run('face_shadow_status', '--stragglers')
        self.assertIn('Employees with an approved Face ID: 1', out)
        self.assertIn('Still without a new-model reference after 42 days: 1', out)
        self._reference()
        self.assertIn('With a new-model reference:         1 (100.0%)', self._run('face_shadow_status'))
