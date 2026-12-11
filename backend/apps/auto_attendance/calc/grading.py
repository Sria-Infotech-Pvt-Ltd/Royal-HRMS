"""Event normalisation, content signatures and evidence grading (port of the grading part of ``engine.ts``)."""
from __future__ import annotations

import json
from dataclasses import dataclass

from .eligibility import NormalizedTimeline, state_at
from .flags import UNDERMINING, classify_flag
from .types import AttendanceEventInput, EligibilityState, Grade, IntervalTier

BOUNDARY_SOURCE = 'GEOFENCE_TRANSITION'
BOUNDARY_CLASS = 'BOUNDARY_TRANSITION'
NON_BOUNDARY_CLASSES = frozenset({'INITIAL_PRESENCE', 'RECONCILIATION'})
NON_BOUNDARY_SOURCES = frozenset({'INITIAL_LOCATION_CHECK', 'BOOT_RECONCILIATION'})
_ADMIN_ORIGINS = ('ADDED', 'TIME_CORRECTED')


@dataclass(eq=False)
class NormalizedEvent:
    """A normalised, trusted-structure event (never a mutation of the input). Hashable by identity, like a JS object."""

    id: str
    type: str  # CHECK_IN | CHECK_OUT
    t: int
    version: int
    grade: Grade
    boundary: bool
    non_boundary: bool  # initial presence / reconciliation
    flagged: bool  # validation status / undermining flags
    admin: bool  # administrator-added / time-corrected (tier ADMIN)
    eligibility: EligibilityState


@dataclass(frozen=True)
class GradeResult:
    grade: Grade
    boundary: bool
    non_boundary: bool
    flagged: bool
    admin: bool


def tier_of(grade: Grade) -> IntervalTier:
    """The interval tier of a (minimum) grade."""
    if grade == 'VERIFIED':
        return 'CONFIRMED'
    return 'OBSERVED' if grade == 'OBSERVED' else 'UNVERIFIED'


def min_grade(first: Grade, second: Grade) -> Grade:
    """The weaker of two grades (UNVERIFIED < OBSERVED < VERIFIED)."""
    if first == 'UNVERIFIED' or second == 'UNVERIFIED':
        return 'UNVERIFIED'
    if first == 'OBSERVED' or second == 'OBSERVED':
        return 'OBSERVED'
    return 'VERIFIED'


def _plain_number(value: object) -> object:
    """JS has one number type: 8 and 8.0 are the same value, so signatures must not tell them apart."""
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


def signature(event: AttendanceEventInput) -> str:
    """The content signature used to tell an identical retry from a conflicting copy of one id."""
    return json.dumps(
        [
            event.type, event.detected_at_ms, event.office_config_version, event.source, event.classification,
            _plain_number(event.latitude), _plain_number(event.longitude), _plain_number(event.accuracy_meters),
        ],
        separators=(',', ':'), ensure_ascii=False,
    )


def full_key(event: AttendanceEventInput) -> str:
    """A total order over a copy's FULL content, so which duplicate is kept never depends on input order."""
    return json.dumps(
        [signature(event), event.validation_status, sorted(event.validation_flags or ()), event.location_check, event.received_at_ms],
        separators=(',', ':'), ensure_ascii=False,
    )


def _is_flagged(event: AttendanceEventInput, flags: list[str]) -> bool:
    return (
        event.validation_status != 'ACCEPTED'
        or any(classify_flag(flag) == UNDERMINING for flag in flags)
        or event.location_check in ('INCONSISTENT', 'UNRELIABLE')
    )


def grade_of(event: AttendanceEventInput, eligibility: EligibilityState) -> GradeResult:
    """Grade one event. Administrator events are never a verified boundary and never upgrade anything (tier ADMIN)."""
    if event.admin_origin in _ADMIN_ORIGINS:
        flags = list(event.validation_flags or ())
        flagged = False if event.admin_origin == 'ADDED' else _is_flagged(event, flags)
        return GradeResult('UNVERIFIED', False, False, flagged, True)
    boundary = event.source == BOUNDARY_SOURCE and event.classification == BOUNDARY_CLASS
    non_boundary = event.classification in NON_BOUNDARY_CLASSES and event.source in NON_BOUNDARY_SOURCES
    flagged = _is_flagged(event, list(event.validation_flags or ()))
    grade: Grade = 'VERIFIED' if boundary else 'OBSERVED' if non_boundary else 'UNVERIFIED'  # unknown combination is never verified
    if flagged or eligibility == 'UNKNOWN':
        grade = 'UNVERIFIED'
    return GradeResult(grade, boundary, non_boundary, flagged, False)


def event_grade_label(event: AttendanceEventInput, timeline: NormalizedTimeline | None) -> str:
    """The evidence label of an event for review timelines (``ADMIN`` for administrator-added / time-corrected events)."""
    result = grade_of(event, state_at(timeline, event.detected_at_ms))
    return 'ADMIN' if result.admin else result.grade
