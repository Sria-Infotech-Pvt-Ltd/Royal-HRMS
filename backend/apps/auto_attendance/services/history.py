"""Smart Geo Attendance History: the day (with breaks and events) and the month, on top of the existing calculation.

No second calculation: the day comes from `aggregation.calculate_day_result` (the engine), the month from the stored
`AutoDailySummary` rows (one query) plus ONE query for the month's event times. Rules and totals live in `history_metrics`.
Smart Geo only: official punches (AttendancePunch / AttendanceRecord) are never read or written here.
"""
import calendar
from collections import defaultdict
from dataclasses import asdict
from datetime import date
from zoneinfo import ZoneInfo

from django.utils import timezone

from apps.auto_attendance.calc.local_time import day_bounds
from apps.auto_attendance.models import AutoAttendanceEvent, AutoDailySummary, AutoRejectedEvent
from apps.auto_attendance.services import aggregation, employee_state, history_events, history_metrics as metrics, rules
from apps.auto_attendance.services.eligibility import current_row
from apps.auto_attendance.services.errors import AutoApiError
from apps.branch.models import Branch

MAX_LOOKBACK_MONTHS = 24


def _month_index(year: int, month: int) -> int:
    return year * 12 + month


def _invalid(message: str) -> AutoApiError:
    return AutoApiError('INVALID_DATE', message, 400)


def parse_day(raw: str | None) -> date:
    """`date=YYYY-MM-DD`, not in the future, not older than the lookback window."""
    try:
        day = date.fromisoformat(raw or '')
    except ValueError:
        raise _invalid('A date in YYYY-MM-DD format is required.')
    today = timezone.localdate()
    if day > today:
        raise _invalid('The date cannot be in the future.')
    if _month_index(today.year, today.month) - _month_index(day.year, day.month) > MAX_LOOKBACK_MONTHS:
        raise _invalid(f'History is available for the last {MAX_LOOKBACK_MONTHS} months.')
    return day


def parse_month(raw_year: str | None, raw_month: str | None) -> tuple[int, int]:
    try:
        year, month = int(raw_year or ''), int(raw_month or '')
    except ValueError:
        raise _invalid('year (YYYY) and month (1-12) are required.')
    if not (1 <= month <= 12 and 1900 <= year <= 9999):
        raise _invalid('year (YYYY) and month (1-12) are required.')
    today = timezone.localdate()
    if _month_index(year, month) > _month_index(today.year, today.month):
        raise _invalid('The month cannot be in the future.')
    if _month_index(today.year, today.month) - _month_index(year, month) > MAX_LOOKBACK_MONTHS:
        raise _invalid(f'History is available for the last {MAX_LOOKBACK_MONTHS} months.')
    return year, month


def _rejected_count(employee_id, working_date: date, timezone_name: str) -> int:
    start_ms, end_ms = day_bounds(working_date.isoformat(), timezone_name)
    return AutoRejectedEvent.objects.filter(employee_id=employee_id, detected_at_ms__gte=start_ms, detected_at_ms__lt=end_ms).count()


def _clip_pieces(result, summary) -> tuple[list[tuple[int, int]], tuple[int, int] | None]:
    """(break pieces inside the attendance window, the window). A break needs a stay before and after it on the same date."""
    start, end = summary.day_start_ms, summary.day_end_ms
    stays = [(max(i.start_ms, start), min(i.end_ms, end)) for i in result.intervals if i.kind == 'PRESENCE' and min(i.end_ms, end) > max(i.start_ms, start)]
    if summary.open_presence is not None:
        begin = max(summary.open_presence.since_ms, start)
        stays.append((begin, begin + summary.open_presence.elapsed_seconds_in_date * 1000))
    if not stays:
        return [], None
    window = (min(s for s, _ in stays), max(e for _, e in stays))
    pieces = [(max(i.start_ms, window[0]), min(i.end_ms, window[1])) for i in result.intervals if i.kind == 'OUTSIDE']
    return sorted(p for p in pieces if p[1] > p[0]), window


