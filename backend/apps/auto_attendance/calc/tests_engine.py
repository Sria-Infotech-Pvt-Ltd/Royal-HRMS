"""Engine parity tests: acceptance cases, structure, ordering, duplicates, ambiguity, as-of.

Reference file for every ported case: calculation_tests/functions/test/daily_attendance_calc.test.ts (cited as ``ref: <test name>``).
"""
from django.test import SimpleTestCase

from .engine import calculate_daily_attendance
from .engine_test_support import (
    AFTER_D1, D1, D2, EMP, TZ, at, calc, check_in as IN, check_out as OUT, copy_of, day, make_event,
)
from .types import CALCULATION_VERSION, CalculationInput, CalculationInputError


class AcceptanceCaseTests(SimpleTestCase):
    def test_case_a_four_visits(self):
        """ref: 'case A: four visits - presence 27 000 s, breaks 5 400 s, 4 check-ins and 4 check-outs'"""
        events = [IN(D1, '09:00'), OUT(D1, '11:00'), IN(D1, '11:20'), OUT(D1, '13:00'), IN(D1, '14:00'), OUT(D1, '16:00'),
                  IN(D1, '16:10'), OUT(D1, '18:00')]
        s = day(calc(events, AFTER_D1))
        self.assertEqual(s.first_check_in_ms, at(D1, '09:00'))
        self.assertEqual(s.latest_check_out_ms, at(D1, '18:00'))
        self.assertEqual(s.confirmed_presence_seconds, 27_000)
        self.assertEqual(s.confirmed_break_seconds, 5_400)
        self.assertEqual((s.check_in_count, s.check_out_count), (4, 4))
        self.assertEqual(s.status, 'COMPLETED_OBSERVED')
        self.assertTrue(s.day_closed)
        self.assertIsNone(s.open_presence)
        self.assertEqual(s.compat.status, 'OPEN')
        self.assertEqual(s.pre_verification_observed_seconds, 0, 'adaptation off: no pre-verification time')
        self.assertIsNone(s.first_verified_in_ms)

    def test_case_b_open_presence(self):
        """ref: 'case B: open presence is reported separately and never added to confirmed presence'"""
        s = day(calc([IN(D1, '09:00'), OUT(D1, '12:00'), IN(D1, '13:00')], at(D1, '15:00')))
        self.assertEqual(s.confirmed_presence_seconds, 10_800)
        self.assertEqual(s.confirmed_break_seconds, 3_600)
        self.assertEqual(s.open_presence.since_ms, at(D1, '13:00'))
        self.assertEqual(s.open_presence.elapsed_seconds_in_date, 7_200)
        self.assertEqual(s.presence.state, 'INSIDE')
        self.assertEqual(s.status, 'PROVISIONAL')
        self.assertFalse(s.day_closed)

    def test_case_c_repeated_check_in(self):
        """ref: 'case C: a repeated check-in is reported and the earlier entry is NOT bridged (conservative policy)'"""
        result = calc([IN(D1, '09:00'), IN(D1, '09:05'), OUT(D1, '18:00')], AFTER_D1)
        s = day(result)
        self.assertEqual(s.confirmed_presence_seconds, 32_100)
        self.assertEqual((s.repeated_check_in_count, s.unmatched_check_in_count), (1, 1))
        self.assertEqual(s.first_check_in_ms, at(D1, '09:00'))
        self.assertEqual(s.status, 'REVIEW_REQUIRED')
        self.assertIn('REPEATED_TRANSITIONS', s.review_reasons)
        self.assertEqual(len([i for i in result.intervals if i.kind == 'PRESENCE']), 1)

    def test_case_d_overnight(self):
        """ref: 'case D: overnight presence is allocated to both local dates with no synthetic midnight events'"""
        result = calc([IN(D1, '23:00'), OUT(D2, '02:00')], at('2026-03-12', '12:00'), dates=[D1, D2])
        a, b = day(result, D1), day(result, D2)
        self.assertEqual(a.confirmed_presence_seconds, 3_600)
        self.assertEqual(b.confirmed_presence_seconds, 7_200)
        self.assertEqual(b.carried_over_confirmed_seconds, 7_200)
        self.assertTrue(b.carried_over_presence)
        self.assertIsNone(b.first_check_in_ms)
        self.assertEqual(b.check_in_count, 0)
        self.assertEqual(b.latest_check_out_ms, at(D2, '02:00'))
        self.assertEqual((a.check_in_count, a.check_out_count, b.check_out_count), (1, 0, 1))
        self.assertEqual(len(result.intervals), 1)

    def test_case_e_no_events(self):
        """ref: 'case E: no events is "no recorded attendance" with UNKNOWN presence, never absence'"""
        s = day(calc([], AFTER_D1))
        self.assertEqual(s.status, 'NO_RECORDED_EVENTS')
        self.assertEqual((s.presence.state, s.presence.basis), ('UNKNOWN', 'NONE'))
        self.assertEqual((s.confirmed_presence_seconds, s.confirmed_break_seconds, s.check_in_count, s.check_out_count), (0, 0, 0, 0))
        self.assertIsNone(s.first_check_in_ms)
        self.assertNotIn('absent', repr(s).lower())


