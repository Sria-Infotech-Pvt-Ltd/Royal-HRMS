"""Engine parity tests: evidence grading, flags, office versions, eligibility timeline and the ADMIN tier.

Reference: calculation_tests/functions/test/daily_attendance_calc.test.ts (``ref: <name>``) and corrections_engine.test.ts.
"""
from django.test import SimpleTestCase

from .engine_test_support import (
    AFTER_D1, AFTER_D2, D1, D2, at, calc, check_in as IN, check_out as OUT, day, initial_presence, make_event, ACTIVE_ALWAYS,
)
from .flags import KNOWN_FLAGS, classify_flag, verdict_after_time_correction
from .types import EligibilityTimeline, EligibilityTransition, OfficeVersionGeometry

JAN_2025_MS = ACTIVE_ALWAYS.transitions[0].effective_at_ms
UNDERMINING_FLAGS = ['CLOCK_AHEAD', 'UNVERIFIED_OFFICE_VERSION', 'STALE_OFFICE_VERSION', 'LOCATION_INCONSISTENT', 'LOW_ACCURACY',
                     'UNVERIFIED_EMPLOYEE_ELIGIBILITY', 'ELIGIBILITY_TRANSITION_NEARBY', 'LATE_UPLOAD_AFTER_DEVICE_REVOCATION']


def transitions(*pairs):
    return tuple(EligibilityTransition(ms, active) for ms, active in pairs)


