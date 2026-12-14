"""Location consent (append-only, gates Smart Geo) and retention (erases old coordinates only). Synthetic data only."""
import uuid
from datetime import timedelta

from django.db import DatabaseError, transaction
from django.utils import timezone

from apps.accounts.models import AuditLog
from apps.auto_attendance.models import AutoAttendanceEvent, AutoAttendanceRules, AutoConsent, AutoRejectedEvent
from apps.auto_attendance.services import consent, employee_state, retention, rules
from apps.auto_attendance.tests_aggregation import DayFixture
from apps.auto_attendance.tests_device_flow import BASE, DeviceFlowBase
from apps.auto_attendance.tests_live_admin import LiveAdminBase
from apps.auto_attendance.tests_support import CONFIGURED, make_branch


def save_rules(**values):
    AutoAttendanceRules.objects.update_or_create(pk=1, defaults={'values': values})
    rules.clear_cache()


class RulesCleanup:
    def setUp(self):
        super().setUp()
        rules.clear_cache()
        self.addCleanup(rules.clear_cache)


@CONFIGURED
class ConsentTests(RulesCleanup, DeviceFlowBase):
    def test_nothing_changes_while_consent_is_not_required(self):
        self.assertFalse(consent.blocks(self.user))
        self.assertEqual(consent.view(self.user)['state'], 'NOT_REQUIRED')

    def test_required_consent_blocks_until_the_current_wording_is_accepted(self):
        save_rules(consent_required=True, consent_text_version='v3')
        self.assertTrue(consent.blocks(self.user))
        self.assertEqual(self.session.post(BASE + 'consent/', {'textVersion': 'v2'}, format='json').status_code, 409)
        self.assertTrue(consent.blocks(self.user))
        response = self.session.post(BASE + 'consent/', {'textVersion': 'v3'}, format='json')
        self.assertEqual((response.status_code, response.json()['data']['state']), (200, 'GRANTED'))
        self.assertFalse(consent.blocks(self.user))

    def test_accepting_twice_keeps_one_row_and_a_new_wording_asks_again(self):
        save_rules(consent_required=True, consent_text_version='v1')
        consent.grant(self.user, 'v1')
        consent.grant(self.user, 'v1')
        self.assertEqual(AutoConsent.objects.count(), 1)
        save_rules(consent_required=True, consent_text_version='v2')
        self.assertTrue(consent.blocks(self.user))
        self.assertEqual(consent.view(self.user)['state'], 'REQUIRED')

    def test_withdrawal_blocks_even_when_consent_is_not_required_and_can_be_given_again(self):
        consent.withdraw(self.user)
        self.assertTrue(consent.blocks(self.user))
        self.assertEqual(consent.view(self.user)['state'], 'WITHDRAWN')
        consent.withdraw(self.user)
        self.assertEqual(AutoConsent.objects.count(), 1)  # withdrawing twice is one entry
        consent.grant(self.user, rules.get('consent_text_version'))
        self.assertFalse(consent.blocks(self.user))

    def test_every_decision_is_audited(self):
        consent.grant(self.user, 'v1')
        consent.withdraw(self.user)
        self.assertEqual(AuditLog.objects.filter(action__in=['auto_attendance_consent_granted', 'auto_attendance_consent_withdrawn']).count(), 2)

    def test_the_consent_log_cannot_be_edited_or_deleted(self):
        consent.grant(self.user, 'v1')
        for change in (lambda: AutoConsent.objects.update(action='withdrawn'), lambda: AutoConsent.objects.all().delete()):
            with self.assertRaises(DatabaseError), transaction.atomic():
                change()

    def test_token_and_upload_stop_without_consent_and_resume_with_it(self):
        self.enroll()
        token = self.token()
        save_rules(consent_required=True)
        denied = self.mint()
        self.assertEqual((denied.status_code, denied.json()['data']['code'], denied.json()['data']['retryable']), (403, 'CONSENT_REQUIRED', True))
        self.assertEqual(self.ingest([self.ev()], token=token).json()['data']['code'], 'CONSENT_REQUIRED')
        consent.grant(self.user, rules.get('consent_text_version'))
        self.assertEqual(self.mint().status_code, 200)
        consent.withdraw(self.user)
        self.assertEqual(self.ingest([self.ev()], token=token).status_code, 403)

    def test_today_and_config_show_the_state(self):
        save_rules(consent_required=True)
        self.assertEqual(employee_state.today_view(self.user)['attendance'], 'CONSENT_REQUIRED')
        self.assertEqual(employee_state.today_view(self.user)['consent']['state'], 'REQUIRED')
        consent.grant(self.user, rules.get('consent_text_version'))
        self.assertNotEqual(employee_state.today_view(self.user)['attendance'], 'CONSENT_REQUIRED')

    def test_withdraw_endpoint(self):
        response = self.session.post(BASE + 'consent/withdraw/', {}, format='json')
        self.assertEqual((response.status_code, response.json()['data']['state']), (200, 'WITHDRAWN'))


