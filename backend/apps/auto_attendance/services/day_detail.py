"""One employee-day in plain terms: first in, last out, every period inside and outside, and how many times in and out.

Built from the same calculation as the daily summary (so the two always agree) but it also keeps the individual
periods, which the stored summary does not. It carries no coordinates, so it is safe to show to the employee and to
anyone who may manage Smart Geo in scope. Exact locations stay behind the separate evidence permission.
"""
from datetime import date, datetime, timezone as dt_timezone

from apps.auto_attendance.services import aggregation, employee_state
from apps.auto_attendance.services.eligibility import current_row

INSIDE, OUTSIDE = 'INSIDE', 'OUTSIDE'


def _dt(milliseconds: int | None) -> datetime | None:
    return None if milliseconds is None else datetime.fromtimestamp(milliseconds / 1000, tz=dt_timezone.utc)


def _closed_period(interval) -> dict:
    return {
        'kind': INSIDE if interval.kind == 'PRESENCE' else OUTSIDE, 'startAt': _dt(interval.start_ms), 'endAt': _dt(interval.end_ms),
        'seconds': max(0, (interval.end_ms - interval.start_ms) // 1000), 'confidence': interval.tier, 'isOpen': False,
    }


def _open_periods(summary) -> list[dict]:
    """A period that has started and not ended yet (the person is still inside, or is outside right now)."""
    found = []
    if summary.open_presence is not None:
        found.append({'kind': INSIDE, 'startAt': _dt(summary.open_presence.since_ms), 'endAt': None,
                      'seconds': summary.open_presence.elapsed_seconds_in_date, 'confidence': summary.open_presence.basis, 'isOpen': True})
    if summary.open_outside is not None and not summary.day_closed:  # after the last departure of a finished day he simply went home
        found.append({'kind': OUTSIDE, 'startAt': _dt(summary.open_outside.since_ms), 'endAt': None,
                      'seconds': summary.open_outside.elapsed_seconds_in_date, 'confidence': None, 'isOpen': True})
    return found


def _empty(working_date: date, notice: str) -> dict:
    return {
        'workingDate': working_date.isoformat(), 'hasData': False, 'status': 'NO_RECORDED_EVENTS', 'reviewRequired': False,
        'currentState': 'UNKNOWN', 'firstInAt': None, 'lastOutAt': None, 'timesIn': 0, 'timesOut': 0, 'periods': [],
        'totals': {'confirmedSeconds': 0, 'observedSeconds': 0, 'unverifiedSeconds': 0, 'outsideSeconds': 0},
        'officialAttendanceNotice': notice,
    }


def build(employee, working_date: date) -> dict:
    """The day for one employee. `hasData` is False when nothing was recorded (that is not an absence)."""
    row = current_row(employee.pk)
    notice = employee_state.official_notice(row.mode if row else 'shadow')
    calculated = aggregation.calculate_day_result(employee.pk, working_date)
    if calculated is None:
        return _empty(working_date, notice)
    result, branch_id = calculated
    summary = result.summaries[0]
    columns = aggregation.summary_fields(summary, branch_id)
    periods = sorted((_closed_period(i) for i in result.intervals), key=lambda p: p['startAt']) + _open_periods(summary)
    periods.sort(key=lambda p: p['startAt'])
    inside = [p for p in periods if p['kind'] == INSIDE]
    return {
        'workingDate': working_date.isoformat(), 'hasData': bool(periods) or columns['first_observed_at'] is not None,
        'status': summary.status, 'reviewRequired': summary.review_required, 'currentState': summary.presence.state,
        'firstInAt': columns['first_observed_at'], 'lastOutAt': columns['latest_out_at'],
        'timesIn': len(inside), 'timesOut': sum(1 for p in inside if not p['isOpen']), 'periods': periods,
        'totals': {'confirmedSeconds': columns['confirmed_seconds'], 'observedSeconds': columns['observed_seconds'],
                   'unverifiedSeconds': columns['unverified_seconds'], 'outsideSeconds': columns['outside_seconds']},
        'officialAttendanceNotice': notice,
    }
