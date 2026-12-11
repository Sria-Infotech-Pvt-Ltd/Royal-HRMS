"""Per-date daily summaries (the second half of ``engine.ts``)."""
from __future__ import annotations

from collections import Counter

from .grading import NormalizedEvent
from .local_time import day_bounds
from .state import CalculationState
from .summary_parts import (
    DateCounts, bucket_events, count_inputs_by_date, day_status, open_outside_block, open_presence_block, presence_state,
    review_reasons, seconds,
)
from .totals import DateFrame, DateTotals, accumulate_totals, attendance_window
from .types import (
    CALCULATION_VERSION, CompatSummary, DailyAttendanceSummary, OpenPresence, PresenceSnapshot,
)


class _DateIndex:
    """Per-date lookups of the events, built once per calculation so each date is O(its own events)."""

    def __init__(self, state: CalculationState) -> None:
        zone = state.timezone
        pairing, classified, partition = state.pairing, state.classified, state.partition
        self.considered = bucket_events(classified.considered, zone)
        self.ineligible = Counter({key: len(value) for key, value in bucket_events(classified.ineligible, zone).items()})
        self.ambiguous = Counter({key: len(value) for key, value in bucket_events(pairing.ambiguous, zone).items()})
        self.repeated_in = Counter({key: len(value) for key, value in bucket_events(pairing.repeated_in, zone).items()})
        self.repeated_out = Counter({key: len(value) for key, value in bucket_events(pairing.repeated_out, zone).items()})
        self.unmatched_in = Counter({key: len(value) for key, value in bucket_events(pairing.unmatched_in, zone).items()})
        self.unmatched_out = Counter({key: len(value) for key, value in bucket_events(pairing.unmatched_out, zone).items()})
        self.duplicates = count_inputs_by_date(partition.extra_copies, zone)
        self.conflicting = count_inputs_by_date(partition.conflicting_copies, zone)
        self.future = count_inputs_by_date(classified.future_events, zone)
        self.ambiguous_ids = {id(event) for event in pairing.ambiguous}


def _date_counts(index: _DateIndex, date: str, usable: list[NormalizedEvent], in_date: list[NormalizedEvent]) -> DateCounts:
    return DateCounts(
        check_in_count=sum(1 for e in usable if e.type == 'CHECK_IN'),
        check_out_count=sum(1 for e in usable if e.type == 'CHECK_OUT'),
        verified_check_in_count=sum(1 for e in usable if e.type == 'CHECK_IN' and e.grade == 'VERIFIED' and e.boundary),
        verified_check_out_count=sum(1 for e in usable if e.type == 'CHECK_OUT' and e.grade == 'VERIFIED' and e.boundary),
        initial_presence_count=sum(1 for e in usable if e.non_boundary),
        flagged_event_count=sum(1 for e in in_date if e.flagged),
        eligibility_unverified_event_count=sum(1 for e in in_date if e.eligibility == 'UNKNOWN'),
        ineligible_event_count=index.ineligible[date],
        ambiguous_event_count=index.ambiguous[date],
        repeated_check_in_count=index.repeated_in[date],
        repeated_check_out_count=index.repeated_out[date],
        unmatched_check_in_count=index.unmatched_in[date],
        unmatched_check_out_count=index.unmatched_out[date],
        duplicate_event_count=index.duplicates.get(date, 0),
        conflicting_event_count=index.conflicting.get(date, 0),
        future_event_count=index.future.get(date, 0),
    )


def _make_frame(state: CalculationState, date: str) -> DateFrame:
    start_ms, end_ms = day_bounds(date, state.timezone)
    window_start, window_end = attendance_window(state, start_ms, end_ms)
    mapping = state.verified_from_by_date
    activation = mapping.get(date) if mapping is not None else None
    return DateFrame(date, start_ms, end_ms, window_start, window_end, activation, mapping is not None)


def _first_verified_in(state: CalculationState, frame: DateFrame, totals: DateTotals, open_presence: OpenPresence | None) -> int | None:
    """AIRA adaptation: the activation instant, when the date has one and any presence lies at/after it."""
    activation = frame.activation_ms
    if activation is None:
        return None
    has_presence = totals.has_presence_after_activation
    raw = state.open_presence
    if not has_presence and raw is not None and open_presence is not None:
        has_presence = min(raw.cap_ms, frame.end_ms) > max(raw.event.t, frame.start_ms, activation)
    return activation if has_presence else None


