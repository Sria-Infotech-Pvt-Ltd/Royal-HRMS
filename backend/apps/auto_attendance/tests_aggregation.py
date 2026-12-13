"""Aggregation, calculation integration, corrections/recovery and reminders. Official attendance must never change."""
import uuid
from datetime import datetime, timedelta
from unittest import mock
from zoneinfo import ZoneInfo

from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import User
from apps.attendance.models import AttendancePunch, AttendanceRecord
from apps.auto_attendance.models import (
    AutoAggregationWork, AutoAttendanceEvent, AutoCorrection, AutoCorrectionRequest, AutoDailyAuthorization, AutoDailySummary,
    AutoDevice, AutoDeviceRegistry,
)
from apps.auto_attendance.services import aggregation, corrections, recovery, reminders
from apps.auto_attendance.services.aggregation_work import mark_dirty
from apps.auto_attendance.tests_support import CONFIGURED, current_geofence, enable_feature, make_employee, reset_cache

IST = ZoneInfo('Asia/Kolkata')


class DayFixture(TestCase):
    """A past day with the reference worked example: 08:50 arrive, 09:00 verified, 11:00 out, 11:15 in, 13:00 out, 14:00 in, 18:00 out."""

    def setUp(self):
        reset_cache()
        enable_feature(True)
        self.user, self.branch = make_employee()
        self.version = current_geofence(self.branch)
        self.day = timezone.localdate() - timedelta(days=2)
        registry = AutoDeviceRegistry.objects.create(employee=self.user, state='active', auth_version=1)
        self.device = AutoDevice.objects.create(
            registry=registry, fingerprint='a' * 64, public_key_b64='x', registration_generation=1, auth_version_at_registration=1,
            registered_at=timezone.now() - timedelta(days=40),
        )

    def at(self, hour, minute=0):
        return datetime.combine(self.day, datetime.min.time().replace(hour=hour, minute=minute), tzinfo=IST)

    def add_event(self, kind, hour, minute=0, **kw):
        moment = self.at(hour, minute)
        return AutoAttendanceEvent.objects.create(
            id=uuid.uuid4(), employee=self.user, device=self.device, branch=self.branch, geofence_version=self.version,
            registration_generation=1, event_type=kind, source=kw.get('source', 'GEOFENCE_TRANSITION'),
            classification=kw.get('classification', 'BOUNDARY_TRANSITION'), detected_at=moment, received_at=moment + timedelta(minutes=1),
            working_date=self.day, validation_status='ACCEPTED', validation_flags=[], location_check='NOT_AVAILABLE', content_hash='h' * 64,
        )

    def build_example(self):
        for kind, hour, minute in (('CHECK_IN', 8, 50), ('CHECK_OUT', 11, 0), ('CHECK_IN', 11, 15), ('CHECK_OUT', 13, 0), ('CHECK_IN', 14, 0), ('CHECK_OUT', 18, 0)):
            self.add_event(kind, hour, minute)
        AutoDailyAuthorization.objects.create(
            employee=self.user, working_date=self.day, device=self.device, device_auth_version=1, authorization_epoch=1, branch=self.branch,
            geofence_version=self.version, verified_at=self.at(9, 0), face_verified=True, identity_assurance='FACE_VERIFIED')
        mark_dirty(self.user.pk, self.day)

    def official_counts(self):
        return AttendancePunch.objects.count(), AttendanceRecord.objects.count()