class GradingTests(SimpleTestCase):
    def test_initial_presence_is_observed(self):
        """ref: 'initial presence is observed, not a verified arrival, and never confirmed attendance'"""
        s = day(calc([initial_presence(D1, '09:00'), OUT(D1, '12:00')], AFTER_D1))
        self.assertEqual(s.confirmed_presence_seconds, 0)
        self.assertEqual(s.observed_presence_seconds, 10_800)
        self.assertIsNone(s.first_check_in_ms)
        self.assertEqual(s.first_observed_presence_ms, at(D1, '09:00'))
        self.assertEqual(s.initial_presence_count, 1)
        self.assertEqual(s.status, 'COMPLETED_OBSERVED')
        self.assertEqual(s.latest_check_out_ms, at(D1, '12:00'))

    def test_boot_reconciliation_departure(self):
        """ref: 'a boot reconciliation departure ends an interval as observed, not confirmed'"""
        out = OUT(D1, '12:00', source='BOOT_RECONCILIATION', classification='RECONCILIATION')
        s = day(calc([IN(D1, '09:00'), out], AFTER_D1))
        self.assertEqual(s.confirmed_presence_seconds, 0)
        self.assertEqual(s.observed_presence_seconds, 10_800)
        self.assertIsNone(s.latest_check_out_ms)

    def test_flag_classification(self):
        """ref: 'flag classification: informational vs undermining vs unknown'"""
        self.assertEqual(classify_flag('LATE_DELIVERY'), 'INFORMATIONAL')
        for flag in UNDERMINING_FLAGS:
            self.assertEqual(classify_flag(flag), 'UNDERMINING', flag)
        self.assertEqual(classify_flag('SOMETHING_NEW'), 'UNDERMINING')
        self.assertEqual(len(KNOWN_FLAGS), 9)

    def test_late_delivery_is_informational(self):
        """ref: 'LATE_DELIVERY is informational: the event stays confirmed'"""
        s = day(calc([IN(D1, '09:00', validation_flags=['LATE_DELIVERY']), OUT(D1, '10:00', validation_flags=['LATE_DELIVERY'])], AFTER_D1))
        self.assertEqual(s.confirmed_presence_seconds, 3_600)
        self.assertEqual(s.flagged_event_count, 0)

    def test_every_undermining_flag(self):
        """ref: 'every undermining flag keeps the interval OUT of confirmed totals, is counted, and requires review'"""
        for flag in [*UNDERMINING_FLAGS, 'BRAND_NEW_FLAG']:
            s = day(calc([IN(D1, '09:00', validation_status='FLAGGED', validation_flags=[flag]), OUT(D1, '10:00')], AFTER_D1))
            self.assertEqual(s.confirmed_presence_seconds, 0, flag)
            self.assertEqual(s.unverified_presence_seconds, 3_600, flag)
            self.assertEqual(s.flagged_event_count, 1, flag)
            self.assertEqual(s.status, 'REVIEW_REQUIRED', flag)
            self.assertIsNone(s.first_check_in_ms, flag)

    def test_flagged_status_or_location_check_undermines(self):
        """ref: 'a FLAGGED status or an unreliable/inconsistent location check also undermines, even without a named flag'"""
        self.assertEqual(day(calc([IN(D1, '09:00', validation_status='FLAGGED'), OUT(D1, '10:00')], AFTER_D1)).confirmed_presence_seconds, 0)
        for check in ('INCONSISTENT', 'UNRELIABLE'):
            s = day(calc([IN(D1, '09:00', location_check=check), OUT(D1, '10:00')], AFTER_D1))
            self.assertEqual(s.confirmed_presence_seconds, 0, check)
        self.assertEqual(day(calc([IN(D1, '09:00', validation_status='MAYBE'), OUT(D1, '10:00')], AFTER_D1)).confirmed_presence_seconds, 0)

    def test_flagged_checkout_cannot_confirm(self):
        """ref: 'a flagged event is never silently bridged: a flagged check-out cannot confirm a verified check-in'"""
        out = OUT(D1, '10:00', validation_status='FLAGGED', validation_flags=['LOW_ACCURACY'])
        s = day(calc([IN(D1, '09:00'), out], AFTER_D1))
        self.assertEqual(s.confirmed_presence_seconds, 0)
        self.assertEqual(s.unverified_presence_seconds, 3_600)

    def test_unverified_ends_never_confirm_break(self):
        """ref: 'unverified ends never produce a confirmed break'"""
        flagged_in = IN(D1, '11:00', validation_status='FLAGGED', validation_flags=['STALE_OFFICE_VERSION'])
        s = day(calc([IN(D1, '09:00'), OUT(D1, '10:00'), flagged_in, OUT(D1, '12:00')], AFTER_D1))
        self.assertEqual(s.confirmed_break_seconds, 0)
        self.assertEqual(s.unconfirmed_outside_seconds, 3_600)

    def test_unknown_source_classification_never_verified(self):
        """ref: 'unknown combinations of source/classification are never verified'"""
        self.assertEqual(day(calc([IN(D1, '09:00', classification='TELEPORT'), OUT(D1, '10:00')], AFTER_D1)).confirmed_presence_seconds, 0)

    def test_task_13_revoked_device_late_upload(self):
        """ref: 'Task 13: late uploads from a revoked device are excluded from verified totals and send the day to review'"""
        late = dict(validation_status='FLAGGED', validation_flags=['LATE_UPLOAD_AFTER_DEVICE_REVOCATION'])
        s = day(calc([IN(D1, '09:00'), OUT(D1, '10:00'), IN(D1, '11:00', **late), OUT(D1, '13:00', **late)], AFTER_D1))
        self.assertEqual(s.confirmed_presence_seconds, 3_600)
        self.assertEqual(s.unverified_presence_seconds, 7_200)
        self.assertEqual(s.flagged_event_count, 2)
        self.assertEqual(s.status, 'REVIEW_REQUIRED')


class OfficeVersionTests(SimpleTestCase):
    def test_compatible_versions(self):
        """ref: 'stale and unverified office configurations: incompatible versions are never bridged, equal geometry is'"""
        def geometry(latitude):
            return OfficeVersionGeometry(latitude, 73.85, 150)

        def events():
            return [IN(D1, '09:00', office_config_version=1), OUT(D1, '10:00', office_config_version=2)]

        none = day(calc(events(), AFTER_D1))
        self.assertEqual(none.confirmed_presence_seconds, 0)
        self.assertEqual(none.unmatched_check_in_count + none.unmatched_check_out_count, 2)
        moved = day(calc(events(), AFTER_D1, office_versions={1: geometry(18.5), 2: geometry(18.6)}))
        self.assertEqual(moved.confirmed_presence_seconds, 0)
        same = day(calc(events(), AFTER_D1, office_versions={1: geometry(18.5), 2: geometry(18.5)}))
        self.assertEqual(same.confirmed_presence_seconds, 3_600)