def _compat(first: int | None, last: int | None, totals: DateTotals, counts: DateCounts, snapshot: PresenceSnapshot, status: str) -> CompatSummary:
    return CompatSummary(
        first_check_in=first, last_check_out=last, presence_seconds=totals.confirmed, break_seconds=totals.breaks,
        check_in_count=counts.check_in_count, check_out_count=counts.check_out_count, current_status=snapshot.state,  # type: ignore[arg-type]
        status='INCOMPLETE' if status == 'INCOMPLETE' else 'OPEN',
    )


def _build_summary(state: CalculationState, index: _DateIndex, date: str) -> DailyAttendanceSummary:
    frame = _make_frame(state, date)
    totals = accumulate_totals(state, frame)
    open_presence = open_presence_block(state, frame)
    if open_presence is not None:
        totals.touches = True
    in_date = index.considered.get(date, [])
    usable = [event for event in in_date if id(event) not in index.ambiguous_ids]
    counts = _date_counts(index, date, usable, in_date)
    arrivals = [e for e in usable if e.type == 'CHECK_IN' and e.grade == 'VERIFIED' and e.boundary]
    departures = [e for e in usable if e.type == 'CHECK_OUT' and e.grade == 'VERIFIED' and e.boundary]
    observed_starts = [e for e in usable if e.type == 'CHECK_IN' and e.grade != 'UNVERIFIED']
    dated = len(in_date) + index.ineligible[date] + counts.future_event_count + counts.conflicting_event_count
    pres_state, basis, at_ms = presence_state(state, frame.end_ms)
    snapshot = PresenceSnapshot(pres_state, basis, at_ms)  # type: ignore[arg-type]
    reasons = review_reasons(counts, totals, frame)
    is_day_closed = state.as_of_ms >= frame.end_ms
    status = day_status(dated > 0 or totals.touches, reasons, is_day_closed, counts, open_presence)
    first_check_in = arrivals[0].t if arrivals else None
    last_check_out = departures[-1].t if departures else None
    carried = any(
        iv.kind == 'PRESENCE' and iv.start_ms < frame.start_ms and frame.overlap(iv.start_ms, iv.end_ms) > 0
        for iv in state.pairing.intervals
    ) or (open_presence.carried_over if open_presence is not None else False)
    return _assemble(state, frame, totals, counts, snapshot, reasons, status, is_day_closed, open_presence, carried,
                     first_check_in, last_check_out, observed_starts[0].t if observed_starts else None)


def _assemble(
    state: CalculationState, frame: DateFrame, totals: DateTotals, counts: DateCounts, snapshot: PresenceSnapshot,
    reasons: list[str], status: str, is_day_closed: bool, open_presence: OpenPresence | None, carried: bool,
    first_check_in: int | None, last_check_out: int | None, first_observed: int | None,
) -> DailyAttendanceSummary:
    scope = state.calculation_input
    return DailyAttendanceSummary(
        employee_uid=scope.employee_uid, office_id=scope.office_id, date=frame.date, timezone=state.timezone,
        calculation_version=CALCULATION_VERSION, calculation_as_of_ms=state.as_of_ms, day_start_ms=frame.start_ms,
        day_end_ms=frame.end_ms, day_length_seconds=seconds(frame.end_ms - frame.start_ms),
        first_check_in_ms=first_check_in, latest_check_out_ms=last_check_out, first_observed_presence_ms=first_observed,
        confirmed_presence_seconds=totals.confirmed, observed_presence_seconds=totals.observed,
        unverified_presence_seconds=totals.unverified, ineligible_presence_seconds=totals.ineligible_presence,
        carried_over_confirmed_seconds=totals.carried_confirmed, carried_over_presence=carried,
        confirmed_break_seconds=totals.breaks, unconfirmed_outside_seconds=totals.unconfirmed_outside,
        admin_corrected_presence_seconds=totals.admin_presence if state.has_admin else None,
        admin_corrected_break_seconds=totals.admin_break if state.has_admin else None,
        eligibility_gap_count=totals.gaps, **vars(counts),
        presence=snapshot, open_presence=open_presence, open_outside=open_outside_block(state, frame),
        day_closed=is_day_closed, status=status, review_required=len(reasons) > 0, review_reasons=reasons,  # type: ignore[arg-type]
        compat=_compat(first_check_in, last_check_out, totals, counts, snapshot, status),
        pre_verification_observed_seconds=totals.pre_verification,
        first_verified_in_ms=_first_verified_in(state, frame, totals, open_presence),
    )


def build_summaries(state: CalculationState) -> list[DailyAttendanceSummary]:
    """One summary per requested date, in ascending date order."""
    index = _DateIndex(state)
    return [_build_summary(state, index, date) for date in sorted(state.calculation_input.dates)]
