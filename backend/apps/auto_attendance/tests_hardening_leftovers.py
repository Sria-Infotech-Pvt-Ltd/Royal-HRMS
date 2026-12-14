"""Smaller review leftovers: keyed enrolment-code hash, trusted client address, global challenge cap,
merged rejection rows, and branch scope that follows where a day was recorded."""
import dataclasses
from types import SimpleNamespace
from unittest import mock

from django.test import RequestFactory, TestCase, override_settings
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.auto_attendance.models import AutoCorrectionRequest, AutoRejectedEvent
from apps.auto_attendance.services import aggregation, device_lifecycle, enrollment_codes, recovery, rules
from apps.auto_attendance.services.client_ip import get_client_ip
from apps.auto_attendance.services.errors import AutoApiError
from apps.auto_attendance.tests_aggregation import DayFixture
from apps.auto_attendance.tests_device_flow import BASE, DeviceFlowBase
from apps.auto_attendance.tests_support import CONFIGURED, make_branch, reset_cache

ADMIN = BASE + 'admin/'


class EnrolmentCodeHashTests(TestCase):
    def test_hash_needs_the_server_secret_and_still_matches(self):
        code, salt = 'ABCD-EFGH', enrollment_codes.new_salt()
        stored = enrollment_codes.hash_code(code, salt)
        self.assertEqual(len(stored), 64)
        self.assertTrue(enrollment_codes.matches('abcd efgh', salt, stored))  # case, spaces and dash do not matter
        self.assertFalse(enrollment_codes.matches('ABCD-EFGJ', salt, stored))
        with override_settings(SECRET_KEY='a-different-secret-key-for-this-test-only-0123456789'):
            self.assertNotEqual(enrollment_codes.hash_code(code, salt), stored)  # unkeyed SHA-256 would be identical


class ClientAddressTests(TestCase):
    def request(self, forwarded=None, remote='10.0.0.5'):
        extra = {'REMOTE_ADDR': remote}
        if forwarded is not None:
            extra['HTTP_X_FORWARDED_FOR'] = forwarded
        return RequestFactory().get('/', **extra)

    def test_a_forged_leftmost_entry_is_ignored(self):
        self.assertEqual(get_client_ip(self.request('6.6.6.6, 203.0.113.9')), '203.0.113.9')

    def test_no_header_uses_the_connection_address(self):
        self.assertEqual(get_client_ip(self.request()), '10.0.0.5')

    def test_two_trusted_proxies_pick_the_second_from_the_right(self):
        with override_settings(AUTO_ATTENDANCE_TRUSTED_PROXIES=2):
            self.assertEqual(get_client_ip(self.request('6.6.6.6, 203.0.113.9, 172.16.0.1')), '203.0.113.9')

    def test_too_few_entries_fall_back_to_the_connection_address(self):
        with override_settings(AUTO_ATTENDANCE_TRUSTED_PROXIES=3):
            self.assertEqual(get_client_ip(self.request('203.0.113.9')), '10.0.0.5')


@CONFIGURED
class GlobalChallengeCapTests(TestCase):
    def setUp(self):
        reset_cache()
        from apps.auto_attendance.tests_support import enable_feature
        enable_feature(True)

    def test_total_anonymous_challenges_are_bounded_whatever_the_fingerprint_or_address(self):
        with mock.patch.dict(rules.CATALOGUE, {'native_challenge_global_limit': dataclasses.replace(rules.CATALOGUE['native_challenge_global_limit'], default=2)}):
            for number in range(2):
                device_lifecycle.begin_native_challenge(f'{number:064x}', f'198.51.100.{number}')
            with self.assertRaises(AutoApiError) as caught:
                device_lifecycle.begin_native_challenge('f' * 64, '198.51.100.99')
        self.assertEqual((caught.exception.code, caught.exception.http_status), ('RATE_LIMITED', 429))


class RejectionMergeTests(DeviceFlowBase):
    def setUp(self):
        super().setUp()
        self.enroll()

    def test_malformed_events_without_an_id_share_one_row(self):
        for _ in range(4):
            response = self.ingest([dict(self.ev(), type='NOPE', id='not-an-id')])
            self.assertEqual(response.status_code, 200, response.content)
        rows = AutoRejectedEvent.objects.filter(employee=self.user, event_id__isnull=True)
        self.assertEqual((rows.count(), rows.first().attempts), (1, 4))


@CONFIGURED
class BranchScopeFollowsTheRecordedDayTests(DayFixture):
    """An employee transferred to branch B: branch B's manager must not reach days recorded at branch A."""

    def setUp(self):
        super().setUp()
        self.build_example()
        aggregation.drain()
        from apps.auto_attendance.services.eligibility import set_eligibility
        self.branch_b = make_branch('GEOB1')
        set_eligibility(self.user, is_enabled=True, branch=self.branch_b, changed_by=None, reason='transfer')
        self.manager_b = User.objects.create_user(email='mgrb@example.com', password='x', full_name='Manager B')
        User.objects.filter(pk=self.manager_b.pk).update(branch_fk=self.branch_b)
        self.manager_b.refresh_from_db()
        self.client = APIClient()
        self.client.force_authenticate(self.manager_b)
        patcher = mock.patch('apps.auto_attendance.services.scope._has_perm', side_effect=lambda user, perm: perm in {'auto_attendance.manage', 'auto_attendance.view_evidence'})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_summaries_and_evidence_of_the_old_branch_are_not_visible(self):
        summaries = self.client.get(ADMIN + f'employees/{self.user.pk}/summaries/').json()['data']
        self.assertEqual(list(summaries.get('results', summaries.get('items', []))), [])
        evidence = self.client.get(ADMIN + f'employees/{self.user.pk}/evidence/?date={self.day}').json()['data']
        self.assertEqual(evidence['events'], [])

    def test_a_direct_correction_on_an_old_branch_day_is_refused(self):
        from apps.auto_attendance.services import corrections
        body = {'workingDate': self.day.isoformat(), 'kind': 'ACKNOWLEDGE', 'reason': 'ok ok', 'payload': {},
                'basisRevision': corrections.current_revision(self.user.pk, self.day)}
        response = self.client.post(ADMIN + f'employees/{self.user.pk}/corrections/', body, format='json')
        self.assertEqual(response.status_code, 404)

    def test_a_non_assigned_approver_outside_the_day_branch_cannot_decide(self):
        row = recovery.create_request(self.user, working_date=self.day, kind='ADD_EVENT',
                                      payload={'type': 'CHECK_OUT', 'detectedAtMs': int(self.at(18, 30).timestamp() * 1000)}, reason='Phone died')
        AutoCorrectionRequest.objects.filter(pk=row.pk).update(l1_approver=None, l2_approver=None, status='pending')
        with mock.patch('apps.attendance.services_hr_corrections._can_approve_at_stage', return_value=True):
            with self.assertRaises(AutoApiError) as caught:
                recovery.decide(row.pk, self.manager_b, approve=True)
        self.assertEqual(caught.exception.code, 'NOT_AUTHORIZED')
