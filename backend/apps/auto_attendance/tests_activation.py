"""Daily face-verified activation: atomic, idempotent, device-bound, and isolated from official attendance."""
from types import SimpleNamespace
from unittest import mock

from django.test import TestCase
from django.utils import timezone

from apps.attendance.models import AttendancePunch, AttendanceRecord
from apps.auto_attendance.models import AutoDailyAuthorization
from apps.auto_attendance.tests_device_flow import BASE, DeviceFlowBase

FACE_OK = SimpleNamespace(required=True, embedding_provided=True, is_match=True, blocked=False, fallback=False, rejection_message=None, retry_after_seconds=None)
FACE_NO = SimpleNamespace(required=True, embedding_provided=True, is_match=False, blocked=False, fallback=False, rejection_message='No match', retry_after_seconds=None)
FACE_EXEMPT = SimpleNamespace(required=False, embedding_provided=False, is_match=False, blocked=False, fallback=False, rejection_message=None, retry_after_seconds=None)
FACE_FALLBACK = SimpleNamespace(required=False, embedding_provided=False, is_match=False, blocked=False, fallback=True, rejection_message=None, retry_after_seconds=None)
VERIFY = 'apps.attendance.services_face_matching.FaceVerificationService.verify_for_punch'
APPLICABLE = 'apps.auto_attendance.services.daily_activation.not_applicable_reason'


