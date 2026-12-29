"""Pure rules for Smart Geo attendance history: totals, status and the summary block. No database, no clock.

Everything here reads ONE engine day summary (as a dict: either `dataclasses.asdict` of a fresh calculation or the stored
`AutoDailySummary.result` JSON, which have the same keys) plus that date's accepted events in time order. The day endpoint and the
month endpoint both use these functions, so the same day always gives the same numbers.

Totals:  presence  = confirmed + observed + unverified + before-verification (+ admin-corrected) presence of the date, plus the
                     still-open stay (up to the calculation time).
         breaks    = outside time between two stays of the same date (confirmed + unconfirmed), still-open break NOT included.
         duration  = presence + breaks  (= first arrival to last departure, or to now while still inside).
         net       = duration  (breaks are INCLUDED in the working day, not deducted: owner decision 2026-12-29).
                     `presence` (time actually inside the office) stays available on its own.
Minutes are whole minutes, rounded down; the *Seconds fields are exact.
"""
from datetime import datetime, timezone as dt_timezone
from zoneinfo import ZoneInfo

NO_EVENTS = 'NO_RECORDED_EVENTS'


def iso(moment: datetime | None, zone: ZoneInfo) -> str | None:
    return None if moment is None else moment.astimezone(zone).isoformat(timespec='seconds')


def iso_ms(milliseconds: int | None, zone: ZoneInfo) -> str | None:
    return None if milliseconds is None else iso(datetime.fromtimestamp(milliseconds / 1000, tz=dt_timezone.utc), zone)


def totals(summary: dict) -> dict:
    """Exact seconds: {presence, breaks, duration, net}."""
    open_presence = summary.get('open_presence')
    presence = (
        summary['confirmed_presence_seconds'] + summary['observed_presence_seconds'] + summary['unverified_presence_seconds']
        + summary.get('pre_verification_observed_seconds', 0) + (summary.get('admin_corrected_presence_seconds') or 0)
        + (open_presence['elapsed_seconds_in_date'] if open_presence else 0)
    )
    breaks = summary['confirmed_break_seconds'] + summary['unconfirmed_outside_seconds']
    return {'presence': presence, 'breaks': breaks, 'duration': presence + breaks, 'net': presence + breaks}


def continues_to_next_day(summary: dict, sequence: list) -> bool:
    """A finished date whose last event is an arrival (or that still has an open stay): the stay carries past local midnight."""
    if not summary['day_closed']:
        return False
    return summary.get('open_presence') is not None or bool(sequence and sequence[-1][0] == 'CHECK_IN')


def count_transitions_out_in(sequence: list) -> int:
    """OUT immediately followed (in time order) by an IN: every such pair is one break. Exact for a clean day."""
    return sum(1 for (first, _), (second, _) in zip(sequence, sequence[1:]) if first == 'CHECK_OUT' and second == 'CHECK_IN')


def is_clean(summary: dict) -> bool:
    """No repeated, unmatched, ambiguous, conflicting or duplicate events and the date is over: safe to read from stored data."""
    keys = ('repeated_check_in_count', 'repeated_check_out_count', 'unmatched_check_in_count', 'unmatched_check_out_count',
            'ambiguous_event_count', 'conflicting_event_count', 'duplicate_event_count')
    return bool(summary['day_closed']) and not any(summary.get(key, 0) for key in keys)


def issues(summary: dict, continues: bool, ends_with_departure: bool = False) -> list[str]:
    """`MISSING_CHECK_OUT` = the day's last arrival has no departure. `ARRIVAL_WITHOUT_DEPARTURE` = an earlier arrival was followed by
    another arrival with no departure between (the earlier one is not counted), while the day itself does end with a departure."""
    found = []
    if summary.get('unmatched_check_out_count', 0):
        found.append('MISSING_CHECK_IN')
    unmatched_arrival = bool(summary.get('unmatched_check_in_count', 0))
    open_at_end = bool(summary['day_closed'] and summary.get('open_presence') is not None)
    if open_at_end or (unmatched_arrival and not ends_with_departure):
        found.append('MISSING_CHECK_OUT')
    elif unmatched_arrival:
        found.append('ARRIVAL_WITHOUT_DEPARTURE')
    elif continues:
        found.append('CONTINUES_PAST_MIDNIGHT')
    if summary.get('repeated_check_in_count', 0) or summary.get('repeated_check_out_count', 0) or summary.get('duplicate_event_count', 0):
        found.append('DUPLICATE_OR_REPEATED_EVENTS')
    if summary.get('ambiguous_event_count', 0):
        found.append('AMBIGUOUS_TIMESTAMPS')
    return found


NO_DAILY_VERIFICATION = 'NO_DAILY_VERIFICATION'