class StructureTests(SimpleTestCase):
    def test_summary_identity(self):
        """ref: 'summary identity, version, as-of and day length'"""
        s = day(calc([IN(D1, '09:00'), OUT(D1, '10:00')], AFTER_D1))
        self.assertEqual((s.employee_uid, s.office_id, s.date, s.timezone, s.calculation_version, s.calculation_as_of_ms),
                         (EMP, 'main', D1, TZ, CALCULATION_VERSION, AFTER_D1))
        self.assertEqual(CALCULATION_VERSION, 2)
        self.assertEqual(s.day_length_seconds, 86_400)
        self.assertEqual(s.day_start_ms, at(D1, '00:00'))

    def test_input_errors(self):
        """ref: 'input errors are explicit: invalid as-of, dates, timezone and scope'"""
        base = dict(employee_uid=EMP, office_id='main', timezone=TZ, dates=[D1], calculation_as_of_ms=AFTER_D1, events=[])

        def code(**over):
            try:
                calculate_daily_attendance(CalculationInput(**{**base, **over}))
            except CalculationInputError as error:
                return error.code
            return 'none'

        self.assertEqual(code(calculation_as_of_ms=0), 'INVALID_AS_OF')
        self.assertEqual(code(calculation_as_of_ms=1.5), 'INVALID_AS_OF')
        self.assertEqual(code(dates=[]), 'INVALID_DATES')
        self.assertEqual(code(dates=['2026-02-30']), 'INVALID_DATES')
        self.assertEqual(code(dates=[D1, D1]), 'INVALID_DATES')
        self.assertEqual(code(timezone='Mars/Phobos'), 'INVALID_TIMEZONE')
        self.assertEqual(code(employee_uid=''), 'INVALID_SCOPE')
        self.assertEqual(code(), 'none')

    def test_open_outside(self):
        """ref: 'open outside: time after the latest departure without an arrival is reported, never a break'"""
        s = day(calc([IN(D1, '09:00'), OUT(D1, '12:00')], at(D1, '15:00')))
        self.assertEqual(s.confirmed_presence_seconds, 10_800)
        self.assertEqual(s.confirmed_break_seconds, 0)
        self.assertEqual(s.open_outside.elapsed_seconds_in_date, 10_800)
        self.assertEqual(s.presence.state, 'OUTSIDE')

    def test_missing_check_out(self):
        """ref: 'missing check-out: the open interval is never closed or counted as completed'"""
        s = day(calc([IN(D1, '09:00')], AFTER_D1))
        self.assertEqual(s.confirmed_presence_seconds, 0)
        self.assertIsNotNone(s.open_presence)
        self.assertIsNone(s.latest_check_out_ms)
        self.assertEqual(s.status, 'PROVISIONAL')

    def test_missing_check_in(self):
        """ref: 'missing check-in: an orphan check-out is unmatched, counts nothing and starts no break'"""
        s = day(calc([OUT(D1, '12:00'), IN(D1, '13:00'), OUT(D1, '14:00')], AFTER_D1))
        self.assertEqual(s.unmatched_check_out_count, 1)
        self.assertEqual(s.confirmed_presence_seconds, 3_600)
        self.assertEqual(s.confirmed_break_seconds, 0)
        self.assertEqual(s.status, 'INCOMPLETE')
        self.assertEqual(s.compat.status, 'INCOMPLETE')

    def test_repeated_check_out(self):
        """ref: 'repeated check-out: the second is unmatched and no break is counted across the ambiguity'"""
        s = day(calc([IN(D1, '09:00'), OUT(D1, '10:00'), OUT(D1, '10:30'), IN(D1, '11:00'), OUT(D1, '12:00')], AFTER_D1))
        self.assertEqual(s.repeated_check_out_count, 1)
        self.assertEqual(s.unmatched_check_out_count, 1)
        self.assertEqual(s.confirmed_presence_seconds, 7_200)
        self.assertEqual(s.confirmed_break_seconds, 0)
        self.assertEqual(s.status, 'REVIEW_REQUIRED')

    def test_multiple_breaks(self):
        """ref: 'multiple breaks are summed and only outside time between a departure and the NEXT arrival counts'"""
        s = day(calc([IN(D1, '08:00'), OUT(D1, '10:00'), IN(D1, '10:30'), OUT(D1, '12:00'), IN(D1, '12:45'), OUT(D1, '17:00')], AFTER_D1))
        self.assertEqual(s.confirmed_break_seconds, 30 * 60 + 45 * 60)
        self.assertEqual(s.confirmed_presence_seconds, (2 * 60 + 90 + 255) * 60)

    def test_negative_durations_impossible(self):
        """ref: 'negative durations are impossible: a check-out before its check-in is unmatched, never subtracted'"""
        s = day(calc([OUT(D1, '09:00'), IN(D1, '10:00')], AFTER_D1))
        self.assertEqual(s.confirmed_presence_seconds, 0)
        self.assertGreaterEqual(s.confirmed_break_seconds, 0)