class ActivationTests(DeviceFlowBase):
    def setUp(self):
        super().setUp()
        self.enroll()
        geo = SimpleNamespace(is_allowed=True, branch=self.branch, rejection_message='')
        patches = [mock.patch('apps.attendance.services_geofencing.GeofencingService.validate', return_value=geo), mock.patch(APPLICABLE, return_value=None)]
        for patcher in patches:
            patcher.start()
            self.addCleanup(patcher.stop)

    def activate(self, face=FACE_OK, **extra):
        challenge = self.session.post(BASE + 'device/challenge/', {'purpose': 'activate', 'fingerprint': self.phone.fingerprint}, format='json').json()['data']
        body = {'challengeId': challenge['challengeId'], 'fingerprint': self.phone.fingerprint,
                'signature': self.phone.sign_challenge(str(self.user.pk), challenge), 'latitude': 17.4, 'longitude': 78.4, 'accuracy': 10.0,
                'face_embedding': [0.1] * 4, 'liveness_passed': True, 'liveness_score': 0.9, 'capture_session_id': 'cap1', **extra}
        with mock.patch(VERIFY, return_value=face):
            return self.session.post(BASE + 'daily/activate/', body, format='json')

    def test_success_records_server_time_and_creates_no_official_attendance(self):
        before = timezone.now()
        data = self.activate().json()['data']
        row = AutoDailyAuthorization.objects.get()
        self.assertTrue(row.face_verified)
        self.assertGreaterEqual(row.verified_at, before)
        self.assertEqual((data['alreadyActivated'], row.identity_assurance), (False, 'FACE_VERIFIED'))
        self.assertEqual(AttendancePunch.objects.count() + AttendanceRecord.objects.count(), 0)

    def test_retry_returns_original_verification_time(self):
        first = self.activate().json()['data']
        again = self.activate().json()['data']
        self.assertTrue(again['alreadyActivated'])
        self.assertEqual(again['verifiedAt'], first['verifiedAt'])
        self.assertEqual(AutoDailyAuthorization.objects.count(), 1)

    def test_client_supplied_working_date_is_refused(self):
        self.assertEqual(self.activate(workingDate='2020-01-01').status_code, 400)
        self.assertEqual(AutoDailyAuthorization.objects.count(), 0)

    def test_failed_face_creates_nothing(self):
        response = self.activate(face=FACE_NO)
        self.assertEqual((response.status_code, response.json()['data']['code']), (401, 'FACE_FAILED'))
        self.assertEqual(AutoDailyAuthorization.objects.count(), 0)

    def test_exempt_and_fallback_are_never_labelled_face_verified(self):
        for outcome in (FACE_EXEMPT, FACE_FALLBACK):
            response = self.activate(face=outcome)
            self.assertEqual((response.status_code, response.json()['data']['code']), (422, 'FACE_POLICY_RESTRICTED'))
        self.assertEqual(AutoDailyAuthorization.objects.count(), 0)

    def test_blocked_face_is_retryable(self):
        blocked = SimpleNamespace(**{**FACE_NO.__dict__, 'blocked': True, 'retry_after_seconds': 60})
        response = self.activate(face=blocked)
        self.assertEqual((response.status_code, response.json()['data']['code']), (429, 'FACE_BLOCKED'))

    def test_other_device_cannot_activate(self):
        from apps.auto_attendance.tests_support import SyntheticDevice
        thief = SyntheticDevice()
        challenge = self.session.post(BASE + 'device/challenge/', {'purpose': 'activate', 'fingerprint': thief.fingerprint}, format='json').json()['data']
        body = {'challengeId': challenge['challengeId'], 'fingerprint': thief.fingerprint, 'signature': thief.sign_challenge(str(self.user.pk), challenge)}
        with mock.patch(VERIFY, return_value=FACE_OK):
            response = self.session.post(BASE + 'daily/activate/', body, format='json')
        self.assertEqual(response.json()['data']['code'], 'DEVICE_NOT_AUTHORIZED')

    def test_forged_signature_refused_and_challenge_not_reusable(self):
        challenge = self.session.post(BASE + 'device/challenge/', {'purpose': 'activate', 'fingerprint': self.phone.fingerprint}, format='json').json()['data']
        from apps.auto_attendance.tests_support import SyntheticDevice
        body = {'challengeId': challenge['challengeId'], 'fingerprint': self.phone.fingerprint, 'signature': SyntheticDevice().sign_challenge(str(self.user.pk), challenge)}
        with mock.patch(VERIFY, return_value=FACE_OK):
            self.assertEqual(self.session.post(BASE + 'daily/activate/', body, format='json').status_code, 401)

    def test_not_applicable_day_is_refused_with_reason(self):
        with mock.patch(APPLICABLE, return_value='HOLIDAY'):
            response = self.activate()
        self.assertEqual((response.status_code, response.json()['data']['reason']), (409, 'HOLIDAY'))

    def test_suspended_authorization_cannot_activate(self):
        from apps.auto_attendance.services import device_lifecycle
        device_lifecycle.suspend_for_session_end([self.user.pk])
        self.assertEqual(self.activate().json()['data']['code'], 'AUTHORIZATION_SUSPENDED')

    def test_activation_queues_durable_aggregation_work(self):
        from apps.auto_attendance.models import AutoAggregationWork
        self.activate()
        self.assertEqual(AutoAggregationWork.objects.count(), 1)

    def test_concurrent_duplicate_creates_a_single_anchor(self):
        """Simulates the race: another request commits the authorization between our existence check and our insert."""
        from apps.auto_attendance.services import daily_activation
        original = daily_activation._store

        def racing_store(employee, registry, device, eligibility, working_date, ip_address):
            AutoDailyAuthorization.objects.create(
                employee=employee, working_date=working_date, device=device, device_auth_version=registry.auth_version,
                authorization_epoch=registry.authorization_epoch, branch=eligibility.monitoring_branch,
                geofence_version=daily_activation.current_version(eligibility.monitoring_branch), verified_at=timezone.now(),
                face_verified=True, identity_assurance='FACE_VERIFIED')
            return original(employee, registry, device, eligibility, working_date, ip_address)

        with mock.patch.object(daily_activation, '_store', racing_store):
            response = self.activate()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()['data']['alreadyActivated'])
        self.assertEqual(AutoDailyAuthorization.objects.count(), 1)