def other_review_reasons(summary: dict) -> list[str]:
    """The engine's review reasons without the missing Smart Geo daily face check, which is reported on its own (`dailyVerificationMissing`)."""
    return [reason for reason in (summary.get('review_reasons') or []) if reason != NO_DAILY_VERIFICATION]


def needs_review(summary: dict) -> bool:
    """A day needs review for a real data problem. A missing Smart Geo daily check alone does not: official attendance does not depend on it."""
    return bool(summary['review_required']) and (bool(other_review_reasons(summary)) or not summary.get('review_reasons'))


def status_without_daily_check(summary: dict) -> str:
    """The engine status the day would have if the only review reason was the missing daily check (same order as the engine's day_status)."""
    if summary['day_closed'] and summary.get('unmatched_check_in_count', 0) + summary.get('unmatched_check_out_count', 0) > 0:
        return 'INCOMPLETE'
    if not summary['day_closed'] or summary.get('open_presence') is not None:
        return 'PROVISIONAL'
    return 'COMPLETED_OBSERVED'


def map_status(summary: dict, *, has_events: bool, rejected_count: int, continues: bool, presence_seconds: int) -> str:
    """Engine status -> history status. First match wins."""
    if summary['review_required'] and not needs_review(summary):
        summary = {**summary, 'review_required': False, 'status': status_without_daily_check(summary)}
    if not has_events:
        return 'REJECTED' if rejected_count else NO_EVENTS
    if summary['review_required']:
        return 'PENDING_VERIFICATION'
    open_presence, closed = summary.get('open_presence'), summary['day_closed']
    if open_presence is None and presence_seconds <= 0:
        return 'INCOMPLETE'  # events exist but no arrival to build a stay from (for example only a departure)
    if not closed and open_presence is not None and (summary.get('presence') or {}).get('state') == 'INSIDE':
        return 'IN_PROGRESS'
    if not closed and summary.get('open_outside') is not None:
        return 'ON_BREAK'
    if closed and (open_presence is not None or continues or summary.get('unmatched_check_in_count', 0) or summary.get('unmatched_check_out_count', 0)):
        return 'INCOMPLETE'
    return 'COMPLETED' if summary['status'] == 'COMPLETED_OBSERVED' else 'INCOMPLETE'


def summary_block(summary: dict, sequence: list, zone: ZoneInfo, break_count: int, *, rejected_count: int = 0) -> dict:
    """The `summary` object. `sequence` = [(event_type, detected_at)] of the date, accepted/flagged events, in time order.

    `arrivalCount` / `departureCount` are the number of stored arrivals / departures of the date: the same events the day's event list shows,
    including a repeated one (it carries `countsInCalculation: false` there and the issue DUPLICATE_OR_REPEATED_EVENTS)."""
    sums = totals(summary)
    continues = continues_to_next_day(summary, sequence)
    carried = bool(summary.get('carried_over_presence'))
    first_in = next((at for kind, at in sequence if kind == 'CHECK_IN'), None)
    last_out = sequence[-1][1] if sequence and sequence[-1][0] == 'CHECK_OUT' else None
    status = map_status(summary, has_events=bool(sequence) or summary['status'] != NO_EVENTS, rejected_count=rejected_count,
                        continues=continues, presence_seconds=sums['presence'])
    return {
        'firstCheckIn': None if carried else iso(first_in, zone), 'lastCheckOut': iso(last_out, zone),
        'totalDurationMinutes': sums['duration'] // 60, 'totalDurationSeconds': sums['duration'],
        'totalBreakMinutes': sums['breaks'] // 60, 'totalBreakSeconds': sums['breaks'],
        'netWorkingMinutes': sums['net'] // 60, 'netWorkingSeconds': sums['net'],
        'presenceMinutes': sums['presence'] // 60, 'presenceSeconds': sums['presence'], 'breaksIncludedInNet': True,
        'breakCount': break_count, 'arrivalCount': sum(1 for kind, _ in sequence if kind == 'CHECK_IN'),
        'departureCount': sum(1 for kind, _ in sequence if kind == 'CHECK_OUT'), 'status': status, 'engineStatus': summary['status'],
        'verificationStatus': 'VERIFIED' if summary.get('first_verified_in_ms') is not None else 'UNVERIFIED',
        'reviewRequired': needs_review(summary), 'reviewReasons': other_review_reasons(summary),  # the engine's own list, never worked out again here
        'dailyVerificationMissing': NO_DAILY_VERIFICATION in (summary.get('review_reasons') or []),  # Smart Geo daily face check not done; official attendance is separate
        'currentState': (summary.get('presence') or {}).get('state', 'UNKNOWN'),
        'carriedOverFromPreviousDay': carried, 'continuesToNextDay': continues, 'issues': issues(summary, continues, bool(sequence) and sequence[-1][0] == 'CHECK_OUT'),
        'rejectedEventCount': rejected_count,
    }
