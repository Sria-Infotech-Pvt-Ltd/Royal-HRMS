"""Phase 4 of the Dec 2026 Face ID plan: registration quality, the HR anomaly list, exit clean-up, report sections."""
from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
from io import StringIO

from django.core.management import call_command
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.attendance.models import (
    AttendancePunch, FaceRegistrationRequest, FaceShadowSample, FaceTemplate, FaceVerificationAttempt,
)
from apps.attendance.serializers_face_registration import (
    FaceRegistrationReadSerializer, FaceRegistrationSubmitSerializer, registration_extras,
)
from apps.attendance.services_face_lifecycle import purge_face_data_for_employee
from apps.attendance.tests_face_id_policy import _login
from apps.attendance.tests_face_templates import REGISTERED, FaceUpgradeTestBase


def _submit_payload(**extra) -> dict:
    payload = {'face_embedding': REGISTERED, 'liveness_passed': True, 'consent_acknowledged': True, 'consent_text_version': 'v2'}
    payload.update(extra)
    return payload


class RegistrationQualityTests(FaceUpgradeTestBase):
    def test_the_score_is_recorded_and_shown_to_the_approver(self):
        serializer = FaceRegistrationSubmitSerializer(data=_submit_payload(capture_quality_score=0.42))
        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertEqual(registration_extras(serializer.validated_data)['capture_quality_score'], 0.42)
        self.registration.capture_quality_score = 0.42
        self.registration.save()
        self.assertEqual(FaceRegistrationReadSerializer(self.registration).data['capture_quality_score'], 0.42)

    def test_older_clients_without_a_score_still_register_while_no_minimum_is_set(self):
        self.assertTrue(FaceRegistrationSubmitSerializer(data=_submit_payload()).is_valid())

    @override_settings(FACE_REGISTRATION_MIN_QUALITY=0.6)
    def test_with_a_minimum_a_poor_or_missing_score_is_refused(self):
        for payload in (_submit_payload(capture_quality_score=0.5), _submit_payload()):
            serializer = FaceRegistrationSubmitSerializer(data=payload)
            self.assertFalse(serializer.is_valid())
            self.assertIn('capture_quality_score', serializer.errors)
        self.assertTrue(FaceRegistrationSubmitSerializer(data=_submit_payload(capture_quality_score=0.8)).is_valid())

    def test_out_of_range_scores_are_refused(self):
        for value in (-0.1, 1.5):
            self.assertFalse(FaceRegistrationSubmitSerializer(data=_submit_payload(capture_quality_score=value)).is_valid())


