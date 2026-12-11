"""Pure daily attendance calculation engine: faithful Python port of the reference ``engine.ts`` (CALCULATION_VERSION 2).

No clock, no I/O, no database, stdlib only. Same input -> same output. See ``verification.py`` for the one deliberate AIRA
adaptation (daily face-verified activation); with ``verified_from_ms_by_date`` omitted the behaviour is the reference's.
"""
from __future__ import annotations

from .eligibility import NormalizedTimeline, normalize_timeline, segments
from .ingest import Classified, Partition, classify_events, partition_events, validate_input
from .pairing import PairingResult, group_by_instant, make_compatibility_check, pair_events
from .state import CalculationState, OpenOutsideRaw, OpenPresenceRaw
from .summary import build_summaries
from .types import CALCULATION_VERSION, CalculationDiagnostics, CalculationInput, CalculationResult, IntervalRecord
from .verification import resolve_verified_from

__all__ = ['calculate_daily_attendance', 'CALCULATION_VERSION']


def _open_states(
    pairing: PairingResult, timeline: NormalizedTimeline | None, as_of_ms: int,
) -> tuple[OpenPresenceRaw | None, OpenOutsideRaw | None]:
    """The still-open presence/outside as of ``calculation_as_of_ms``."""
    open_presence: OpenPresenceRaw | None = None
    if pairing.open_event is not None:
        event = pairing.open_event
        blocking = next((seg for seg in segments(timeline, event.t, as_of_ms + 1) if seg.state != 'ACTIVE'), None)
        ends_at = blocking.start_ms if blocking is not None else None
        cap = as_of_ms if ends_at is None else min(as_of_ms, ends_at)
        open_presence = OpenPresenceRaw(event, ends_at, cap)
    open_outside = OpenOutsideRaw(pairing.last_out, as_of_ms) if pairing.last_out is not None else None
    return open_presence, open_outside


def _diagnostics(
    calculation_input: CalculationInput, partition: Partition, classified: Classified, pairing: PairingResult, timeline_valid: bool,
) -> CalculationDiagnostics:
    return CalculationDiagnostics(
        received_events=len(calculation_input.events),
        invalid_event_ids=sorted(set(partition.invalid_ids)),
        foreign_event_count=partition.foreign_count,
        future_event_ids=sorted(set(classified.future_ids)),
        not_yet_received_event_ids=sorted(set(classified.not_yet_received_ids)),
        duplicate_event_ids=sorted(partition.duplicate_ids),
        conflicting_event_ids=sorted(partition.conflicting_ids),
        ineligible_event_ids=sorted({event.id for event in classified.ineligible}),
        ambiguous_event_ids=sorted({event.id for event in pairing.ambiguous}),
        eligibility_timeline_provided=calculation_input.eligibility is not None,
        eligibility_timeline_valid=timeline_valid,
    )


def calculate_daily_attendance(calculation_input: CalculationInput) -> CalculationResult:
    """Calculate one summary per requested local date from the employee's events.

    Raises ``CalculationInputError`` for an unusable scope, as-of instant, timezone, date list or verification map; invalid
    individual events are excluded and reported in the diagnostics instead of raising.
    """
    validate_input(calculation_input)
    as_of_ms = calculation_input.calculation_as_of_ms
    verified_from = resolve_verified_from(calculation_input)
    timeline = normalize_timeline(calculation_input.eligibility)
    partition = partition_events(calculation_input)
    classified = classify_events(partition.kept, timeline, as_of_ms)
    compatible = make_compatibility_check(calculation_input.office_versions)
    pairing = pair_events(group_by_instant(classified.considered), timeline, compatible)
    open_presence, open_outside = _open_states(pairing, timeline, as_of_ms)
    has_admin = any(event.admin for event in classified.considered) or any(event.admin for event in classified.ineligible)
    state = CalculationState(
        calculation_input=calculation_input, timeline=timeline, as_of_ms=as_of_ms, partition=partition, classified=classified,
        pairing=pairing, open_presence=open_presence, open_outside=open_outside, has_admin=has_admin,
        verified_from_by_date=verified_from,
    )
    public_intervals: list[IntervalRecord] = sorted(
        (interval.to_record() for interval in pairing.intervals), key=lambda record: (record.start_ms, record.end_ms, record.kind),
    )
    return CalculationResult(
        calculation_version=CALCULATION_VERSION, calculation_as_of_ms=as_of_ms, summaries=build_summaries(state),
        intervals=public_intervals, diagnostics=_diagnostics(calculation_input, partition, classified, pairing, timeline is not None),
    )
