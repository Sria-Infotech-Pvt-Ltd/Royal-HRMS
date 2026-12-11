"""Shared builders for the calculation-engine tests (port of the reference ``support``/helper section of the test file)."""
from __future__ import annotations

import itertools
from dataclasses import replace
from datetime import datetime, timedelta, timezone as utc_timezone
from typing import Any

from .engine import calculate_daily_attendance
from .types import (
    AttendanceEventInput, CalculationInput, CalculationResult, DailyAttendanceSummary, EligibilityTimeline, EligibilityTransition,
)

TZ = 'Asia/Kolkata'
OFFSET_MS = 330 * 60_000
EMP = 'emp-1'
D1 = '2026-03-10'
D2 = '2026-03-11'
_COUNTER = itertools.count(1)


def at(date: str, hhmm: str, seconds: int = 0) -> int:
    """Local Kolkata wall clock to instant (ms). Hours may exceed 24 to reach the next day."""
    year, month, day = (int(part) for part in date.split('-'))
    hour, minute = (int(part) for part in hhmm.split(':'))
    base = datetime(year, month, day, tzinfo=utc_timezone.utc)
    moment = base + timedelta(hours=hour, minutes=minute, seconds=seconds)
    return int(moment.timestamp()) * 1000 - OFFSET_MS


def make_event(event_type: str, instant_ms: int, **over: Any) -> AttendanceEventInput:
    """A verified geofence-boundary event of employee ``EMP`` at office ``main``; keyword overrides replace any field."""
    fields: dict[str, Any] = dict(
        id=f'00000000-0000-4000-8000-{next(_COUNTER):012d}', employee_uid=EMP, office_id='main', office_config_version=1,
        type=event_type, detected_at_ms=instant_ms, received_at_ms=instant_ms + 5_000, source='GEOFENCE_TRANSITION',
        classification='BOUNDARY_TRANSITION', validation_status='ACCEPTED', validation_flags=(), location_check='CONSISTENT',
        latitude=18.5204, longitude=73.8567, accuracy_meters=8, registration_generation=1,
    )
    fields.update(over)
    return AttendanceEventInput(**fields)


def check_in(date: str, hhmm: str, **over: Any) -> AttendanceEventInput:
    return make_event('CHECK_IN', at(date, hhmm), **over)


def check_out(date: str, hhmm: str, **over: Any) -> AttendanceEventInput:
    return make_event('CHECK_OUT', at(date, hhmm), **over)


def initial_presence(date: str, hhmm: str, **over: Any) -> AttendanceEventInput:
    return check_in(date, hhmm, source='INITIAL_LOCATION_CHECK', classification='INITIAL_PRESENCE', **over)


def copy_of(event: AttendanceEventInput, **over: Any) -> AttendanceEventInput:
    """An (optionally modified) copy of an event; with no overrides it is an identical retry."""
    return replace(event, **over)


def always_active() -> EligibilityTimeline:
    jan_first_2025_ms = int(datetime(2025, 1, 1, tzinfo=utc_timezone.utc).timestamp()) * 1000
    return EligibilityTimeline('PROVISIONED', (EligibilityTransition(jan_first_2025_ms, True),))


ACTIVE_ALWAYS = always_active()
AFTER_D1 = at(D2, '12:00')
AFTER_D2 = at('2026-03-12', '12:00')
_UNSET = object()


def calc(events: list[AttendanceEventInput], as_of_ms: int, **over: Any) -> CalculationResult:
    """Run the engine with the reference defaults (one date D1, ACTIVE_ALWAYS eligibility)."""
    fields: dict[str, Any] = dict(
        employee_uid=EMP, office_id='main', timezone=TZ, dates=[D1], calculation_as_of_ms=as_of_ms, events=events,
        eligibility=ACTIVE_ALWAYS,
    )
    fields.update(over)
    return calculate_daily_attendance(CalculationInput(**fields))


def day(result: CalculationResult, date: str = D1) -> DailyAttendanceSummary:
    return next(summary for summary in result.summaries if summary.date == date)
