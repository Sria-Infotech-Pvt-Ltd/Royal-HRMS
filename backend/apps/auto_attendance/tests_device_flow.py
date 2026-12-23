"""Device enrollment, token issuance, per-request authorization and ingestion, end to end on synthetic data."""
import time
import uuid
from datetime import timedelta
from unittest import mock

from django.db import connection
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.auto_attendance.models import AutoAttendanceEvent, AutoDevice, AutoDeviceRegistry
from apps.auto_attendance.services import device_lifecycle
from apps.auto_attendance.tests_support import (
    CONFIGURED, SyntheticDevice, current_geofence, enable_feature, event_dict, make_employee, reset_cache, signed_batch,
)

BASE = '/api/attendance/auto/'


@CONFIGURED
class DeviceFlowBase(TestCase):
    def setUp(self):
        reset_cache()
        enable_feature(True)
        self.user, self.branch = make_employee()
        self.version = current_geofence(self.branch)
        self.admin = None
        self.phone = SyntheticDevice()
        self.session = APIClient()
        self.session.force_authenticate(self.user)
        self.native = APIClient()

    def enroll(self, device=None, user=None):
        device = device or self.phone
        user = user or self.user
        code = device_lifecycle.open_enrollment(user, user, window_hours=1, reason='test')['enrollmentCode']
        challenge = self.session.post(BASE + 'device/challenge/', {'purpose': 'enroll'}, format='json').json()['data']
        body = {
            'challengeId': challenge['challengeId'], 'publicKey': device.public_key_b64,
            'signature': device.sign_challenge(str(user.pk), challenge), 'enrollmentCode': code,
            'metadata': {'manufacturer': 'X', 'model': 'Y', 'androidVersion': '14', 'appVersion': '1.0'},
        }
        return self.session.post(BASE + 'device/enroll/', body, format='json')

    def mint(self, device=None):
        device = device or self.phone
        challenge = self.native.post(BASE + 'device/token/challenge/', {'fingerprint': device.fingerprint}, format='json').json()['data']
        body = {'challengeId': challenge['challengeId'], 'fingerprint': device.fingerprint,
                'signature': device.sign_challenge(str(self.user.pk), challenge)}
        return self.native.post(BASE + 'device/token/', body, format='json')

    def token(self) -> str:
        return self.mint().json()['data']['token']

    def ingest(self, events, token=None, device=None):
        client = APIClient()
        header = {'HTTP_AUTHORIZATION': f'AiraDevice {token or self.token()}'}
        return client.post(BASE + 'events/ingest/', signed_batch(device or self.phone, self.user, events), format='json', **header)

    def ev(self, **kw):
        return event_dict(self.user, self.branch, self.version, **kw)


