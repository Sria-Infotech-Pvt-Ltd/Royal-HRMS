"""Building blocks of one daily summary: open presence/outside, presence state, counts, review reasons and status."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from .eligibility import state_at
from .grading import NormalizedEvent
from .local_time import local_date_of
from .state import CalculationState
from .totals import DateFrame, DateTotals
from .types import AttendanceEventInput, DayStatus, OpenOutside, OpenPresence


def seconds(milliseconds: int) -> int:
    """Whole seconds, rounded down (JS ``Math.floor(ms / 1000)``)."""
    return milliseconds // 1000


def bucket_events(events: Sequence[NormalizedEvent], timezone: str) -> dict[str, list[NormalizedEvent]]:
    """Group normalised events by their office-local detection date, keeping order."""
    buckets: dict[str, list[NormalizedEvent]] = {}
    for event in events:
        buckets.setdefault(local_date_of(event.t, timezone), []).append(event)
    return buckets


def count_inputs_by_date(events: Sequence[AttendanceEventInput], timezone: str) -> dict[str, int]:
    """Count raw input events per office-local detection date."""
    counts: dict[str, int] = {}
    for event in events:
        key = local_date_of(event.detected_at_ms, timezone)
        counts[key] = counts.get(key, 0) + 1
    return counts


def open_presence_block(state: CalculationState, frame: DateFrame) -> OpenPresence | None:
    """The open presence as it falls on this date (elapsed time here only; NEVER part of confirmed totals)."""
    raw = state.open_presence
    if raw is None or not (raw.event.t < frame.end_ms and raw.cap_ms > frame.start_ms):
        return None
    elapsed = seconds(max(0, min(raw.cap_ms, frame.end_ms) - max(raw.event.t, frame.start_ms)))
    return OpenPresence(
        since_ms=raw.event.t, start_event_id=raw.event.id, basis=raw.event.grade, elapsed_seconds_in_date=elapsed,
        carried_over=raw.event.t < frame.start_ms, ends_at_eligibility_ms=raw.ends_at_ms,
    )


def open_outside_block(state: CalculationState, frame: DateFrame) -> OpenOutside | None:
    """Known-outside since an earlier departure is state, not a recorded day: reported but it never "touches" the date."""
    raw = state.open_outside
    if raw is None or not (raw.event.t < frame.end_ms and raw.cap_ms > frame.start_ms):
        return None
    elapsed = seconds(max(0, min(raw.cap_ms, frame.end_ms) - max(raw.event.t, frame.start_ms)))
    return OpenOutside(since_ms=raw.event.t, start_event_id=raw.event.id, elapsed_seconds_in_date=elapsed)


def presence_state(state: CalculationState, end_ms: int) -> tuple[str, str, int]:
    """``(state, basis, at_ms)`` at the end of the date, or at ``calculation_as_of_ms`` for a date that is not over yet."""
    at_ms = min(state.as_of_ms, end_ms)
    result_state, basis = 'UNKNOWN', 'NONE'
    open_presence, open_outside = state.open_presence, state.open_outside
    if (
        open_presence is not None and open_presence.event.t <= at_ms <= open_presence.cap_ms
        and not (open_presence.ends_at_ms is not None and at_ms >= open_presence.ends_at_ms)
    ):
        result_state, basis = 'INSIDE', open_presence.event.grade
    elif open_outside is not None and open_outside.event.t <= at_ms:
        result_state, basis = 'OUTSIDE', open_outside.event.grade
    else:
        interval = next((iv for iv in state.pairing.intervals if iv.start_ms <= at_ms < iv.end_ms), None)
        if interval is not None:
            result_state = 'INSIDE' if interval.kind == 'PRESENCE' else 'OUTSIDE'
            basis = {'CONFIRMED': 'VERIFIED', 'OBSERVED': 'OBSERVED'}.get(interval.tier, 'UNVERIFIED')
    if result_state != 'UNKNOWN' and state_at(state.timeline, at_ms) != 'ACTIVE':
        result_state, basis = 'UNKNOWN', 'NONE'  # presence is never asserted inside an inactive/unknown period
    return result_state, basis, at_ms


@dataclass(frozen=True)
class DateCounts:
    check_in_count: int
    check_out_count: int
    verified_check_in_count: int
    verified_check_out_count: int
    initial_presence_count: int
    flagged_event_count: int
    eligibility_unverified_event_count: int
    ineligible_event_count: int
    ambiguous_event_count: int
    repeated_check_in_count: int
    repeated_check_out_count: int
    unmatched_check_in_count: int
    unmatched_check_out_count: int
    duplicate_event_count: int
    conflicting_event_count: int
    future_event_count: int


def review_reasons(counts: DateCounts, totals: DateTotals, frame: DateFrame) -> list[str]:
    """The sorted, de-duplicated review reasons of a date."""
    reasons: set[str] = set()
    checks = (
        (counts.flagged_event_count > 0, 'FLAGGED_EVENTS'),
        (counts.eligibility_unverified_event_count > 0, 'ELIGIBILITY_UNVERIFIED'),
        (counts.ineligible_event_count > 0, 'KNOWN_INELIGIBLE_EVENTS'),
        (counts.ambiguous_event_count > 0, 'AMBIGUOUS_TIMESTAMPS'),
        (counts.repeated_check_in_count + counts.repeated_check_out_count > 0, 'REPEATED_TRANSITIONS'),
        (counts.conflicting_event_count > 0, 'CONFLICTING_EVENT_CONTENT'),
        (counts.future_event_count > 0, 'FUTURE_EVENTS'),
        (totals.gaps > 0, 'ELIGIBILITY_GAP'),
        (totals.unverified > 0, 'UNVERIFIED_PRESENCE'),
        (totals.ineligible_presence > 0, 'INELIGIBLE_PRESENCE_TIME'),
        (totals.unconfirmed_outside > 0, 'UNCONFIRMED_OUTSIDE_TIME'),
        # AIRA adaptation: presence on a date without any daily face verification.
        (frame.adaptation_on and frame.activation_ms is None and totals.touches, 'NO_DAILY_VERIFICATION'),
    )
    for is_present, reason in checks:
        if is_present:
            reasons.add(reason)
    return sorted(reasons)


def day_status(
    has_records: bool, reasons: Sequence[str], is_day_closed: bool, counts: DateCounts, open_presence: OpenPresence | None,
) -> DayStatus:
    """The day status, in the reference's precedence order."""
    if not has_records:
        return 'NO_RECORDED_EVENTS'
    if reasons:
        return 'REVIEW_REQUIRED'
    if is_day_closed and counts.unmatched_check_in_count + counts.unmatched_check_out_count > 0:
        return 'INCOMPLETE'
    if not is_day_closed or open_presence is not None:
        return 'PROVISIONAL'
    return 'COMPLETED_OBSERVED'
