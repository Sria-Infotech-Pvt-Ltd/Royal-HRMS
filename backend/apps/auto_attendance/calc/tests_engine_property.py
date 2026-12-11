"""Engine parity tests: seeded property checks (ref: daily_attendance_calc.test.ts, 'property: ...' and 'large collections')."""
import random
import time
from dataclasses import replace

from django.test import SimpleTestCase

from .engine_test_support import D1, D2, at, calc, copy_of, day, make_event
from .types import EligibilityTimeline, EligibilityTransition

def scenario(seed):
    """A seeded scenario like the reference ``randomScenario`` (same PRNG; only the shuffle differs)."""
    state = [seed & 0xFFFFFFFF]

    def rnd():
        state[0] = (state[0] * 1664525 + 1013904223) & 0xFFFFFFFF
        return state[0] / 2 ** 32

    base = at('2026-03-09', '00:00')
    flags = ['LATE_DELIVERY', 'CLOCK_AHEAD', 'STALE_OFFICE_VERSION', 'LOW_ACCURACY', 'UNVERIFIED_EMPLOYEE_ELIGIBILITY']
    events = []
    for _ in range(int(rnd() * 24)):
        t = base + int(rnd() * 3 * 86_400_000)
        flagged = rnd() < 0.2
        kind = 'CHECK_IN' if rnd() < 0.5 else 'CHECK_OUT'
        ms = t // 60_000 * 60_000 if rnd() < 0.15 else t
        initial = rnd() < 0.15
        events.append(make_event(
            kind, ms, source='INITIAL_LOCATION_CHECK' if initial else 'GEOFENCE_TRANSITION',
            classification='INITIAL_PRESENCE' if rnd() < 0.15 else 'BOUNDARY_TRANSITION',
            validation_status='FLAGGED' if flagged else 'ACCEPTED',
            validation_flags=[flags[int(rnd() * len(flags))]] if flagged else [], office_config_version=2 if rnd() < 0.2 else 1))
    items = [EligibilityTransition(base - 86_400_000, True)]
    active = True
    for _ in range(int(rnd() * 4)):
        active = not active
        items.append(EligibilityTransition(base + int(rnd() * 3 * 86_400_000), active))
    return events, tuple(items), base + int((1 + rnd() * 3) * 86_400_000)


DATES = ['2026-03-09', '2026-03-10', '2026-03-11', '2026-03-12']


class PropertyTests(SimpleTestCase):
    def test_durations_non_negative_and_bounded(self):
        """ref: 'property: durations are non-negative, intervals never overlap, and a day never exceeds its own length'"""
        for seed in range(1, 301):
            events, items, as_of = scenario(seed)
            result = calc(events, as_of, dates=DATES, eligibility=EligibilityTimeline('PROVISIONED', items))
            ordered = sorted(result.intervals, key=lambda i: i.start_ms)
            for index, interval in enumerate(ordered):
                self.assertGreater(interval.end_ms, interval.start_ms, f'seed {seed}')
                if index:
                    self.assertGreaterEqual(interval.start_ms, ordered[index - 1].end_ms, f'seed {seed}: overlap')
                self.assertLessEqual(interval.end_ms, as_of, f'seed {seed}')
            for s in result.summaries:
                parts = [s.confirmed_presence_seconds, s.observed_presence_seconds, s.unverified_presence_seconds,
                         s.ineligible_presence_seconds, s.confirmed_break_seconds, s.unconfirmed_outside_seconds]
                self.assertTrue(all(p >= 0 for p in parts), f'seed {seed}')
                self.assertLessEqual(sum(parts), s.day_length_seconds, f'seed {seed} {s.date}')
                self.assertLessEqual(s.carried_over_confirmed_seconds, s.confirmed_presence_seconds)
                if s.open_presence:
                    self.assertTrue(0 <= s.open_presence.elapsed_seconds_in_date <= s.day_length_seconds)
                self.assertFalse(s.status == 'NO_RECORDED_EVENTS' and s.confirmed_presence_seconds > 0)

    def test_input_order_and_retries(self):
        """ref: 'property: input order never changes the result; identical retries never change totals'"""
        for seed in range(1, 151):
            events, items, as_of = scenario(seed)
            options = dict(dates=DATES, eligibility=EligibilityTimeline('PROVISIONED', items))
            base = calc(events, as_of, **options)
            shuffled = list(events)
            random.Random(seed * 7919).shuffle(shuffled)
            self.assertEqual(calc(shuffled, as_of, **options), base, f'seed {seed}')
            retried = calc([*events, *[copy_of(e) for i, e in enumerate(events) if i % 3 == 0]], as_of, **options)
            strip = lambda r: [copy_of_summary(s) for s in r.summaries]  # noqa: E731
            self.assertEqual(strip(retried), strip(base), f'seed {seed}')

    def test_unknown_eligibility_never_confirmed(self):
        """ref: 'property: unknown eligibility can never silently become confirmed presence or a confirmed break'"""
        for seed in range(1, 151):
            events, _items, as_of = scenario(seed)
            baseline = EligibilityTimeline('BASELINE', (EligibilityTransition(as_of + 86_400_000, True),))
            for eligibility in (None, baseline):
                for s in calc(events, as_of, dates=DATES, eligibility=eligibility).summaries:
                    self.assertEqual((s.confirmed_presence_seconds, s.confirmed_break_seconds), (0, 0), f'seed {seed}')
                    self.assertIsNone(s.first_check_in_ms, f'seed {seed}')

    def test_flagged_events_never_contribute(self):
        """ref: 'property: a flagged event never contributes to confirmed totals'"""
        for seed in range(1, 151):
            events, items, as_of = scenario(seed)
            flagged = [copy_of(e, validation_status='FLAGGED', validation_flags=['LOCATION_INCONSISTENT']) for e in events]
            for s in calc(flagged, as_of, dates=DATES, eligibility=EligibilityTimeline('PROVISIONED', items)).summaries:
                self.assertEqual((s.confirmed_presence_seconds, s.confirmed_break_seconds, s.observed_presence_seconds), (0, 0, 0))

    def test_large_collection(self):
        """ref: 'large collections: 20 000 events calculate deterministically and quickly'"""
        base = at(D1, '00:00')
        events = []
        for i in range(10_000):
            events.append(make_event('CHECK_IN', base + i * 8_000))
            events.append(make_event('CHECK_OUT', base + i * 8_000 + 4_000))
        as_of = base + 100 * 86_400_000
        started = time.monotonic()
        result = calc(events, as_of, dates=[D1, D2])
        self.assertLess(time.monotonic() - started, 30, 'completes in a bounded time')
        self.assertEqual(len([i for i in result.intervals if i.kind == 'PRESENCE']), 10_000)
        self.assertEqual(day(result, D1).confirmed_presence_seconds + day(result, D2).confirmed_presence_seconds, 40_000)
        self.assertEqual(result, calc(list(reversed(events)), as_of, dates=[D1, D2]))


def copy_of_summary(summary):
    """The summary with the duplicate counter neutralised (retries legitimately change only that counter)."""
    return replace(summary, duplicate_event_count=0)
