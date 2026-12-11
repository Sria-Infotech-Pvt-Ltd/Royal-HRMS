"""Contracts of the pure daily attendance calculation engine (port of the reference ``types.ts``).

The engine has NO framework dependency, reads NO clock and writes NOTHING. Every input is explicit, including
``calculation_as_of_ms``. Timestamps are integer milliseconds since the epoch (UTC); durations are integer seconds.

AIRA adaptation (not in the reference): ``CalculationInput.verified_from_ms_by_date`` / ``verified_from_ms`` carry the trusted
server time of the employee's daily face-verified activation. See ``verification.py``.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Mapping, Sequence

# 2: outside time is only the part of an outside interval lying between presence of the same date (attendance window).
CALCULATION_VERSION = 2

Grade = Literal['VERIFIED', 'OBSERVED', 'UNVERIFIED']
IntervalTier = Literal['CONFIRMED', 'OBSERVED', 'UNVERIFIED', 'ADMIN']
PresenceState = Literal['INSIDE', 'OUTSIDE', 'UNKNOWN']
EligibilityState = Literal['ACTIVE', 'INACTIVE', 'UNKNOWN']
DayStatus = Literal['NO_RECORDED_EVENTS', 'REVIEW_REQUIRED', 'INCOMPLETE', 'PROVISIONAL', 'COMPLETED_OBSERVED']


class CalculationInputError(Exception):
    """Raised for an input that cannot be calculated at all (bad scope, as-of, dates, timezone, verification map)."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class AttendanceEventInput:
    """A stored attendance event as the aggregation layer hands it over (timestamps already converted to ms)."""

    id: str
    employee_uid: str
    office_id: str
    office_config_version: int
    type: str  # CHECK_IN | CHECK_OUT (kept as str: input is untrusted and validated, never assumed)
    detected_at_ms: int  # the ORIGINAL device detection time; reconstruction never uses received_at_ms
    source: str  # GEOFENCE_TRANSITION | INITIAL_LOCATION_CHECK | BOOT_RECONCILIATION
    classification: str  # BOUNDARY_TRANSITION | INITIAL_PRESENCE | RECONCILIATION
    validation_status: str  # ACCEPTED | FLAGGED
    received_at_ms: int | None = None  # None = unknown, treated as known
    validation_flags: Sequence[str] | None = ()
    location_check: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    accuracy_meters: float | None = None
    registration_generation: int | None = None
    admin_origin: str | None = None  # 'ADDED' | 'TIME_CORRECTED' (correction layer only): evidence tier ADMIN


@dataclass(frozen=True)
class EligibilityTransition:
    """One change of employee eligibility, effective from ``effective_at_ms`` (inclusive)."""

    effective_at_ms: int
    is_active: bool


@dataclass(frozen=True)
class EligibilityTimeline:
    """TRUSTED eligibility history. PROVISIONED: complete since account creation (INACTIVE before the first transition).
    BASELINE: verified only from the first transition (UNKNOWN before it)."""

    provenance: str
    transitions: Sequence[EligibilityTransition]


@dataclass(frozen=True)
class OfficeVersionGeometry:
    """The office geofence of one configuration version (compatibility check between a check-in and a check-out)."""

    latitude: float
    longitude: float
    radius_meters: float


@dataclass(frozen=True)
class CalculationInput:
    """Everything one calculation needs. ``verified_from_ms*`` are the optional AIRA adaptation (None = reference behaviour)."""

    employee_uid: str
    office_id: str
    timezone: str
    dates: Sequence[str]
    calculation_as_of_ms: int
    events: Sequence[AttendanceEventInput]
    eligibility: EligibilityTimeline | None = None
    office_versions: Mapping[int, OfficeVersionGeometry] | None = None
    verified_from_ms: int | None = None
    verified_from_ms_by_date: Mapping[str, int] | None = None


@dataclass(frozen=True)
class OpenPresence:
    since_ms: int
    start_event_id: str
    basis: Grade
    elapsed_seconds_in_date: int  # as of calculation_as_of_ms (or until the eligibility boundary); NEVER part of confirmed totals
    carried_over: bool
    ends_at_eligibility_ms: int | None


@dataclass(frozen=True)
class OpenOutside:
    since_ms: int
    start_event_id: str
    elapsed_seconds_in_date: int


@dataclass(frozen=True)
class PresenceSnapshot:
    state: PresenceState
    basis: str  # a Grade or 'NONE'
    at_ms: int


@dataclass(frozen=True)
class CompatSummary:
    """Shape-compatible with the existing ``daily_attendance`` model; status is only OPEN or INCOMPLETE (never FINALIZED)."""

    first_check_in: int | None
    last_check_out: int | None
    presence_seconds: int
    break_seconds: int
    check_in_count: int
    check_out_count: int
    current_status: PresenceState
    status: str


@dataclass(frozen=True)
class DailyAttendanceSummary:
    """One local date of one employee/office. Field meanings follow the reference ``DailyAttendanceSummary``."""

    employee_uid: str
    office_id: str
    date: str
    timezone: str
    calculation_version: int
    calculation_as_of_ms: int
    day_start_ms: int
    day_end_ms: int
    day_length_seconds: int
    first_check_in_ms: int | None
    latest_check_out_ms: int | None
    first_observed_presence_ms: int | None
    confirmed_presence_seconds: int
    observed_presence_seconds: int
    unverified_presence_seconds: int
    ineligible_presence_seconds: int
    carried_over_confirmed_seconds: int
    carried_over_presence: bool
    confirmed_break_seconds: int
    unconfirmed_outside_seconds: int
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
    eligibility_gap_count: int
    presence: PresenceSnapshot
    open_presence: OpenPresence | None
    open_outside: OpenOutside | None
    day_closed: bool
    status: DayStatus
    review_required: bool
    review_reasons: Sequence[str]
    compat: CompatSummary
    # Present (not None) ONLY when an administrator-added / time-corrected event took part in the calculation.
    admin_corrected_presence_seconds: int | None = None
    admin_corrected_break_seconds: int | None = None
    # AIRA adaptation: always 0 / None when ``verified_from_ms_by_date`` was not supplied.
    pre_verification_observed_seconds: int = 0
    first_verified_in_ms: int | None = None


@dataclass(frozen=True)
class IntervalRecord:
    kind: str  # PRESENCE | OUTSIDE
    start_ms: int
    end_ms: int
    start_event_id: str
    end_event_id: str
    tier: IntervalTier
    spans_eligibility_gap: bool


@dataclass(frozen=True)
class CalculationDiagnostics:
    received_events: int
    invalid_event_ids: Sequence[str]
    foreign_event_count: int
    future_event_ids: Sequence[str]
    not_yet_received_event_ids: Sequence[str]
    duplicate_event_ids: Sequence[str]
    conflicting_event_ids: Sequence[str]
    ineligible_event_ids: Sequence[str]
    ambiguous_event_ids: Sequence[str]
    eligibility_timeline_provided: bool
    eligibility_timeline_valid: bool


@dataclass(frozen=True)
class CalculationResult:
    calculation_version: int
    calculation_as_of_ms: int
    summaries: Sequence[DailyAttendanceSummary]
    intervals: Sequence[IntervalRecord]  # every constructed interval, deterministically ordered
    diagnostics: CalculationDiagnostics
