"""Mid-day exits for the LIVE bridge (decision D2, 'pairs' mode). See LIVE_MODE_DESIGN.md section 4.2.

When the rule `live_break_mode` is 'pairs', each confirmed outside interval of a closed day becomes an official OUT (the exit) and
IN (the return), written together with the final OUT at day close, so punches are never edited. The official processor then counts
only the time inside, exactly as for an employee who punched out and in by hand. It also still takes off the company's configured
break, as it does for manual pairs; the owner should decide whether both deductions are wanted.

An outside interval counts as a break only when it is confirmed (after the face check, inside the working day), at least
`live_break_min_minutes` long, and lies between the first IN and the final OUT. Anything else stays collapsed (not deducted).
"""
from datetime import date, datetime, timezone as dt_timezone

from apps.auto_attendance.services import aggregation, rules


def pairs_mode() -> bool:
    return rules.get('live_break_mode') == 'pairs'


def _dt(milliseconds: int) -> datetime:
    return datetime.fromtimestamp(milliseconds / 1000, tz=dt_timezone.utc)


def confirmed_breaks(employee, working_date: date, summary, first_in: datetime, last_out: datetime) -> list[tuple[datetime, datetime]] | None:
    """[(exit, return)] in time order, or None when the stored summary no longer matches a fresh calculation (try again later)."""
    calculated = aggregation.calculate_day_result(employee.pk, working_date)
    if calculated is None:
        return None
    result, branch_id = calculated
    if aggregation.summary_fields(result.summaries[0], branch_id)['result_hash'] != summary.result_hash:
        return None
    shortest = rules.get('live_break_min_minutes') * 60_000
    found = []
    for interval in result.intervals:
        start, end = _dt(interval.start_ms), _dt(interval.end_ms)
        if interval.kind != 'OUTSIDE' or interval.tier not in ('CONFIRMED', 'ADMIN') or interval.spans_eligibility_gap:
            continue
        if interval.end_ms - interval.start_ms >= shortest and first_in < start and end < last_out:
            found.append((start, end))
    found.sort()
    return [pair for index, pair in enumerate(found) if index == 0 or pair[0] >= found[index - 1][1]]  # never overlapping