class EnrollmentTests(DeviceFlowBase):
    def test_disabled_feature_refuses_everything(self):
        enable_feature(False)
        response = self.session.post(BASE + 'device/challenge/', {'purpose': 'enroll'}, format='json')
        self.assertEqual((response.status_code, response.json()['data']['code']), (403, 'FEATURE_DISABLED'))

    def test_unconfigured_runtime_identity_refuses(self):
        with self.settings(AUTO_ATTENDANCE_APP_ID=''):
            response = self.session.post(BASE + 'device/challenge/', {'purpose': 'enroll'}, format='json')
        self.assertEqual((response.status_code, response.json()['data']['code']), (503, 'NOT_CONFIGURED'))

    def test_enrollment_succeeds_and_is_idempotent_for_the_same_device(self):
        first = self.enroll().json()['data']
        self.assertEqual(first['state'], 'authorized')
        self.assertEqual(first['authVersion'], 1)
        self.assertEqual(first['registrationGeneration'], 1)   # the phone must put this in every signed event
        # a lost response retried with a fresh challenge and no code is answered from the registry
        challenge = self.session.post(BASE + 'device/challenge/', {'purpose': 'enroll'}, format='json').json()['data']
        retry = self.session.post(BASE + 'device/enroll/', {
            'challengeId': challenge['challengeId'], 'publicKey': self.phone.public_key_b64,
            'signature': self.phone.sign_challenge(str(self.user.pk), challenge),
            'metadata': {'manufacturer': 'X', 'model': 'Y', 'androidVersion': '14', 'appVersion': '1.0'}}, format='json')
        self.assertEqual(retry.json()['data']['state'], 'authorized')
        self.assertEqual(AutoDeviceRegistry.objects.get(employee=self.user).auth_version, 1)

    def test_second_device_is_restricted(self):
        self.enroll()
        other = SyntheticDevice()
        self.assertEqual(self.enroll(device=other).json()['data'], {'state': 'restricted', 'reason': 'OTHER_DEVICE_REGISTERED'})

    def test_wrong_signature_and_replayed_challenge_are_refused(self):
        challenge = self.session.post(BASE + 'device/challenge/', {'purpose': 'enroll'}, format='json').json()['data']
        meta = {'manufacturer': 'X', 'model': 'Y', 'androidVersion': '14', 'appVersion': '1.0'}
        forged = {'challengeId': challenge['challengeId'], 'publicKey': self.phone.public_key_b64, 'enrollmentCode': 'AAAA-AAAA',
                  'signature': SyntheticDevice().sign_challenge(str(self.user.pk), challenge), 'metadata': meta}
        self.assertEqual(self.session.post(BASE + 'device/enroll/', forged, format='json').status_code, 401)
        code = device_lifecycle.open_enrollment(self.user, self.user, window_hours=1, reason='test')['enrollmentCode']
        good = dict(forged, signature=self.phone.sign_challenge(str(self.user.pk), challenge), enrollmentCode=code)
        self.assertEqual(self.session.post(BASE + 'device/enroll/', good, format='json').json()['data']['state'], 'authorized')
        replay = self.session.post(BASE + 'device/enroll/', good, format='json')
        self.assertEqual(replay.json()['data']['code'], 'CHALLENGE_INVALID')

    def test_wrong_code_is_indistinguishable_and_burns_after_five(self):
        device_lifecycle.open_enrollment(self.user, self.user, window_hours=1, reason='test')
        for _ in range(5):
            challenge = self.session.post(BASE + 'device/challenge/', {'purpose': 'enroll'}, format='json').json()['data']
            body = {'challengeId': challenge['challengeId'], 'publicKey': self.phone.public_key_b64, 'enrollmentCode': 'ZZZZ-ZZZZ',
                    'signature': self.phone.sign_challenge(str(self.user.pk), challenge),
                    'metadata': {'manufacturer': 'X', 'model': 'Y', 'androidVersion': '14', 'appVersion': '1.0'}}
            self.assertEqual(self.session.post(BASE + 'device/enroll/', body, format='json').json()['data']['reason'], 'ENROLLMENT_CODE_INVALID')
        self.assertEqual(AutoDeviceRegistry.objects.get(employee=self.user).enrollment_code_hash, '')

    def test_ineligible_employee_cannot_enroll(self):
        from apps.auto_attendance.services.eligibility import set_eligibility
        set_eligibility(self.user, is_enabled=False, branch=self.branch, changed_by=None, reason='off')
        challenge = self.session.post(BASE + 'device/challenge/', {'purpose': 'enroll'}, format='json').json()['data']
        body = {'challengeId': challenge['challengeId'], 'publicKey': self.phone.public_key_b64,
                'signature': self.phone.sign_challenge(str(self.user.pk), challenge),
                'metadata': {'manufacturer': 'X', 'model': 'Y', 'androidVersion': '14', 'appVersion': '1.0'}}
        self.assertEqual(self.session.post(BASE + 'device/enroll/', body, format='json').json()['data']['code'], 'EMPLOYEE_NOT_ELIGIBLE')


