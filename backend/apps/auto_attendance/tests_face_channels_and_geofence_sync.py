"""Separate face-failure counting for the daily verification, the repeated-failure alert, secure transport,
immediate geofence version sync, and the local-time (IST, not UTC) fixes."""
from datetime import datetime, timedelta, timezone as dt_timezone
from types import SimpleNamespace
from unittest import mock

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.attendance.models import FaceVerificationAttempt
from apps.attendance.services_face_antispoofing import (
    ATTEMPT_CAP_WINDOW_SECONDS, AUTO_ATTENDANCE_SOURCE, MAX_FAILED_ATTEMPTS, FaceAntiSpoofingGuard,
)
from apps.auto_attendance.models import AutoAttendanceSettings, AutoDailySummary, BranchGeofenceVersion
from apps.auto_attendance.services import face_alerts, geofence, reminders
from apps.auto_attendance.services.aggregation import reconcile
from apps.auto_attendance.tests_activation import APPLICABLE, FACE_NO, FACE_OK, VERIFY
from apps.auto_attendance.tests_device_flow import BASE, DeviceFlowBase
from apps.auto_attendance.tests_support import CONFIGURED, current_geofence, enable_feature, make_employee, reset_cache


def fail(employee, source, count=1, age_seconds=0):
    for number in range(count):
        row = FaceVerificationAttempt.objects.create(
            employee=employee, source=source, capture_session_id=f'c{number}', embedding_fingerprint=f'{source}{number}',
            is_match=False, rejection_reason='mismatch',
        )
        if age_seconds:
            FaceVerificationAttempt.objects.filter(pk=row.pk).update(created_at=timezone.now() - timedelta(seconds=age_seconds))


@CONFIGURED
class SeparateFaceCountTests(TestCase):
    def setUp(self):
        reset_cache()
        self.user, _ = make_employee()

    def test_punch_failures_never_lock_the_daily_verification(self):
        fail(self.user, 'web', MAX_FAILED_ATTEMPTS)
        self.assertTrue(FaceAntiSpoofingGuard.check_attempt_cap(self.user, 'web'))
        self.assertFalse(FaceAntiSpoofingGuard.check_attempt_cap(self.user, AUTO_ATTENDANCE_SOURCE))
        self.assertIsNone(FaceAntiSpoofingGuard.seconds_until_unblocked(self.user, AUTO_ATTENDANCE_SOURCE))

    def test_daily_verification_failures_never_lock_normal_punches(self):
        fail(self.user, AUTO_ATTENDANCE_SOURCE, MAX_FAILED_ATTEMPTS)
        self.assertTrue(FaceAntiSpoofingGuard.check_attempt_cap(self.user, AUTO_ATTENDANCE_SOURCE))
        for source in ('web', 'mobile', 'voice'):
            self.assertFalse(FaceAntiSpoofingGuard.check_attempt_cap(self.user, source), source)
            self.assertIsNone(FaceAntiSpoofingGuard.seconds_until_unblocked(self.user, source))

    def test_normal_punch_channels_still_share_one_count(self):
        fail(self.user, 'web', 3)
        fail(self.user, 'voice', 2)
        self.assertTrue(FaceAntiSpoofingGuard.check_attempt_cap(self.user, 'mobile'))  # switching channel does not reset it

    def test_same_limit_and_window_as_before(self):
        self.assertEqual((MAX_FAILED_ATTEMPTS, ATTEMPT_CAP_WINDOW_SECONDS), (5, 900))
        fail(self.user, AUTO_ATTENDANCE_SOURCE, MAX_FAILED_ATTEMPTS - 1)
        self.assertFalse(FaceAntiSpoofingGuard.check_attempt_cap(self.user, AUTO_ATTENDANCE_SOURCE))
        fail(self.user, AUTO_ATTENDANCE_SOURCE, 1)
        self.assertTrue(FaceAntiSpoofingGuard.check_attempt_cap(self.user, AUTO_ATTENDANCE_SOURCE))
        remaining = FaceAntiSpoofingGuard.seconds_until_unblocked(self.user, AUTO_ATTENDANCE_SOURCE)
        self.assertTrue(0 < remaining <= ATTEMPT_CAP_WINDOW_SECONDS + 1)

    def test_old_failures_age_out(self):
        fail(self.user, AUTO_ATTENDANCE_SOURCE, MAX_FAILED_ATTEMPTS, age_seconds=ATTEMPT_CAP_WINDOW_SECONDS + 60)
        self.assertFalse(FaceAntiSpoofingGuard.check_attempt_cap(self.user, AUTO_ATTENDANCE_SOURCE))

    def test_the_real_gate_blocks_only_the_channel_that_failed(self):
        from apps.attendance.services_face_gates import anti_spoofing_rejection
        fail(self.user, AUTO_ATTENDANCE_SOURCE, MAX_FAILED_ATTEMPTS)
        punch = anti_spoofing_rejection(self.user, 'web', 'new-session', 'fp-new', True, 0.9, {})
        daily = anti_spoofing_rejection(self.user, AUTO_ATTENDANCE_SOURCE, 'new-session-2', 'fp-new-2', True, 0.9, {})
        self.assertIsNone(punch)  # the punch goes on to the real face match: nothing was skipped or weakened
        self.assertTrue(daily is not None and daily.blocked)

    def test_the_attempt_source_does_not_break_existing_readers(self):
        fail(self.user, AUTO_ATTENDANCE_SOURCE, 6)
        from apps.attendance.services_face_anomalies import _attempt_flags
        admin = User.objects.create_user(email='anom@example.com', password='x', full_name='A')
        User.objects.filter(pk=admin.pk).update(is_superuser=True)
        admin.refresh_from_db()
        flags = {}
        from collections import defaultdict
        flags = defaultdict(dict)
        with mock.patch('apps.attendance.services_face_anomalies.scope_q', return_value=__import__('django').db.models.Q()):
            _attempt_flags(admin, timezone.now() - timedelta(days=1), flags)
        self.assertEqual(flags[self.user.pk].get('repeated_refusals'), 6)  # HR's own report still sees these refusals
        self.assertIn('autogeo', str(FaceVerificationAttempt.objects.first()))