class EligibilityTests(SimpleTestCase):
    def test_no_timeline_nothing_confirmed(self):
        """ref: 'without an eligibility timeline nothing is ever confirmed (eligibility is never fabricated)'"""
        events = [IN(D1, '09:00'), OUT(D1, '11:00'), IN(D1, '12:00'), OUT(D1, '13:00')]
        for eligibility in (None, EligibilityTimeline('BASELINE', ())):
            result = calc(events, AFTER_D1, eligibility=eligibility)
            s = day(result)
            self.assertEqual((s.confirmed_presence_seconds, s.confirmed_break_seconds, s.unverified_presence_seconds), (0, 0, 10_800))
            self.assertEqual(s.status, 'REVIEW_REQUIRED')
            self.assertFalse(result.diagnostics.eligibility_timeline_valid)

    def test_baseline_before_history_is_unverified(self):
        """ref: 'events accepted BEFORE verified history began (BASELINE) are unverified: ACCEPTED does not imply verified eligibility'"""
        baseline = EligibilityTimeline('BASELINE', transitions((at(D2, '00:00'), True)))
        s = day(calc([IN(D1, '09:00'), OUT(D1, '10:00')], AFTER_D2, eligibility=baseline))
        self.assertEqual((s.confirmed_presence_seconds, s.unverified_presence_seconds, s.eligibility_unverified_event_count), (0, 3_600, 2))
        self.assertIn('ELIGIBILITY_UNVERIFIED', s.review_reasons)

    def test_provisioned_before_creation_is_ineligible(self):
        """ref: 'a PROVISIONED employee before account creation is ineligible (not unknown)'"""
        created = EligibilityTimeline('PROVISIONED', transitions((at(D1, '12:00'), True)))
        s = day(calc([IN(D1, '09:00'), OUT(D1, '10:00')], AFTER_D1, eligibility=created))
        self.assertEqual((s.confirmed_presence_seconds, s.ineligible_event_count), (0, 2))

    def test_known_inactive_period(self):
        """ref: 'known inactive period: events there are known-ineligible and contribute nothing'"""
        timeline = EligibilityTimeline('PROVISIONED', transitions((JAN_2025_MS, True), (at(D1, '08:00'), False), (at(D1, '20:00'), True)))
        result = calc([IN(D1, '09:00'), OUT(D1, '11:00')], AFTER_D1, eligibility=timeline)
        s = day(result)
        self.assertEqual((s.confirmed_presence_seconds, s.ineligible_event_count), (0, 2))
        self.assertEqual(len(result.diagnostics.ineligible_event_ids), 2)
        self.assertEqual(s.status, 'REVIEW_REQUIRED')
        self.assertIn('KNOWN_INELIGIBLE_EVENTS', s.review_reasons)

    def test_near_transition_flag_kept_unverified(self):
        """ref: 'an event ingestion flagged as NEAR a transition is kept as unverified, never dropped as known-ineligible'"""
        created = EligibilityTimeline('PROVISIONED', transitions((at(D1, '12:00'), True)))
        near = IN(D1, '11:59', validation_status='FLAGGED', validation_flags=['ELIGIBILITY_TRANSITION_NEARBY'])
        result = calc([near, OUT(D1, '13:00')], AFTER_D1, eligibility=created)
        s = day(result)
        self.assertEqual(len(result.diagnostics.ineligible_event_ids), 0)
        self.assertEqual((s.ineligible_event_count, s.eligibility_unverified_event_count, s.confirmed_presence_seconds), (0, 1, 0))
        self.assertIn('ELIGIBILITY_UNVERIFIED', s.review_reasons)
        self.assertNotIn('KNOWN_INELIGIBLE_EVENTS', s.review_reasons)
        plain = calc([IN(D1, '11:59'), OUT(D1, '13:00')], AFTER_D1, eligibility=created)
        self.assertEqual(day(plain).ineligible_event_count, 1)

    def test_transition_during_presence(self):
        """ref: 'eligibility transition during presence: known-inactive time is not counted and no check-out is invented'"""
        timeline = EligibilityTimeline('PROVISIONED', transitions((JAN_2025_MS, True), (at(D1, '12:00'), False), (at(D1, '18:00'), True)))
        open_day = day(calc([IN(D1, '10:00'), OUT(D1, '13:00')], at(D1, '19:00'), eligibility=timeline))
        self.assertEqual(open_day.confirmed_presence_seconds, 0)
        self.assertIsNone(open_day.latest_check_out_ms)
        self.assertEqual(open_day.open_presence.elapsed_seconds_in_date, 2 * 3600)
        self.assertEqual(open_day.open_presence.ends_at_eligibility_ms, at(D1, '12:00'))
        self.assertEqual(open_day.presence.state, 'UNKNOWN')
        spanning = day(calc([IN(D1, '10:00'), OUT(D1, '19:00')], AFTER_D1, eligibility=timeline))
        self.assertEqual(spanning.confirmed_presence_seconds, 2 * 3600)
        self.assertEqual(spanning.ineligible_presence_seconds, 6 * 3600)
        self.assertEqual(spanning.unverified_presence_seconds, 3600)
        self.assertEqual(spanning.eligibility_gap_count, 1)
        self.assertIn('ELIGIBILITY_GAP', spanning.review_reasons)

    def test_break_straddling_eligibility_change(self):
        """ref: 'a break straddling an eligibility change is never confirmed'"""
        timeline = EligibilityTimeline('PROVISIONED', transitions((JAN_2025_MS, True), (at(D1, '10:30'), False), (at(D1, '10:45'), True)))
        s = day(calc([IN(D1, '09:00'), OUT(D1, '10:00'), IN(D1, '11:00'), OUT(D1, '12:00')], AFTER_D1, eligibility=timeline))
        self.assertEqual(s.confirmed_break_seconds, 0)
        self.assertGreater(s.unconfirmed_outside_seconds, 0)

    def test_exact_transition_boundaries(self):
        """ref: 'detection before, at and after an eligibility transition (exact boundaries, inclusive effective time)'"""
        cut = at(D1, '12:00')
        timeline = EligibilityTimeline('PROVISIONED', transitions((JAN_2025_MS, True), (cut, False)))

        def ineligible(ms):
            return len(calc([make_event('CHECK_IN', ms)], AFTER_D1, eligibility=timeline).diagnostics.ineligible_event_ids)

        self.assertEqual((ineligible(cut - 1), ineligible(cut), ineligible(cut + 1)), (0, 1, 1))

    def test_unconfirmed_outside_obeys_window(self):
        """ref: 'unconfirmed outside (eligibility gap) obeys the same window rule'"""
        e1, e0 = '2026-12-08', '2026-12-04'
        timeline = EligibilityTimeline('PROVISIONED', transitions(
            (JAN_2025_MS, True), (at(e1, '13:00') - 30 * 60_000, False), (at(e1, '13:00') - 20 * 60_000, True)))
        events = [OUT(e0, '17:00'), IN(e1, '09:00'), OUT(e1, '12:00'), IN(e1, '14:00'), OUT(e1, '17:00')]
        s = day(calc(events, at('2026-12-09', '12:00'), dates=[e1], eligibility=timeline), e1)
        self.assertEqual(s.confirmed_break_seconds, 0)
        self.assertEqual(s.unconfirmed_outside_seconds, 2 * 3600)

    def test_malformed_timeline_is_absent(self):
        """new (AIRA adaptation): non-finite / non-boolean transitions invalidate the timeline (treated as absent)."""
        bad = EligibilityTimeline('PROVISIONED', (EligibilityTransition(float('nan'), True),))
        result = calc([IN(D1, '09:00'), OUT(D1, '10:00')], AFTER_D1, eligibility=bad)
        self.assertFalse(result.diagnostics.eligibility_timeline_valid)
        self.assertTrue(result.diagnostics.eligibility_timeline_provided)
        self.assertEqual(day(result).confirmed_presence_seconds, 0)