@CONFIGURED
class AdminConsentTests(RulesCleanup, LiveAdminBase):
    def test_list_shows_state_for_enabled_employees_and_is_scoped(self):
        save_rules(consent_required=True)
        data = self.root.get(BASE + 'admin/consent/').json()['data']
        self.assertEqual([row['state'] for row in data['results']], ['REQUIRED'])
        self.assertEqual(self.plain.get(BASE + 'admin/consent/').status_code, 403)
        other = self.scoped_client(make_branch(code='GEO02'))
        with self.manage_only():
            self.assertEqual(other.get(BASE + 'admin/consent/').json()['data']['results'], [])


@CONFIGURED
class RetentionTests(RulesCleanup, DayFixture):
    def old_event(self, days_ago, kind='CHECK_IN', **kw):
        day = timezone.localdate() - timedelta(days=days_ago)
        moment = timezone.now() - timedelta(days=days_ago)
        return AutoAttendanceEvent.objects.create(
            id=uuid.uuid4(), employee=self.user, device=self.device, branch=self.branch, geofence_version=self.version,
            registration_generation=1, event_type=kind, source='GEOFENCE_TRANSITION', classification='BOUNDARY_TRANSITION',
            detected_at=moment, received_at=moment, working_date=day, validation_status='ACCEPTED', validation_flags=[],
            location_check='CONSISTENT', content_hash='h' * 64, latitude=17.4, longitude=78.4, accuracy_meters=8.0, **kw,
        )

    def test_nothing_is_erased_until_retention_is_set(self):
        self.old_event(400)
        self.assertEqual(retention.run(), {'coordinatesErased': 0, 'rejectedDeleted': 0})
        self.assertEqual(AutoAttendanceEvent.objects.filter(latitude__isnull=False).count(), 1)

    def test_only_old_coordinates_are_erased_and_the_events_stay(self):
        old, recent = self.old_event(200), self.old_event(30, kind='CHECK_OUT')
        save_rules(location_retention_days=120)
        self.assertEqual(retention.run()['coordinatesErased'], 1)
        old.refresh_from_db()
        recent.refresh_from_db()
        self.assertEqual((old.latitude, old.longitude, old.accuracy_meters), (None, None, None))
        self.assertEqual((old.event_type, old.validation_status, old.location_check, old.content_hash), ('CHECK_IN', 'ACCEPTED', 'CONSISTENT', 'h' * 64))
        self.assertEqual((recent.latitude, recent.accuracy_meters), (17.4, 8.0))
        self.assertEqual(AutoAttendanceEvent.objects.count(), 2)

    def test_running_again_does_nothing_and_each_changing_run_is_audited_once(self):
        self.old_event(200)
        save_rules(location_retention_days=120)
        retention.run()
        self.assertEqual(retention.run(), {'coordinatesErased': 0, 'rejectedDeleted': 0})
        log = AuditLog.objects.get(action='auto_attendance_retention_run')
        self.assertEqual(log.changes, {'coordinatesErased': 1, 'rejectedDeleted': 0})

    def test_retention_shorter_than_the_correction_window_is_refused(self):
        floor = rules.retention_floor_days()
        self.assertEqual(floor, 99)  # parity range 92 days + 7
        for days in (1, 30, floor - 1):
            with self.subTest(days=days), self.assertRaises(Exception):
                rules.update_rules(None, {'location_retention_days': days})
        rules.update_rules(None, {'location_retention_days': floor})
        with self.assertRaises(Exception):
            rules.update_rules(None, {'parity_max_days': 366})  # would push the floor above the saved retention

    def test_the_job_applies_the_floor_even_if_a_value_was_saved_below_it(self):
        recent = self.old_event(40)
        save_rules(location_retention_days=10)  # bypasses validation on purpose
        self.assertEqual(retention.run()['coordinatesErased'], 0)
        recent.refresh_from_db()
        self.assertEqual(recent.latitude, 17.4)

    def test_database_still_refuses_every_other_change_to_evidence(self):
        event = self.old_event(200)
        for change in (
            lambda: AutoAttendanceEvent.objects.filter(pk=event.pk).update(event_type='CHECK_OUT'),
            lambda: AutoAttendanceEvent.objects.filter(pk=event.pk).update(latitude=1.0),
            lambda: AutoAttendanceEvent.objects.filter(pk=event.pk).update(latitude=None, validation_status='REJECTED'),
            lambda: AutoAttendanceEvent.objects.filter(pk=event.pk).delete(),
        ):
            with self.assertRaises(DatabaseError), transaction.atomic():
                change()
        event.refresh_from_db()
        self.assertEqual((event.latitude, event.event_type), (17.4, 'CHECK_IN'))

    def test_old_rejected_records_are_deleted_and_recent_ones_kept(self):
        for age in (200, 5):
            row = AutoRejectedEvent.objects.create(employee=self.user, code='TOO_OLD', last_seen_at=timezone.now() - timedelta(days=age))
            AutoRejectedEvent.objects.filter(pk=row.pk).update(last_seen_at=timezone.now() - timedelta(days=age))
        save_rules(rejected_retention_days=120)
        self.assertEqual(retention.run()['rejectedDeleted'], 1)
        self.assertEqual(AutoRejectedEvent.objects.count(), 1)

    def test_summaries_and_authorizations_are_untouched(self):
        self.build_example()
        from apps.auto_attendance.models import AutoDailyAuthorization
        before = AutoDailyAuthorization.objects.count()
        self.old_event(200)
        save_rules(location_retention_days=120)
        retention.run()
        self.assertEqual(AutoDailyAuthorization.objects.count(), before)
        self.assertEqual(AutoAttendanceEvent.objects.filter(working_date=self.day).count(), 6)

    def test_preview_reports_without_erasing(self):
        self.old_event(200)
        save_rules(location_retention_days=120)
        data = retention.preview()
        self.assertEqual((data['coordinatesToErase'], data['minimumRetentionDays'], data['lastRunAt']), (1, 99, None))
        self.assertEqual(AutoAttendanceEvent.objects.filter(latitude__isnull=False).count(), 1)
        retention.run()
        self.assertEqual(retention.preview()['coordinatesToErase'], 0)
        self.assertIsNotNone(retention.preview()['lastRunAt'])


@CONFIGURED
class AdminRetentionApiTests(RulesCleanup, LiveAdminBase):
    def test_preview_endpoint_needs_manage_permission(self):
        self.assertEqual(self.root.get(BASE + 'admin/retention/').status_code, 200)
        self.assertEqual(self.plain.get(BASE + 'admin/retention/').status_code, 403)