@CONFIGURED
class RepeatedFailureAlertTests(TestCase):
    def setUp(self):
        reset_cache()
        self.user, _ = make_employee()
        self.hr = User.objects.create_user(email='hrhead@example.com', password='x', full_name='HR Head')
        User.objects.filter(pk=self.user.pk).update(hr=self.hr)
        self.user.refresh_from_db()

    def test_no_alert_below_the_limit_then_one_alert_at_it(self):
        with mock.patch('apps.notifications.signals._notify') as notify:
            fail(self.user, AUTO_ATTENDANCE_SOURCE, MAX_FAILED_ATTEMPTS - 1)
            self.assertEqual(face_alerts.alert_if_repeated_failures(self.user), 0)
            fail(self.user, AUTO_ATTENDANCE_SOURCE, 1)
            sent = face_alerts.alert_if_repeated_failures(self.user)
        self.assertGreaterEqual(sent, 1)
        self.assertIn(self.hr, [call.args[0] for call in notify.call_args_list])  # the employee's own HR is told
        self.assertNotIn(self.user, [call.args[0] for call in notify.call_args_list])

    def test_alert_has_no_face_data_and_is_sent_once_per_window(self):
        fail(self.user, AUTO_ATTENDANCE_SOURCE, MAX_FAILED_ATTEMPTS)
        from apps.notifications.models import Notification
        first = face_alerts.alert_if_repeated_failures(self.user)
        second = face_alerts.alert_if_repeated_failures(self.user)
        self.assertGreaterEqual(first, 1)
        self.assertEqual(second, 0)
        note = Notification.objects.filter(user=self.hr).latest('created_at')
        text = (note.title + ' ' + note.message).lower()
        for forbidden in ('embedding', 'image', 'photo', 'distance', 'fingerprint'):
            self.assertNotIn(forbidden, text)
        self.assertIn(str(MAX_FAILED_ATTEMPTS), note.message)

    def test_normal_punch_failures_do_not_trigger_the_alert(self):
        fail(self.user, 'web', MAX_FAILED_ATTEMPTS)
        self.assertEqual(face_alerts.alert_if_repeated_failures(self.user), 0)

    def test_an_alert_problem_never_breaks_verification(self):
        fail(self.user, AUTO_ATTENDANCE_SOURCE, MAX_FAILED_ATTEMPTS)
        with mock.patch('apps.notifications.signals._notify', side_effect=RuntimeError('mail down')):
            self.assertEqual(face_alerts.alert_if_repeated_failures(self.user), 0)