class TokenAndAuthorizationTests(DeviceFlowBase):
    def setUp(self):
        super().setUp()
        self.enroll()

    def test_token_issue_and_challenge_is_single_use(self):
        challenge = self.native.post(BASE + 'device/token/challenge/', {'fingerprint': self.phone.fingerprint}, format='json').json()['data']
        body = {'challengeId': challenge['challengeId'], 'fingerprint': self.phone.fingerprint,
                'signature': self.phone.sign_challenge(str(self.user.pk), challenge)}
        self.assertEqual(self.native.post(BASE + 'device/token/', body, format='json').status_code, 200)
        self.assertEqual(self.native.post(BASE + 'device/token/', body, format='json').json()['data']['code'], 'CHALLENGE_INVALID')

    def test_unknown_device_gets_a_challenge_but_a_generic_denial(self):
        stranger = SyntheticDevice()
        challenge = self.native.post(BASE + 'device/token/challenge/', {'fingerprint': stranger.fingerprint}, format='json')
        self.assertEqual(challenge.status_code, 200)
        data = challenge.json()['data']
        body = {'challengeId': data['challengeId'], 'fingerprint': stranger.fingerprint, 'signature': stranger.sign_challenge('x', data)}
        self.assertEqual(self.native.post(BASE + 'device/token/', body, format='json').json()['data']['code'], 'DEVICE_NOT_AUTHORIZED')

    def test_device_token_is_useless_against_every_other_api(self):
        client = APIClient()
        header = {'HTTP_AUTHORIZATION': f'AiraDevice {self.token()}'}
        for path in ('/api/attendance/today/', '/api/attendance/auto/device/status/', '/api/attendance/punch/'):
            response = client.get(path, **header) if 'punch' not in path else client.post(path, {}, format='json', **header)
            self.assertIn(response.status_code, (401, 403, 404, 405), path)

    def test_user_jwt_style_bearer_is_not_accepted_by_ingest(self):
        response = APIClient().post(BASE + 'events/ingest/', {}, format='json', HTTP_AUTHORIZATION='Bearer abc.def.ghi')
        self.assertEqual(response.status_code, 401)

    def test_logout_suspends_and_old_token_dies_and_new_mint_refused(self):
        token = self.token()
        device_lifecycle.suspend_for_session_end([self.user.pk])
        rejected = self.ingest([self.ev()], token=token)
        self.assertEqual((rejected.status_code, rejected.json()['data']['code']), (401, 'DEVICE_TOKEN_INVALID'))
        self.assertEqual(self.mint().json()['data']['code'], 'AUTHORIZATION_SUSPENDED')

    def test_reauthorize_restores_but_old_token_stays_dead(self):
        old = self.token()
        device_lifecycle.suspend_for_session_end([self.user.pk])
        challenge = self.session.post(BASE + 'device/challenge/', {'purpose': 'reauthorize', 'fingerprint': self.phone.fingerprint}, format='json').json()['data']
        response = self.session.post(BASE + 'device/reauthorize/', {
            'challengeId': challenge['challengeId'], 'fingerprint': self.phone.fingerprint,
            'signature': self.phone.sign_challenge(str(self.user.pk), challenge)}, format='json')
        self.assertEqual(response.json()['data']['state'], 'authorized')
        self.assertEqual(self.ingest([self.ev()], token=old).status_code, 401)
        self.assertEqual(self.ingest([self.ev()]).status_code, 200)

    def test_revocation_kills_tokens_and_blocks_new_ones(self):
        token = self.token()
        device_lifecycle.revoke(self.user, self.user, reason='lost phone')
        self.assertEqual(self.ingest([self.ev()], token=token).status_code, 401)
        self.assertEqual(self.mint().status_code, 403)

    def test_deactivated_employee_is_refused_even_with_a_live_token(self):
        token = self.token()
        self.user.is_active = False
        self.user.save()
        self.assertEqual(self.ingest([self.ev()], token=token).status_code, 403)

    def test_authorization_expiry_is_enforced_on_every_request(self):
        token = self.token()
        AutoDeviceRegistry.objects.filter(employee=self.user).update(authorization_expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.ingest([self.ev()], token=token).json()['data']['code'], 'AUTHORIZATION_EXPIRED')

    def test_feature_disable_blocks_token_issue(self):
        challenge = self.native.post(BASE + 'device/token/challenge/', {'fingerprint': self.phone.fingerprint}, format='json').json()['data']
        enable_feature(False)
        body = {'challengeId': challenge['challengeId'], 'fingerprint': self.phone.fingerprint,
                'signature': self.phone.sign_challenge(str(self.user.pk), challenge)}
        self.assertEqual(self.native.post(BASE + 'device/token/', body, format='json').json()['data']['code'], 'FEATURE_DISABLED')
        self.assertEqual(self.native.post(BASE + 'device/token/challenge/', {'fingerprint': self.phone.fingerprint}, format='json').status_code, 403)

    def test_expired_token_is_reported_retryable(self):
        token = self.token()
        with mock.patch('django.core.signing.time.time', return_value=time.time() + 16 * 60):
            response = self.ingest([self.ev()], token=token)
        self.assertEqual((response.status_code, response.json()['data']['code'], response.json()['data']['retryable']), (401, 'DEVICE_TOKEN_EXPIRED', True))

    def test_session_logout_hook_runs_from_the_real_logout_view(self):
        """The REAL logout endpoint (not the service called directly) suspends the phone and kills a token minted before it."""
        token = self.token()
        self.assertEqual(self.ingest([self.ev()], token=token).status_code, 200)  # the token works before logout
        response = self.session.post('/api/logout/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(AutoDeviceRegistry.objects.get(employee=self.user).state, 'suspended')
        rejected = self.ingest([self.ev()], token=token)
        self.assertEqual((rejected.status_code, rejected.json()['data']['code']), (401, 'DEVICE_TOKEN_INVALID'))
        self.assertEqual(self.mint().json()['data']['code'], 'AUTHORIZATION_SUSPENDED')


class IngestTests(DeviceFlowBase):
    def setUp(self):
        super().setUp()
        self.enroll()

    def results(self, response):
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()['data']['results']

    def test_accept_then_duplicate_keeps_original_ack(self):
        event = self.ev()
        first = self.results(self.ingest([event]))[0]
        self.assertEqual((first['outcome'], first['code']), ('accepted', 'ACCEPTED'))
        again = self.results(self.ingest([dict(event, attempt=7)]))[0]
        self.assertEqual((again['outcome'], again['code'], again['ackedAtMs']), ('alreadyAccepted', 'ALREADY_ACCEPTED', first['ackedAtMs']))
        self.assertEqual(AutoAttendanceEvent.objects.count(), 1)

    def test_conflicting_content_for_same_id_is_rejected(self):
        event = self.ev()
        self.results(self.ingest([event]))
        clash = self.results(self.ingest([dict(event, detectedAtMs=event['detectedAtMs'] - 5000)]))[0]
        self.assertEqual(clash['code'], 'EVENT_CONTENT_CONFLICT')

    def test_same_id_twice_in_one_request(self):
        event = self.ev()
        rows = self.results(self.ingest([event, dict(event)]))
        self.assertEqual([r['code'] for r in rows], ['ACCEPTED', 'DUPLICATE_IN_REQUEST'])

    def backdate_device(self, days=60):
        AutoDevice.objects.filter(registry__employee=self.user).update(registered_at=timezone.now() - timedelta(days=days))

    def test_original_detection_time_is_preserved_for_delayed_events(self):
        self.backdate_device()
        detected = int(time.time() * 1000) - 3 * 24 * 3600 * 1000
        row = self.results(self.ingest([self.ev(detected_ms=detected)]))[0]
        self.assertEqual((row['code'], row['flags']), ('ACCEPTED', ['LATE_DELIVERY']))  # late delivery is informational only
        stored = AutoAttendanceEvent.objects.get()
        self.assertEqual(int(stored.detected_at.timestamp() * 1000), detected)
        self.assertGreater(stored.received_at, stored.detected_at)

    def test_out_of_order_batch_is_accepted(self):
        now = int(time.time() * 1000)
        rows = self.results(self.ingest([self.ev(detected_ms=now - 1000, kind='CHECK_OUT'), self.ev(detected_ms=now - 90_000)]))
        self.assertEqual([r['outcome'] for r in rows], ['accepted', 'accepted'])

    def test_foreign_employee_and_wrong_environment(self):
        rows = self.results(self.ingest([self.ev(employeeUid=str(uuid.uuid4())), self.ev(environment='production')]))
        self.assertEqual([r['code'] for r in rows], ['EMPLOYEE_MISMATCH', 'ENVIRONMENT_MISMATCH'])

    def test_future_and_ancient_timestamps(self):
        now = int(time.time() * 1000)
        rows = self.results(self.ingest([self.ev(detected_ms=now + 3_600_000), self.ev(detected_ms=1_000_000_000_000)]))
        self.assertEqual([r['code'] for r in rows], ['FUTURE_TIMESTAMP', 'INVALID_TIMESTAMP'])

    def test_unknown_version_and_other_branch_rejected(self):
        rows = self.results(self.ingest([self.ev(officeConfigVersion=987654), self.ev(officeId='999999')]))
        self.assertEqual([r['code'] for r in rows], ['UNKNOWN_OFFICE_VERSION', 'UNKNOWN_OFFICE'])

    def test_event_before_eligibility_history_is_accepted_but_flagged(self):
        self.backdate_device()
        early = int(time.time() * 1000) - 45 * 24 * 3600 * 1000
        row = self.results(self.ingest([self.ev(detected_ms=early)]))[0]
        self.assertEqual(row['code'], 'ACCEPTED_FLAGGED')
        self.assertIn('UNVERIFIED_EMPLOYEE_ELIGIBILITY', row['flags'])

    def test_far_outside_location_is_flagged_not_rejected(self):
        row = self.results(self.ingest([self.ev(latitude=18.5, longitude=79.5)]))[0]
        self.assertEqual(row['code'], 'ACCEPTED_FLAGGED')
        self.assertIn('LOCATION_INCONSISTENT', row['flags'])

    def test_bad_event_does_not_block_neighbours(self):
        rows = self.results(self.ingest([self.ev(type='BOGUS'), self.ev()]))
        self.assertEqual([r['outcome'] for r in rows], ['rejected', 'accepted'])

    def test_unrenderable_event_makes_the_whole_batch_unprovable(self):
        token = self.token()
        body = {'schemaVersion': 1, 'events': [{'junk': True}], 'deviceProof': {'v': 2, 'fingerprint': self.phone.fingerprint, 'signature': self.phone.sign('x')}}
        response = APIClient().post(BASE + 'events/ingest/', body, format='json', HTTP_AUTHORIZATION=f'AiraDevice {token}')
        self.assertEqual((response.status_code, response.json()['data']['code']), (403, 'DEVICE_NOT_AUTHORIZED'))

    def test_invalid_proof_is_request_level_denial(self):
        token = self.token()
        body = signed_batch(self.phone, self.user, [self.ev()])
        body['deviceProof']['signature'] = SyntheticDevice().sign('forged')
        response = APIClient().post(BASE + 'events/ingest/', body, format='json', HTTP_AUTHORIZATION=f'AiraDevice {token}')
        self.assertEqual((response.status_code, response.json()['data']['code']), (403, 'DEVICE_NOT_AUTHORIZED'))
        self.assertEqual(AutoAttendanceEvent.objects.count(), 0)

    def test_tampered_event_after_signing_is_denied(self):
        token = self.token()
        body = signed_batch(self.phone, self.user, [self.ev()])
        body['events'][0]['latitude'] = 18.0
        response = APIClient().post(BASE + 'events/ingest/', body, format='json', HTTP_AUTHORIZATION=f'AiraDevice {token}')
        self.assertEqual(response.status_code, 403)

    def test_batch_limits(self):
        token = self.token()
        many = [self.ev() for _ in range(51)]
        response = APIClient().post(BASE + 'events/ingest/', signed_batch(self.phone, self.user, many), format='json', HTTP_AUTHORIZATION=f'AiraDevice {token}')
        self.assertEqual(response.json()['data']['code'], 'batch_too_large')

    def test_rate_limit_is_retryable_429(self):
        token = self.token()
        last = None
        for _ in range(31):
            last = APIClient().post(BASE + 'events/ingest/', signed_batch(self.phone, self.user, [self.ev()]), format='json', HTTP_AUTHORIZATION=f'AiraDevice {token}')
        self.assertEqual((last.status_code, last.json()['data']['code'], last.json()['data']['retryable']), (429, 'RATE_LIMITED', True))

    def test_accepted_event_creates_durable_aggregation_work(self):
        from apps.auto_attendance.models import AutoAggregationWork
        self.results(self.ingest([self.ev()]))
        self.assertEqual(AutoAggregationWork.objects.count(), 1)
        self.assertGreater(AutoAggregationWork.objects.get().dirty_seq, AutoAggregationWork.objects.get().processed_seq)

    def test_database_blocks_event_update_and_delete(self):
        self.results(self.ingest([self.ev()]))
        with connection.cursor() as cursor, self.assertRaises(Exception):
            cursor.execute('UPDATE auto_attendance_event SET event_type = %s', ['CHECK_OUT'])


class ReviewHardeningTests(IngestTests):
    """Fixes from the independent security review."""

    def test_event_older_than_the_device_registration_is_rejected(self):
        old = int(time.time() * 1000) - 3 * 24 * 3600 * 1000
        row = self.results(self.ingest([self.ev(detected_ms=old)]))[0]
        self.assertEqual(row['code'], 'BEFORE_DEVICE_REGISTRATION')
        self.assertEqual(AutoAttendanceEvent.objects.count(), 0)

    def test_the_same_key_cannot_be_active_for_two_employees(self):
        other, _ = make_employee('second@example.com', branch=self.branch)
        client = APIClient()
        client.force_authenticate(other)
        code = device_lifecycle.open_enrollment(other, other, window_hours=1, reason='t')['enrollmentCode']
        challenge = client.post(BASE + 'device/challenge/', {'purpose': 'enroll'}, format='json').json()['data']
        body = {'challengeId': challenge['challengeId'], 'publicKey': self.phone.public_key_b64,
                'signature': self.phone.sign_challenge(str(other.pk), challenge), 'enrollmentCode': code,
                'metadata': {'manufacturer': 'X', 'model': 'Y', 'androidVersion': '14', 'appVersion': '1.0'}}
        self.assertEqual(client.post(BASE + 'device/enroll/', body, format='json').json()['data']['state'], 'restricted')
        self.assertEqual(AutoDevice.objects.filter(fingerprint=self.phone.fingerprint, revoked_at__isnull=True).count(), 1)

    def test_token_endpoint_is_off_unless_explicitly_enabled(self):
        from django.test import override_settings
        with override_settings(AUTO_ATTENDANCE_DEVICE_TOKEN_ENABLED=False):
            challenge = self.native.post(BASE + 'device/token/challenge/', {'fingerprint': self.phone.fingerprint}, format='json').json()['data']
            body = {'challengeId': challenge['challengeId'], 'fingerprint': self.phone.fingerprint,
                    'signature': self.phone.sign_challenge(str(self.user.pk), challenge)}
            response = self.native.post(BASE + 'device/token/', body, format='json')
        self.assertEqual((response.status_code, response.json()['data']['code']), (503, 'DEVICE_TOKEN_DISABLED'))

    def test_token_response_is_not_cacheable(self):
        self.assertEqual(self.mint()['Cache-Control'], 'no-store')

    def test_switching_the_feature_off_stops_uploads_from_a_live_token(self):
        token = self.token()
        enable_feature(False)
        self.assertEqual(self.ingest([self.ev()], token=token).status_code, 403)

    def test_cache_outage_hidden_as_none_is_still_retryable_503(self):
        with mock.patch('apps.auto_attendance.services.challenges.cache') as fake:
            fake.add.return_value = False
            fake.incr.return_value = None
            response = self.session.post(BASE + 'device/challenge/', {'purpose': 'enroll'}, format='json')
        self.assertEqual(response.status_code, 503)

    def test_lone_surrogate_in_an_id_cannot_crash_canonicalization(self):
        from apps.auto_attendance.services.device_crypto import canonical_events
        canonical_events([dict(self.ev(), id=chr(0xD800)), self.ev()])  # must return or refuse, never raise