class AdminTierTests(SimpleTestCase):
    """Engine-level port of the ADMIN tier cases of corrections_engine.test.ts: admin events are supplied directly (admin_origin)."""

    def test_admin_added_checkout_closes_interval(self):
        """ref: corrections_engine.test.ts 'admin-added check-out closes an open interval as ADMIN presence and never adds verified presence'"""
        result = calc([IN(D1, '09:00'), OUT(D1, '17:00', admin_origin='ADDED')], AFTER_D1)
        s = day(result)
        self.assertEqual(s.confirmed_presence_seconds, 0)
        self.assertEqual(s.admin_corrected_presence_seconds, 8 * 3600)
        self.assertEqual(s.unverified_presence_seconds, 0)
        self.assertEqual(s.first_check_in_ms, at(D1, '09:00'))
        self.assertIsNone(s.latest_check_out_ms)
        self.assertEqual(s.verified_check_out_count, 0)
        self.assertEqual(result.intervals[0].tier, 'ADMIN')
        self.assertNotIn('UNVERIFIED_PRESENCE', s.review_reasons)

    def test_admin_break_is_eligible_break(self):
        """ref: corrections_engine.test.ts 'admin break time is eligible break time, reported separately'"""
        events = [IN(D1, '09:00'), OUT(D1, '11:00'), IN(D1, '11:30', admin_origin='ADDED'), OUT(D1, '17:00')]
        s = day(calc(events, AFTER_D1))
        self.assertEqual(s.confirmed_break_seconds, 1800)
        self.assertEqual(s.admin_corrected_break_seconds, 1800)
        self.assertEqual(s.admin_corrected_presence_seconds, int(5.5 * 3600))
        self.assertEqual(s.confirmed_presence_seconds, 2 * 3600)

    def test_admin_cross_midnight(self):
        """ref: corrections_engine.test.ts 'cross-midnight correction: both dates carry the ADMIN presence'"""
        result = calc([IN(D1, '22:00'), OUT(D2, '02:00', admin_origin='ADDED')], AFTER_D2, dates=[D1, D2])
        self.assertEqual(day(result, D1).admin_corrected_presence_seconds, 2 * 3600)
        self.assertEqual(day(result, D2).admin_corrected_presence_seconds, 2 * 3600)
        self.assertTrue(day(result, D2).carried_over_presence)

    def test_admin_event_in_inactive_period(self):
        """ref: corrections_engine.test.ts 'admin events inside a known inactive period never count'"""
        timeline = EligibilityTimeline('PROVISIONED', transitions((JAN_2025_MS, True), (at(D1, '12:00'), False)))
        s = day(calc([IN(D1, '09:00'), OUT(D1, '14:00', admin_origin='ADDED')], AFTER_D1, eligibility=timeline))
        self.assertEqual(s.ineligible_event_count, 1)
        self.assertEqual(s.admin_corrected_presence_seconds or 0, 0)

    def test_no_admin_fields_without_admin_events(self):
        """ref: corrections_engine.test.ts 'no corrections: output ... carries no correction fields' (summary has no admin fields)"""
        s = day(calc([IN(D1, '09:00'), OUT(D1, '17:00')], AFTER_D1))
        self.assertIsNone(s.admin_corrected_presence_seconds)
        self.assertIsNone(s.admin_corrected_break_seconds)
        self.assertEqual(s.confirmed_presence_seconds, 8 * 3600)

    def test_time_corrected_keeps_device_verdict_and_never_upgrades(self):
        """new (AIRA adaptation): TIME_CORRECTED stays tier ADMIN and a flagged one is counted as flagged."""
        corrected = OUT(D1, '17:00', admin_origin='TIME_CORRECTED', validation_status='FLAGGED', validation_flags=['LOW_ACCURACY'])
        s = day(calc([IN(D1, '09:00'), corrected], AFTER_D1))
        self.assertEqual(s.confirmed_presence_seconds, 0)
        self.assertEqual(s.admin_corrected_presence_seconds, 8 * 3600)
        self.assertEqual(s.flagged_event_count, 1)


class VerdictAfterTimeCorrectionTests(SimpleTestCase):
    """new (AIRA adaptation): no reference test file asserts these; expectations follow the reference source flags.ts."""

    def test_timestamp_flags_dropped_and_accepted_again(self):
        verdict = verdict_after_time_correction('FLAGGED', ['CLOCK_AHEAD', 'LATE_DELIVERY'])
        self.assertEqual(verdict, {'validation_status': 'ACCEPTED', 'validation_flags': ['LATE_DELIVERY']})

    def test_other_flags_remain_flagged(self):
        verdict = verdict_after_time_correction('FLAGGED', ['CLOCK_AHEAD', 'LOW_ACCURACY'])
        self.assertEqual(verdict, {'validation_status': 'FLAGGED', 'validation_flags': ['LOW_ACCURACY']})

    def test_nothing_dropped_leaves_status_untouched(self):
        verdict = verdict_after_time_correction('FLAGGED', [])
        self.assertEqual(verdict, {'validation_status': 'FLAGGED', 'validation_flags': []})
        self.assertEqual(verdict_after_time_correction('MAYBE', ['CLOCK_AHEAD'])['validation_status'], 'MAYBE')