class SecureTransportAndSourceTests(DeviceFlowBase):
    def setUp(self):
        super().setUp()
        self.enroll()
        geo = SimpleNamespace(is_allowed=True, branch=self.branch, rejection_message='')
        for patcher in (mock.patch('apps.attendance.services_geofencing.GeofencingService.validate', return_value=geo), mock.patch(APPLICABLE, return_value=None)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def post_activation(self, face=FACE_NO, **client_kwargs):
        challenge = self.session.post(BASE + 'device/challenge/', {'purpose': 'activate', 'fingerprint': self.phone.fingerprint}, format='json').json()['data']
        body = {'challengeId': challenge['challengeId'], 'fingerprint': self.phone.fingerprint, 'signature': self.phone.sign_challenge(str(self.user.pk), challenge),
                'latitude': 17.4, 'longitude': 78.4, 'accuracy': 10.0, 'face_embedding': [0.1] * 4, 'liveness_passed': True, 'liveness_score': 0.9, 'capture_session_id': 'cap1'}
        with mock.patch(VERIFY, return_value=face) as verify:
            self.session.post(BASE + 'daily/activate/', body, format='json', **client_kwargs)
        return verify.call_args

    def test_the_real_transport_is_passed_to_face_verification_over_http_and_https(self):
        http = self.post_activation()
        self.assertIs(http.kwargs['is_secure'], False)
        self.assertEqual(http.args[1], AUTO_ATTENDANCE_SOURCE)
        reset_cache()
        https = self.post_activation(face=FACE_OK, secure=True)
        self.assertIs(https.kwargs['is_secure'], True)

    def test_face_data_over_plain_http_is_refused_by_the_real_verifier(self):
        from apps.attendance.services_face_matching import FaceVerificationService
        from django.test import override_settings
        with override_settings(IS_LOCAL_OR_TEST_ENV=False), \
                mock.patch('apps.attendance.services_face_matching.is_face_verification_mandatory', return_value=True), \
                mock.patch('apps.attendance.services_face_policy.is_exempt', return_value=False), \
                mock.patch.object(FaceVerificationService, '_resolve_active_registration', return_value=SimpleNamespace(pk=1)):
            outcome = FaceVerificationService.verify_for_punch(self.user, AUTO_ATTENDANCE_SOURCE, [0.1] * 4, capture_session_id='x', is_secure=False)
        # Face data over plain HTTP is refused (this check is skipped only in local/test environments, switched off here).
        self.assertTrue(outcome.blocked and not outcome.is_match)
        self.assertEqual(FaceVerificationAttempt.objects.filter(employee=self.user, source=AUTO_ATTENDANCE_SOURCE).count(), 1)


@CONFIGURED
class GeofenceSyncTests(TestCase):
    def setUp(self):
        reset_cache()
        enable_feature(True)
        self.user, self.branch = make_employee()
        self.first = current_geofence(self.branch)

    def save_branch(self, **changes):
        for name, value in changes.items():
            setattr(self.branch, name, value)
        with self.captureOnCommitCallbacks(execute=True):
            self.branch.save()

    def test_new_version_is_created_as_soon_as_hr_saves(self):
        self.save_branch(latitude=17.5, allowed_radius_meters=200)
        versions = list(BranchGeofenceVersion.objects.filter(branch=self.branch).order_by('effective_from'))
        self.assertEqual(len(versions), 2)
        self.assertIsNotNone(versions[0].valid_to)
        self.assertIsNone(versions[1].valid_to)
        self.assertEqual((float(versions[1].latitude), versions[1].radius_meters), (17.5, 200))

    def test_old_version_is_left_exactly_as_it_was(self):
        before = BranchGeofenceVersion.objects.filter(pk=self.first.pk).values('latitude', 'longitude', 'radius_meters', 'effective_from', 'is_active').get()
        self.save_branch(longitude=78.9)
        after = BranchGeofenceVersion.objects.filter(pk=self.first.pk).values('latitude', 'longitude', 'radius_meters', 'effective_from', 'is_active').get()
        self.assertEqual(before, after)

    def test_a_save_that_changes_nothing_about_the_fence_adds_no_version(self):
        self.save_branch(branch_name='Renamed')
        self.assertEqual(BranchGeofenceVersion.objects.filter(branch=self.branch).count(), 1)
        with self.captureOnCommitCallbacks(execute=True):
            self.branch.save(update_fields=['branch_name', 'updated_at'])
        self.assertEqual(BranchGeofenceVersion.objects.filter(branch=self.branch).count(), 1)

    def test_multi_geofence_table_changes_also_trigger_a_sync(self):
        from apps.attendance.models_geofence import Geofence
        with mock.patch('apps.auto_attendance.services.geofence.sync_branch') as sync, self.captureOnCommitCallbacks(execute=True):
            fence = Geofence.objects.create(code='G1', name='G1', branch=self.branch, center_latitude=17.4, center_longitude=78.4, radius_meters=100)
        sync.assert_called_with(self.branch.pk)
        with mock.patch('apps.auto_attendance.services.geofence.sync_branch') as after_delete, self.captureOnCommitCallbacks(execute=True):
            fence.delete()
        after_delete.assert_called_with(self.branch.pk)

    def test_a_failure_never_blocks_hr_and_is_retried(self):
        with mock.patch('apps.auto_attendance.services.geofence.sync_branch', side_effect=RuntimeError('boom')), \
                mock.patch('apps.auto_attendance.tasks.sync_branch_geofence.apply_async') as retry:
            self.save_branch(latitude=17.6)  # must not raise
        self.branch.refresh_from_db()
        self.assertEqual(float(self.branch.latitude), 17.6)  # HR's change is saved
        retry.assert_called_once()
        self.assertEqual(BranchGeofenceVersion.objects.filter(branch=self.branch).count(), 1)

    def test_bulk_update_bypasses_signals_but_the_sweep_catches_it(self):
        from apps.branch.models import Branch
        Branch.objects.filter(pk=self.branch.pk).update(latitude=17.7)
        self.assertEqual(BranchGeofenceVersion.objects.filter(branch=self.branch).count(), 1)
        result = reconcile()
        self.assertEqual(result['geofence']['created'], 1)
        self.assertEqual(float(BranchGeofenceVersion.objects.filter(branch=self.branch, valid_to__isnull=True).get().latitude), 17.7)

    def test_nothing_is_written_while_the_feature_is_off(self):
        enable_feature(False)
        self.save_branch(latitude=17.8)
        self.assertEqual(BranchGeofenceVersion.objects.filter(branch=self.branch).count(), 1)

    def test_switching_geofencing_off_closes_the_version_without_side_effects(self):
        self.save_branch(geofencing_enabled=False)
        version = BranchGeofenceVersion.objects.get(pk=self.first.pk)
        self.assertIsNotNone(version.valid_to)
        self.assertEqual(BranchGeofenceVersion.objects.filter(branch=self.branch, valid_to__isnull=True).count(), 0)
        self.assertEqual(float(version.latitude), float(self.first.latitude))  # values untouched
        self.assertFalse(geofence.is_configured(self.branch))
        # nobody is asked to verify or reminded because of this
        self.assertFalse(reminders._still_applicable(self.user, timezone.localdate()))
        # turning it back on starts a fresh version
        self.save_branch(geofencing_enabled=True)
        self.assertEqual(BranchGeofenceVersion.objects.filter(branch=self.branch, valid_to__isnull=True).count(), 1)

    def test_clearing_the_coordinates_also_closes_it(self):
        self.save_branch(latitude=None, longitude=None)
        self.assertEqual(BranchGeofenceVersion.objects.filter(branch=self.branch, valid_to__isnull=True).count(), 0)


class NoFenceBehaviourTests(DeviceFlowBase):
    def setUp(self):
        super().setUp()
        self.enroll()
        from apps.branch.models import Branch
        Branch.objects.filter(pk=self.branch.pk).update(geofencing_enabled=False)
        self.branch.refresh_from_db()

    def test_no_daily_verification_is_requested_and_face_is_never_run(self):
        challenge = self.session.post(BASE + 'device/challenge/', {'purpose': 'activate', 'fingerprint': self.phone.fingerprint}, format='json').json()['data']
        body = {'challengeId': challenge['challengeId'], 'fingerprint': self.phone.fingerprint, 'signature': self.phone.sign_challenge(str(self.user.pk), challenge),
                'latitude': 17.4, 'longitude': 78.4, 'accuracy': 10.0, 'face_embedding': [0.1] * 4, 'liveness_passed': True, 'liveness_score': 0.9, 'capture_session_id': 'c'}
        with mock.patch(VERIFY) as verify, mock.patch(APPLICABLE, return_value=None):
            response = self.session.post(BASE + 'daily/activate/', body, format='json', secure=True)
        self.assertEqual((response.status_code, response.json()['data']['code']), (409, 'BRANCH_GEOFENCE_NOT_CONFIGURED'))
        verify.assert_not_called()
        self.assertEqual(FaceVerificationAttempt.objects.count(), 0)

    def test_today_view_asks_for_nothing_and_config_says_why(self):
        with mock.patch('apps.auto_attendance.services.employee_state.not_applicable_reason', return_value=None):
            today = self.session.get(BASE + 'today/').json()['data']
        self.assertEqual(today['attendance'], 'GEOFENCE_NOT_CONFIGURED')
        self.assertEqual(self.session.get(BASE + 'config/').json()['data']['feature'], 'BRANCH_GEOFENCE_NOT_CONFIGURED')

    def test_no_escalation_for_an_unfenced_branch(self):
        arrival = timezone.now() - timedelta(hours=3)
        AutoDailySummary.objects.create(employee=self.user, working_date=timezone.localdate(), branch=self.branch, status='PROVISIONAL', first_observed_at=arrival)
        with mock.patch('apps.notifications.signals._notify') as notify:
            self.assertEqual(reminders.escalate_pending_verifications()['escalated'], 0)
        notify.assert_not_called()


@CONFIGURED
class LocalTimeTests(TestCase):
    """Indian (IST) wall-clock times must never be read as UTC."""

    def test_shift_start_is_local_time_so_escalation_is_not_five_and_a_half_hours_late(self):
        summary = AutoDailySummary(working_date=timezone.localdate(), first_observed_at=timezone.now() - timedelta(days=1))
        config = AutoAttendanceSettings(escalation_after_minutes=30)
        start_local = datetime.combine(summary.working_date, reminders.shift_start(), tzinfo=timezone.get_current_timezone())
        self.assertFalse(reminders._due(summary, config, (start_local + timedelta(minutes=29)).astimezone(dt_timezone.utc)))
        self.assertTrue(reminders._due(summary, config, (start_local + timedelta(minutes=31)).astimezone(dt_timezone.utc)))

    def test_a_row_starting_after_the_local_day_ended_does_not_cover_that_day(self):
        from apps.auto_attendance.models import EmployeeAutoEligibility
        from apps.auto_attendance.services.calc_inputs import resolve_branch_id
        user, branch = make_employee('late@example.com')
        EmployeeAutoEligibility.objects.filter(employee=user).delete()
        day = timezone.localdate() - timedelta(days=3)
        next_day_2am_local = timezone.make_aware(datetime.combine(day + timedelta(days=1), datetime.min.time().replace(hour=2)), timezone.get_current_timezone())
        EmployeeAutoEligibility.objects.create(employee=user, is_enabled=True, monitoring_branch=branch, effective_from=next_day_2am_local)
        # 02:00 IST on the next day is 20:30 UTC on the working day: before UTC midnight, but after the local day ended
        self.assertIsNone(resolve_branch_id(user.pk, day))