class OrderingDuplicateTests(SimpleTestCase):
    def test_unordered_input_and_no_mutation(self):
        """ref: 'unordered input gives the identical result; the input is not mutated'"""
        events = [IN(D1, '09:00'), OUT(D1, '11:00'), IN(D1, '11:20'), OUT(D1, '13:00')]
        snapshot = list(events)
        first = calc(events, AFTER_D1)
        self.assertEqual(first, calc(list(reversed(events)), AFTER_D1))
        self.assertEqual(first, calc([events[2], events[0], events[3], events[1]], AFTER_D1))
        self.assertEqual(events, snapshot)

    def test_identical_duplicates_counted_once(self):
        """ref: 'identical duplicate UUIDs are counted once; totals do not change'"""
        e = [IN(D1, '09:00'), OUT(D1, '11:00')]
        once = calc(e, AFTER_D1)
        twice = calc([*e, copy_of(e[0]), copy_of(e[1]), copy_of(e[1])], AFTER_D1)
        self.assertEqual(day(twice).confirmed_presence_seconds, day(once).confirmed_presence_seconds)
        self.assertEqual((day(twice).check_in_count, day(twice).check_out_count), (1, 1))
        self.assertEqual(day(twice).duplicate_event_count, 3)
        self.assertEqual(len(twice.diagnostics.duplicate_event_ids), 2)

    def test_conflicting_content_excluded(self):
        """ref: 'conflicting content for one UUID excludes every copy and requires review'"""
        a = IN(D1, '09:00')
        conflicting = copy_of(a, detected_at_ms=at(D1, '09:30'))
        result = calc([a, conflicting, OUT(D1, '11:00')], AFTER_D1)
        s = day(result)
        self.assertEqual(result.diagnostics.conflicting_event_ids, [a.id])
        self.assertEqual(s.confirmed_presence_seconds, 0)
        self.assertEqual(s.unmatched_check_out_count, 1)
        self.assertEqual(s.conflicting_event_count, 2)
        self.assertEqual(s.status, 'REVIEW_REQUIRED')
        self.assertIn('CONFLICTING_EVENT_CONTENT', s.review_reasons)

    def test_equal_timestamp_ambiguity(self):
        """ref: 'equal timestamps with opposite types are ambiguous: not paired, not guessed, and they block pairing through them'"""
        a1, a2 = IN(D1, '12:00'), OUT(D1, '12:00')
        result = calc([IN(D1, '09:00'), OUT(D1, '10:00'), a1, a2, IN(D1, '13:00'), OUT(D1, '14:00')], AFTER_D1)
        s = day(result)
        self.assertEqual(s.ambiguous_event_count, 2)
        self.assertEqual(result.diagnostics.ambiguous_event_ids, sorted([a1.id, a2.id]))
        self.assertEqual(s.confirmed_presence_seconds, 3_600 + 3_600)
        self.assertEqual(s.confirmed_break_seconds, 0)
        self.assertIn('AMBIGUOUS_TIMESTAMPS', s.review_reasons)

    def test_equal_timestamp_same_type(self):
        """ref: 'equal timestamps of the same type are repeated transitions with a deterministic representative'"""
        a = IN(D1, '09:00', id='00000000-0000-4000-8000-0000000000aa')
        b = IN(D1, '09:00', id='00000000-0000-4000-8000-0000000000bb')
        o = OUT(D1, '10:00')
        x, y = calc([a, b, o], AFTER_D1), calc([b, o, a], AFTER_D1)
        self.assertEqual(x, y)
        self.assertEqual(day(x).confirmed_presence_seconds, 3_600)
        self.assertEqual(day(x).repeated_check_in_count, 1)

    def test_future_and_not_yet_received(self):
        """ref: 'future events (after calculationAsOf) are excluded and flagged; delayed delivery is honoured as-of'"""
        late = IN(D1, '09:00', received_at_ms=at(D2, '08:00'))
        out = OUT(D1, '11:00')
        future = IN(D1, '16:00')
        early = calc([late, out, future], at(D1, '12:00'))
        self.assertEqual(early.diagnostics.not_yet_received_event_ids, [late.id])
        self.assertEqual(early.diagnostics.future_event_ids, [future.id])
        self.assertEqual(day(early).confirmed_presence_seconds, 0)
        self.assertEqual(day(early).future_event_count, 1)
        self.assertIn('FUTURE_EVENTS', day(early).review_reasons)
        self.assertEqual(day(calc([late, out], AFTER_D1)).confirmed_presence_seconds, 7_200)

    def test_invalid_and_foreign_events(self):
        """ref: 'invalid events are excluded without throwing; foreign employee/office events are ignored'"""
        bad = [
            IN(D1, '09:00', detected_at_ms=-5), IN(D1, '09:00', detected_at_ms=float('nan')), IN(D1, '09:00', detected_at_ms=1.5),
            IN(D1, '09:00', type='CHECK_SIDEWAYS'), IN(D1, '09:00', office_config_version=0), IN(D1, '09:00', id=''),
        ]
        foreign = [IN(D1, '09:00', employee_uid='emp-2'), IN(D1, '09:00', office_id='branch')]
        result = calc([*bad, *foreign, IN(D1, '10:00'), OUT(D1, '11:00')], AFTER_D1)
        self.assertEqual(len(result.diagnostics.invalid_event_ids), 6)
        self.assertEqual(result.diagnostics.foreign_event_count, 2)
        self.assertEqual(day(result).confirmed_presence_seconds, 3_600)

    def test_employee_and_office_isolation(self):
        """ref: 'employee and office isolation: another employee or office never changes this result'"""
        mine = [IN(D1, '09:00'), OUT(D1, '11:00')]
        noise = [IN(D1, '09:30', employee_uid='emp-2'), OUT(D1, '09:40', employee_uid='emp-2'),
                 IN(D1, '09:10', office_id='branch'), OUT(D1, '09:20', office_id='branch')]
        self.assertEqual(calc([*mine, *noise], AFTER_D1).summaries, calc(mine, AFTER_D1).summaries)

    def test_non_event_object_is_invalid(self):
        """new (AIRA adaptation): a non-event object in the list is reported as '#<index>' instead of raising."""
        result = calc([IN(D1, '09:00'), 'garbage', OUT(D1, '10:00')], AFTER_D1)  # type: ignore[list-item]
        self.assertEqual(result.diagnostics.invalid_event_ids, ['#1'])
        self.assertEqual(day(result).confirmed_presence_seconds, 3_600)

    def test_deterministic_recalculation(self):
        """ref: 'recalculating the same input is identical (deterministic)'"""
        events = [IN(D1, '09:00'), OUT(D1, '11:00'), IN(D1, '12:00')]
        self.assertEqual(calc(events, AFTER_D1), calc(events, AFTER_D1))

    def test_make_event_helper_defaults(self):
        """new (AIRA adaptation): helper sanity, events are unique and verified boundary events."""
        first, second = make_event('CHECK_IN', 1), make_event('CHECK_IN', 1)
        self.assertNotEqual(first.id, second.id)