class AnomalyListTests(FaceUpgradeTestBase):
    def setUp(self):
        super().setUp()
        self.hr = make_user(
            'anomaly-hr@test.com', role=make_role('anom_hr', permission_codenames=['facial_recognition.approve']),
            branch='Face Test Office', full_name='Anomaly HR', employee_id='HR7',
        )
        self.hr_client = APIClient()
        _login(self.hr_client, 'anomaly-hr@test.com')

    def _refusals(self, count, reason='mismatch'):
        for n in range(count):
            FaceVerificationAttempt.objects.create(
                employee=self.employee, source='web', embedding_fingerprint=f'{reason[:6]}{n:058d}', is_match=False,
                distance=0.7, rejection_reason=reason,
            )

    def _punch_at(self, minutes_ago, lat, lon, browser='Chrome', os_name='Windows 11/10'):
        return AttendancePunch.objects.create(
            employee=self.employee, punch_type='IN', punched_at=timezone.now() - timedelta(minutes=minutes_ago),
            latitude=Decimal(str(lat)), longitude=Decimal(str(lon)), browser=browser, operating_system=os_name,
        )

    def _flags(self, client=None):
        resp = (client or self.hr_client).get(reverse('face-anomalies'), {'days': 7})
        self.assertEqual(resp.status_code, 200, resp.data)
        rows = resp.data['data']['results']
        return rows[0]['flags'] if rows else {}

    def test_repeated_refusals_lockouts_and_borderline_results_are_flagged(self):
        self._refusals(5)
        self._refusals(1, reason='attempt_cap_exceeded')
        self._refusals(2, reason='low_confidence_pending')
        self.assertEqual(self._flags(), {'repeated_refusals': 8, 'lockouts': 1, 'borderline': 2})

    def test_a_few_ordinary_refusals_are_not_flagged(self):
        self._refusals(2)
        self.assertEqual(self._flags(), {})

    def test_an_impossible_location_jump_is_flagged_but_gps_noise_is_not(self):
        self._punch_at(60, 17.4600, 78.3600)
        self._punch_at(50, 17.4601, 78.3601)               # metres apart: noise
        self._punch_at(30, 12.9716, 77.5946)               # Bengaluru 20 minutes later: impossible
        self.assertEqual(self._flags(), {'location_jump': 1})

    def test_a_new_device_is_flagged_only_against_a_known_history(self):
        self._punch_at(60, 17.46, 78.36, browser='Chrome', os_name='Android')
        self.assertEqual(self._flags(), {})                # no earlier history: nothing to compare with
        AttendancePunch.objects.create(
            employee=self.employee, punch_type='IN', punched_at=timezone.now() - timedelta(days=20),
            browser='Edge', operating_system='Windows 11/10',
        )
        self.assertEqual(self._flags(), {'new_device': 1})

    def test_needs_the_permission_and_respects_the_review_scope(self):
        self._refusals(6)
        self.assertEqual(self.client.get(reverse('face-anomalies')).status_code, 403)
        make_user(
            'anomaly-other@test.com', role=make_role('anom_hr2', permission_codenames=['facial_recognition.approve']),
            branch='Another Branch', full_name='Other HR', employee_id='HR8',
        )
        other = APIClient()
        _login(other, 'anomaly-other@test.com')
        self.assertEqual(self._flags(other), {})

    def test_the_command_lists_employee_ids_only(self):
        make_user('anomaly-root@test.com', is_superuser=True, full_name='Root')
        self._refusals(6)
        out = StringIO()
        call_command('face_anomaly_report', stdout=out)
        self.assertIn('repeated_refusals=6', out.getvalue())
        self.assertNotIn('New Hire', out.getvalue())


class ExitCleanupAndReportTests(FaceUpgradeTestBase):
    def test_separation_removes_extra_references_and_new_model_samples(self):
        FaceTemplate.objects.create(
            employee=self.employee, registration=self.registration, model_version='m', source=FaceTemplate.SOURCE_AUTO_PUNCH,
            embedding=REGISTERED, anchor_distance=0.3,
        )
        FaceShadowSample.objects.create(
            employee=self.employee, registration=self.registration, model_version='v2', embedding=[1.0], legacy_distance=0.3,
        )
        result = purge_face_data_for_employee(self.employee)
        self.assertEqual((result['templates_deleted'], result['shadow_samples_deleted']), (1, 1))
        self.assertFalse(FaceRegistrationRequest.objects.filter(employee=self.employee).exists())

    def test_the_clockin_report_has_the_upgrade_section(self):
        FaceTemplate.objects.create(
            employee=self.employee, registration=self.registration, model_version='m', source=FaceTemplate.SOURCE_AUTO_PUNCH,
            embedding=REGISTERED, anchor_distance=0.3,
        )
        FaceVerificationAttempt.objects.create(
            employee=self.employee, source='web', embedding_fingerprint='x' * 64, is_match=True, distance=0.3,
            passive_liveness_score=0.93,
        )
        out = StringIO()
        call_command('face_clockin_report', stdout=out)
        text = out.getvalue()
        self.assertIn('[Face ID upgrade]', text)
        self.assertIn('Extra references: 1 active for 1 employee(s)', text)
        self.assertIn('Passive liveness: 1 scored captures, median 0.93', text)