def _breaks(result, summary, zone: ZoneInfo) -> list[dict]:
    pieces, window = _clip_pieces(result, summary)
    rows = [{'breakNumber': number, 'breakStart': metrics.iso_ms(start, zone), 'breakEnd': metrics.iso_ms(end, zone),
             'durationMinutes': (end - start) // 60000, 'durationSeconds': (end - start) // 1000, 'status': 'COMPLETED'}
            for number, (start, end) in enumerate(pieces, start=1)]
    ongoing = summary.open_outside
    if ongoing is not None and not summary.day_closed and window is not None:
        seconds = ongoing.elapsed_seconds_in_date
        rows.append({'breakNumber': len(rows) + 1, 'breakStart': metrics.iso_ms(ongoing.since_ms, zone), 'breakEnd': None,
                     'durationMinutes': seconds // 60, 'durationSeconds': seconds, 'status': 'ONGOING'})
    return rows


def _branch(branch_id) -> dict | None:
    name = Branch.objects.filter(pk=branch_id).values_list('branch_name', flat=True).first() if branch_id is not None else None
    return None if name is None else {'id': str(branch_id), 'name': name}


def _empty_day(working_date: date, notice: str, rejected: int, timezone_name: str) -> dict:
    zero = {'presence': 0, 'breaks': 0, 'duration': 0, 'net': 0}
    status = 'REJECTED' if rejected else metrics.NO_EVENTS
    return {
        'date': working_date.isoformat(), 'timezone': timezone_name, 'branch': None, 'hasData': False, 'isProvisional': False,
        'summary': {
            'firstCheckIn': None, 'lastCheckOut': None, 'totalDurationMinutes': 0, 'totalDurationSeconds': zero['duration'],
            'totalBreakMinutes': 0, 'totalBreakSeconds': 0, 'netWorkingMinutes': 0, 'netWorkingSeconds': 0, 'presenceMinutes': 0, 'presenceSeconds': 0, 'breaksIncludedInNet': True, 'breakCount': 0, 'arrivalCount': 0, 'departureCount': 0,
            'status': status, 'engineStatus': metrics.NO_EVENTS, 'verificationStatus': 'UNVERIFIED', 'reviewRequired': False,
            'reviewReasons': [], 'dailyVerificationMissing': False, 'currentState': 'UNKNOWN', 'carriedOverFromPreviousDay': False, 'continuesToNextDay': False, 'issues': [],
            'rejectedEventCount': rejected,
        },
        'breaks': [], 'events': [], 'officialAttendanceNotice': notice,
    }


def build_day(employee, working_date: date) -> dict:
    """One employee-day. Same engine result as the daily summary; breaks and events are read from that same result."""
    row = current_row(employee.pk)
    notice = employee_state.official_notice(row.mode if row else 'shadow')
    calculated = aggregation.calculate_day_result(employee.pk, working_date)
    default_zone = rules.get('default_timezone')
    if calculated is None:
        return _empty_day(working_date, notice, _rejected_count(employee.pk, working_date, default_zone), default_zone)
    result, branch_id = calculated
    summary = result.summaries[0]
    payload = asdict(summary)
    zone = ZoneInfo(summary.timezone)
    rows = history_events.load_rows(employee.pk, working_date, branch_id)
    rejected = _rejected_count(employee.pk, working_date, summary.timezone)
    if not rows and summary.status == metrics.NO_EVENTS:
        return _empty_day(working_date, notice, rejected, summary.timezone)
    used = {i.start_event_id for i in result.intervals} | {i.end_event_id for i in result.intervals}
    if summary.open_presence is not None:
        used.add(summary.open_presence.start_event_id)
    breaks = _breaks(result, summary, zone)
    sequence = [(r['event_type'], r['detected_at']) for r in rows]
    block = metrics.summary_block(payload, sequence, zone, sum(1 for b in breaks if b['status'] == 'COMPLETED'), rejected_count=rejected)
    return {
        'date': working_date.isoformat(), 'timezone': summary.timezone, 'branch': _branch(branch_id), 'hasData': True,
        'isProvisional': not summary.day_closed, 'summary': block, 'breaks': breaks,
        'events': history_events.sanitize(rows, used, payload.get('first_verified_in_ms'), zone), 'officialAttendanceNotice': notice,
    }


def _month_events(employee_id, first: date, last: date) -> dict:
    """date -> [(branch_id, type, detected_at)] for the month in ONE query (times only, nothing sensitive)."""
    grouped = defaultdict(list)
    rows = AutoAttendanceEvent.objects.filter(employee_id=employee_id, working_date__range=(first, last)).order_by('detected_at', 'id')
    for working_date, branch_id, kind, detected_at in rows.values_list('working_date', 'branch_id', 'event_type', 'detected_at'):
        grouped[working_date].append((branch_id, kind, detected_at))
    return grouped


def _month_day(employee, row: dict, events: list) -> dict:
    """One month row. Clean finished days come from the stored result; anything else uses the day service so numbers always match."""
    payload = row['result']
    if not metrics.is_clean(payload):
        day = build_day(employee, row['working_date'])
        block = day['summary']
        return _month_item(row['working_date'], block, day['isProvisional'])
    zone = ZoneInfo(payload['timezone'])
    sequence = [(kind, at) for branch_id, kind, at in events if branch_id == row['branch_id']]
    block = metrics.summary_block(payload, sequence, zone, metrics.count_transitions_out_in(sequence))
    return _month_item(row['working_date'], block, False)


def _month_item(working_date: date, block: dict, is_provisional: bool) -> dict:
    return {
        'date': working_date.isoformat(), 'firstCheckIn': block['firstCheckIn'], 'lastCheckOut': block['lastCheckOut'],
        'totalDurationMinutes': block['totalDurationMinutes'], 'totalBreakMinutes': block['totalBreakMinutes'],
        'netWorkingMinutes': block['netWorkingMinutes'], 'netWorkingSeconds': block['netWorkingSeconds'],
        'presenceMinutes': block['presenceMinutes'], 'breaksIncludedInNet': True,
        'totalBreakSeconds': block['totalBreakSeconds'], 'breakCount': block['breakCount'], 'arrivalCount': block['arrivalCount'],
        'departureCount': block['departureCount'], 'status': block['status'],
        'verificationStatus': block['verificationStatus'], 'isProvisional': is_provisional, 'issues': block['issues'],
        'reviewReasons': block['reviewReasons'], 'dailyVerificationMissing': block['dailyVerificationMissing'],
    }


def build_month(employee, year: int, month: int, *, branch_id=None) -> dict:
    """Days with data in one month, ordered by date. Bounded: one summary query + one event query (+ recalculation of open/odd days)."""
    first, last = date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])
    queryset = AutoDailySummary.objects.filter(employee=employee, working_date__range=(first, last)).exclude(status=metrics.NO_EVENTS)
    if branch_id is not None:
        queryset = queryset.filter(branch_id=branch_id)
    summaries = list(queryset.order_by('working_date').values('working_date', 'branch_id', 'result'))
    events = _month_events(employee.pk, first, last) if summaries else {}
    days = [_month_day(employee, item, events.get(item['working_date'], [])) for item in summaries]
    zone_name = summaries[0]['result']['timezone'] if summaries else rules.get('default_timezone')
    net = sum(d['netWorkingSeconds'] for d in days)
    breaks = sum(d['totalBreakSeconds'] for d in days)
    return {
        'year': year, 'month': month, 'timezone': zone_name, 'days': days,
        'totals': {'daysWithData': len(days), 'totalNetWorkingMinutes': net // 60, 'totalBreakMinutes': breaks // 60,
                   'totalNetWorkingSeconds': net, 'totalBreakSeconds': breaks},
    }
