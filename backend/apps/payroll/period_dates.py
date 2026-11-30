"""Pay sub-periods inside a payroll period, by frequency (pure date arithmetic, no Django)."""
from __future__ import annotations

import calendar
from datetime import date, timedelta

STEP_DAYS = {'weekly': 7, 'biweekly': 14, 'fortnightly': 14, 'daily': 1}


def _month_end(day: date) -> date:
    return day.replace(day=calendar.monthrange(day.year, day.month)[1])


def sub_periods(start: date, end: date, frequency: str) -> list[tuple[date, date]]:
    """Consecutive (start, end) pairs covering start..end inclusive. Monthly periods follow calendar months (the first and
    last may be partial); the others step by a fixed number of days from `start`. The last sub-period is cut at `end`."""
    if end < start:
        raise ValueError('The end date is before the start date.')
    periods = []
    cursor = start
    while cursor <= end:
        if frequency == 'monthly':
            stop = _month_end(cursor)
        elif frequency in STEP_DAYS:
            stop = cursor + timedelta(days=STEP_DAYS[frequency] - 1)
        else:
            raise ValueError(f'Unknown pay frequency "{frequency}".')
        periods.append((cursor, min(stop, end)))
        cursor = min(stop, end) + timedelta(days=1)
    return periods


def remaining_sub_periods(start: date, end: date, frequency: str, current_start: date) -> int:
    """How many sub-periods are left counting the one that contains `current_start` (used by the tax projection)."""
    return sum(1 for _period_start, period_end in sub_periods(start, end, frequency) if period_end >= current_start)
