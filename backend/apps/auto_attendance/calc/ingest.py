"""Input validation, scope filtering, duplicate/conflict handling and as-of filtering (first half of ``engine.ts``)."""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from .eligibility import NormalizedTimeline, state_at
from .grading import NormalizedEvent, full_key, grade_of, signature
from .local_time import assert_timezone, is_valid_date
from .types import AttendanceEventInput, CalculationInput, CalculationInputError

# Largest instant (ms) the calendar helpers can express in any zone (about year 9987). The reference only bounds by 2**53 - 1;
# a Python datetime cannot represent more, so anything beyond is treated as invalid input instead of crashing.
MAX_SUPPORTED_MS = 253_000_000_000_000


def is_plain_int(value: object) -> bool:
    """True for a real integer (a bool is not one)."""
    return isinstance(value, int) and not isinstance(value, bool)


def validate_input(calculation_input: CalculationInput) -> None:
    """Raise ``CalculationInputError`` for an unusable scope, as-of instant, timezone or date list."""
    if not calculation_input.employee_uid or not calculation_input.office_id:
        raise CalculationInputError('INVALID_SCOPE', 'employee_uid and office_id are required.')
    as_of = calculation_input.calculation_as_of_ms
    if not is_plain_int(as_of) or as_of <= 0 or as_of > MAX_SUPPORTED_MS:
        raise CalculationInputError('INVALID_AS_OF', 'calculation_as_of_ms must be a positive integer.')
    assert_timezone(calculation_input.timezone)
    dates = calculation_input.dates
    if not isinstance(dates, (list, tuple)) or len(dates) == 0:
        raise CalculationInputError('INVALID_DATES', 'At least one date is required.')
    for value in dates:
        if not is_valid_date(value):
            raise CalculationInputError('INVALID_DATES', f'"{value}" is not a valid YYYY-MM-DD date.')
    if len(set(dates)) != len(dates):
        raise CalculationInputError('INVALID_DATES', 'Dates must be unique.')


def _has_valid_structure(event: AttendanceEventInput) -> bool:
    return (
        isinstance(event.id, str) and len(event.id) > 0
        and event.type in ('CHECK_IN', 'CHECK_OUT')
        and is_plain_int(event.detected_at_ms) and 0 < event.detected_at_ms <= MAX_SUPPORTED_MS
        and is_plain_int(event.office_config_version) and event.office_config_version >= 1
    )


@dataclass
class Partition:
    """Events after scope/structure checks and duplicate handling."""

    invalid_ids: list[str] = field(default_factory=list)
    foreign_count: int = 0
    kept: list[AttendanceEventInput] = field(default_factory=list)
    extra_copies: list[AttendanceEventInput] = field(default_factory=list)
    conflicting_copies: list[AttendanceEventInput] = field(default_factory=list)
    duplicate_ids: set[str] = field(default_factory=set)
    conflicting_ids: set[str] = field(default_factory=set)


def partition_events(calculation_input: CalculationInput) -> Partition:
    """Scope, structure, duplicates and conflicts. Same id + same content = retry (one kept); different content = excluded."""
    result = Partition()
    by_id: dict[str, list[AttendanceEventInput]] = {}
    for index, event in enumerate(calculation_input.events):
        if not isinstance(event, AttendanceEventInput):
            result.invalid_ids.append(f'#{index}')
            continue
        if event.employee_uid != calculation_input.employee_uid or event.office_id != calculation_input.office_id:
            result.foreign_count += 1
            continue
        if not _has_valid_structure(event):
            result.invalid_ids.append(event.id if isinstance(event.id, str) and event.id else f'#{index}')
            continue
        by_id.setdefault(event.id, []).append(event)
    for event_id, copies in by_id.items():
        if len({signature(copy) for copy in copies}) > 1:  # same id, different content: nothing about it can be trusted
            result.conflicting_ids.add(event_id)
            result.conflicting_copies.extend(copies)
            continue
        ordered = sorted(copies, key=full_key)
        result.kept.append(ordered[0])
        if len(ordered) > 1:
            result.duplicate_ids.add(event_id)
            result.extra_copies.extend(ordered[1:])
    return result


@dataclass
class Classified:
    """Events after the as-of filter, eligibility lookup and grading."""

    future_ids: list[str] = field(default_factory=list)
    future_events: list[AttendanceEventInput] = field(default_factory=list)
    not_yet_received_ids: list[str] = field(default_factory=list)
    ineligible: list[NormalizedEvent] = field(default_factory=list)
    considered: list[NormalizedEvent] = field(default_factory=list)


def classify_events(kept: list[AttendanceEventInput], timeline: NormalizedTimeline | None, as_of_ms: int) -> Classified:
    """Apply the as-of rules, derive eligibility per event, grade it and split known-ineligible from considered events."""
    result = Classified()
    for event in kept:
        if event.detected_at_ms > as_of_ms:
            result.future_ids.append(event.id)
            result.future_events.append(event)
            continue
        received = event.received_at_ms
        if isinstance(received, (int, float)) and not isinstance(received, bool) and math.isfinite(received) and received > as_of_ms:
            result.not_yet_received_ids.append(event.id)
            continue
        eligibility = state_at(timeline, event.detected_at_ms)
        # Ingestion accepts an event near an eligibility transition WITH an explicit flag: honour that verdict (unverified, not dropped).
        if eligibility == 'INACTIVE' and 'ELIGIBILITY_TRANSITION_NEARBY' in (event.validation_flags or ()):
            eligibility = 'UNKNOWN'
        graded = grade_of(event, eligibility)
        normalized = NormalizedEvent(
            id=event.id, type=event.type, t=event.detected_at_ms, version=event.office_config_version, grade=graded.grade,
            boundary=graded.boundary, non_boundary=graded.non_boundary, flagged=graded.flagged, admin=graded.admin,
            eligibility=eligibility,
        )
        (result.ineligible if eligibility == 'INACTIVE' else result.considered).append(normalized)
    return result