@CONFIGURED
class AggregationTests(DayFixture):
    def test_worked_example_and_official_attendance_untouched(self):
        before = self.official_counts()
        self.build_example()
        self.assertEqual(aggregation.drain()['done'], 1)
        summary = AutoDailySummary.objects.get()
        self.assertEqual(summary.confirmed_seconds, 27900)       # 7h45m verified presence
        self.assertEqual(summary.outside_seconds, 4500)          # 1h15m outside, NOT a fixed break deduction
        self.assertEqual(summary.result['pre_verification_observed_seconds'], 600)  # 08:50-09:00
        self.assertEqual(summary.first_verified_in_at, self.at(9, 0))
        self.assertEqual(summary.latest_out_at, self.at(18, 0))
        self.assertEqual(self.official_counts(), before)

    def test_no_activation_means_nothing_is_confirmed(self):
        self.add_event('CHECK_IN', 9, 0)
        self.add_event('CHECK_OUT', 17, 0)
        mark_dirty(self.user.pk, self.day)
        aggregation.drain()
        summary = AutoDailySummary.objects.get()
        self.assertEqual(summary.confirmed_seconds, 0)
        self.assertEqual(summary.result['pre_verification_observed_seconds'], 8 * 3600)

    def test_recompute_is_idempotent_and_skips_unneeded_rewrites(self):
        self.build_example()
        aggregation.drain()
        first = AutoDailySummary.objects.get()
        stamp = first.calculated_at
        mark_dirty(self.user.pk, self.day)
        aggregation.drain()
        again = AutoDailySummary.objects.get()
        self.assertEqual((again.result_hash, again.calculated_at), (first.result_hash, stamp))

    def test_delayed_event_triggers_recalculation(self):
        self.build_example()
        aggregation.drain()
        self.add_event('CHECK_OUT', 18, 30)  # arrives later (out of order)
        mark_dirty(self.user.pk, self.day)
        aggregation.drain()
        self.assertEqual(AutoDailySummary.objects.get().result['unmatched_check_out_count'], 1)

    def test_work_dirtied_during_processing_is_not_lost(self):
        self.build_example()
        claimed = aggregation._claim('worker-a')
        work_id, seq_read = claimed
        mark_dirty(self.user.pk, self.day)  # a new event arrives while worker A is calculating
        AutoAggregationWork.objects.filter(pk=work_id).update(next_attempt_at=timezone.now())
        self.assertTrue(aggregation._finish(work_id, 'worker-a', seq_read, None))
        work = AutoAggregationWork.objects.get()
        self.assertGreater(work.dirty_seq, work.processed_seq)  # still pending
        self.assertEqual(aggregation.drain()['done'], 1)
        work.refresh_from_db()
        self.assertEqual(work.dirty_seq, work.processed_seq)

    def test_crashed_worker_lease_expires_and_stale_worker_cannot_write(self):
        self.build_example()
        work_id, seq_read = aggregation._claim('worker-a')
        AutoAggregationWork.objects.filter(pk=work_id).update(lease_expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(aggregation.process_one('worker-b'), 'done')       # takes over after the lease expired
        calculated = aggregation.calculate_day(self.user.pk, self.day)
        self.assertFalse(aggregation._finish(work_id, 'worker-a', seq_read, calculated))  # stale worker refused

    def test_failure_backs_off_and_stays_pending(self):
        self.build_example()
        with mock.patch.object(aggregation, 'calculate_day', side_effect=RuntimeError('boom')):
            self.assertEqual(aggregation.drain()['failed'], 1)
        work = AutoAggregationWork.objects.get()
        self.assertEqual((work.attempts, work.last_error), (1, 'RuntimeError'))
        self.assertGreater(work.next_attempt_at, timezone.now())
        self.assertGreater(work.dirty_seq, work.processed_seq)
        self.assertEqual(aggregation.drain()['done'], 0)  # not due yet

    def test_reconcile_requeues_a_summary_missing_for_an_activation(self):
        today = timezone.localdate()
        AutoDailyAuthorization.objects.create(
            employee=self.user, working_date=today, device=self.device, device_auth_version=1, authorization_epoch=1, branch=self.branch,
            geofence_version=self.version, verified_at=timezone.now(), face_verified=True, identity_assurance='FACE_VERIFIED')
        self.assertEqual(aggregation.reconcile()['queued'], 1)
        self.assertEqual(AutoDailySummary.objects.filter(working_date=today).count(), 1)

    def test_evidence_and_authorization_are_immutable_in_the_database(self):
        self.build_example()
        with self.assertRaises(Exception):
            AutoDailyAuthorization.objects.update(face_verified=False)

    def test_feature_disable_keeps_all_evidence(self):
        self.build_example()
        from apps.auto_attendance.services import admin_ops
        admin_ops.update_settings(self.user, {'is_enabled': False})
        self.assertEqual(AutoAttendanceEvent.objects.count(), 6)
        self.assertEqual(AutoDailyAuthorization.objects.count(), 1)


@CONFIGURED
class RecoveryTests(DayFixture):
    def setUp(self):
        super().setUp()
        self.admin = User.objects.get(pk=self.user.pk).__class__.objects.create_user(email='boss@example.com', password='x', full_name='Boss')
        User.objects.filter(pk=self.admin.pk).update(is_superuser=True)
        self.admin.refresh_from_db()
        self.build_example()
        aggregation.drain()

    def request_add_out(self):
        row = recovery.create_request(self.user, working_date=self.day, kind='ADD_EVENT',
                                      payload={'type': 'CHECK_OUT', 'detectedAtMs': int(self.at(18, 30).timestamp() * 1000)}, reason='Phone died')
        AutoCorrectionRequest.objects.filter(pk=row.pk).update(l1_approver=self.admin, l2_approver=None, status='pending')
        return AutoCorrectionRequest.objects.get(pk=row.pk)

    def test_approval_appends_overlay_recalculates_and_never_touches_official_attendance(self):
        before = (AttendancePunch.objects.count(), AttendanceRecord.objects.count())
        row = self.request_add_out()
        recovery.decide(row.pk, self.admin, approve=True)
        correction = AutoCorrection.objects.get()
        self.assertEqual((correction.kind, correction.request_id), ('ADD_EVENT', row.pk))
        aggregation.drain()
        summary = AutoDailySummary.objects.get()
        self.assertEqual(summary.latest_out_at, self.at(18, 0))  # admin-added OUT is not a verified boundary: it never becomes verified
        self.assertEqual(AutoAttendanceEvent.objects.count(), 6)  # raw evidence untouched
        self.assertEqual((AttendancePunch.objects.count(), AttendanceRecord.objects.count()), before)

    def test_rejection_appends_nothing(self):
        recovery.decide(self.request_add_out().pk, self.admin, approve=False, remarks='no')
        self.assertEqual(AutoCorrection.objects.count(), 0)

    def test_employee_cannot_approve_own_request_and_double_decision_is_refused(self):
        row = self.request_add_out()
        from apps.auto_attendance.services.errors import AutoApiError
        with self.assertRaises(AutoApiError):
            recovery.decide(row.pk, self.user, approve=True)
        recovery.decide(row.pk, self.admin, approve=True)
        with self.assertRaises(AutoApiError) as ctx:
            recovery.decide(row.pk, self.admin, approve=True)
        self.assertEqual(ctx.exception.code, 'ALREADY_DECIDED')

    def test_stale_basis_revision_conflicts_and_reversal_is_append_only(self):
        from apps.auto_attendance.services.errors import AutoApiError
        row = self.request_add_out()
        with self.assertRaises(AutoApiError) as ctx:
            recovery.decide(row.pk, self.admin, approve=True, basis_revision='0' * 32)
        self.assertEqual(ctx.exception.code, 'REVISION_CONFLICT')
        recovery.decide(row.pk, self.admin, approve=True)
        original = AutoCorrection.objects.get(kind='ADD_EVENT')
        corrections.reverse_correction(original.pk, by=self.admin, reason='Mistake')
        self.assertEqual(AutoCorrection.objects.count(), 2)
        with self.assertRaises(AutoApiError):
            corrections.reverse_correction(original.pk, by=self.admin, reason='again')
        aggregation.drain()
        self.assertEqual(AutoDailySummary.objects.get().result['admin_corrected_presence_seconds'], None)

    def test_correction_rows_cannot_be_edited(self):
        recovery.decide(self.request_add_out().pk, self.admin, approve=True)
        with self.assertRaises(Exception):
            AutoCorrection.objects.update(reason='tampered')

    def test_recovery_window_and_kind_are_validated(self):
        from apps.auto_attendance.services.errors import AutoApiError
        with self.assertRaises(AutoApiError):
            recovery.create_request(self.user, working_date=timezone.localdate() - timedelta(days=90), kind='ADD_EVENT', payload={'type': 'CHECK_IN', 'detectedAtMs': 1}, reason='old')
        with self.assertRaises(AutoApiError):
            recovery.create_request(self.user, working_date=self.day, kind='REVERSE', payload={}, reason='not allowed')


@CONFIGURED
class EscalationTests(DayFixture):
    def setUp(self):
        super().setUp()
        self.today = timezone.localdate()
        arrival = timezone.now() - timedelta(hours=2)
        AutoAttendanceEvent.objects.create(
            id=uuid.uuid4(), employee=self.user, device=self.device, branch=self.branch, geofence_version=self.version, registration_generation=1,
            event_type='CHECK_IN', source='GEOFENCE_TRANSITION', classification='BOUNDARY_TRANSITION', detected_at=arrival, received_at=arrival,
            working_date=self.today, validation_status='ACCEPTED', validation_flags=[], location_check='NOT_AVAILABLE', content_hash='h' * 64)
        AutoDailySummary.objects.create(employee=self.user, working_date=self.today, branch=self.branch, status='PROVISIONAL', first_observed_at=arrival)
        self.patch = mock.patch('apps.auto_attendance.services.reminders.not_applicable_reason', return_value=None)
        self.patch.start()
        self.addCleanup(self.patch.stop)

    def test_escalates_once_per_day(self):
        approver = User.objects.create_user(email='hr@example.com', password='x', full_name='HR')
        with mock.patch('apps.attendance.services_face_approval.approvers_for', return_value=[approver]), \
                mock.patch('apps.notifications.signals._notify') as notify:
            later = timezone.now() + timedelta(hours=24)  # an explicit clock: whether an escalation is due depends on the time of day
            first = reminders.escalate_pending_verifications(now=later)
            second = reminders.escalate_pending_verifications(now=later)
        self.assertEqual((first['escalated'], second['escalated']), (1, 0))
        self.assertEqual(notify.call_count, 1)

    def test_verified_employee_is_not_escalated(self):
        AutoDailyAuthorization.objects.create(
            employee=self.user, working_date=self.today, device=self.device, device_auth_version=1, authorization_epoch=1, branch=self.branch,
            geofence_version=self.version, verified_at=timezone.now(), face_verified=True, identity_assurance='FACE_VERIFIED')
        self.assertEqual(reminders.escalate_pending_verifications(now=timezone.now() + timedelta(hours=24))['escalated'], 0)  # due by the clock, so only the rule under test can stop it

    def test_leaving_before_verification_suppresses_and_disabled_feature_does_nothing(self):
        out = timezone.now() - timedelta(minutes=30)
        AutoAttendanceEvent.objects.create(
            id=uuid.uuid4(), employee=self.user, device=self.device, branch=self.branch, geofence_version=self.version, registration_generation=1,
            event_type='CHECK_OUT', source='GEOFENCE_TRANSITION', classification='BOUNDARY_TRANSITION', detected_at=out, received_at=out,
            working_date=self.today, validation_status='ACCEPTED', validation_flags=[], location_check='NOT_AVAILABLE', content_hash='g' * 64)
        self.assertEqual(reminders.escalate_pending_verifications(now=timezone.now() + timedelta(hours=24))['escalated'], 0)  # due by the clock, so only the rule under test can stop it
        enable_feature(False)
        self.assertEqual(reminders.escalate_pending_verifications()['skipped'], 'FEATURE_DISABLED')

    def test_reminder_policy_never_overrides_silent_mode(self):
        policy = reminders.reminder_policy()
        self.assertFalse(policy['overridesSilentMode'])
        self.assertEqual((policy['maxSnoozesPerDay'], policy['snoozeMinutes']), (1, 5))
