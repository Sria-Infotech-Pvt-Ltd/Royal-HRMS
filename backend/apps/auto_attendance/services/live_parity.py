"""Parity report (read-only): what the official rules would record from the AUTOMATIC times, set beside what was actually recorded.

The automatic IN/OUT are run through `AttendanceProcessorService`, the one place the Punch Rules, break, grace, late, short-hours and
overtime rules live, so there is no second copy of those policies. Loss of pay per day follows the payroll engine
(absent = 1 day, half day = 0.5, late marks per the Late Mark rule; see apps/payroll/engine/legacy.py, where `lop_for_totals` is mirrored).
"""
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from statistics import median

from django.utils import timezone

from apps.attendance.models import AttendanceAuditLog, AttendanceCorrection, AttendanceLateMarkRules, AttendanceRecord, AttendanceSettings
from apps.attendance.services_attendance import AttendanceProcessorService, _get_settings
from apps.auto_attendance.models import AutoDailyAuthorization, AutoDailySummary
from apps.auto_attendance.services import live_bridge, live_breaks, rules
from apps.auto_attendance.services.errors import AutoApiError

_PRESENT = (AttendanceRecord.STATUS_PRESENT, AttendanceRecord.STATUS_LATE, AttendanceRecord.STATUS_HALF_DAY, AttendanceRecord.STATUS_INCOMPLETE)
_NOT_COMPARABLE = (AttendanceRecord.STATUS_WEEKLY_OFF, AttendanceRecord.STATUS_HOLIDAY, AttendanceRecord.STATUS_ON_LEAVE, AttendanceRecord.STATUS_NOT_EMPLOYED)


def day_lop(status: str) -> Decimal:
    """Loss of pay for one day from its status alone (the late-mark part is a per-period count, see lop_for_totals)."""
    return {AttendanceRecord.STATUS_ABSENT: Decimal('1'), AttendanceRecord.STATUS_HALF_DAY: Decimal('0.5')}.get(status, Decimal('0'))


def late_mark_rule():
    """(late marks per LOP day, LOP per trigger) from the saved Late Mark rule; (0, 0) when late-mark LOP is off. Mirrors the payroll engine."""
    base = AttendanceSettings.objects.select_related('late_mark_rules').filter(is_active=True).first()
    rule = getattr(base, 'late_mark_rules', None) if base else None
    if not rule or rule.late_marks_per_lop <= 0:
        return 0, Decimal('0')
    return rule.late_marks_per_lop, (Decimal('1') if rule.lop_deduction_unit == AttendanceLateMarkRules.LOP_UNIT_FULL_DAY else Decimal('0.5'))


def lop_for_totals(absent: int, half: int, late_marks: int, per_lop: int, unit: Decimal) -> Decimal:
    """absent + 0.5 x half days + (late marks // per_lop) x unit: the payroll engine's formula (without approved-leave LOP)."""
    late_part = Decimal(late_marks // per_lop) * unit if per_lop else Decimal('0')
    return Decimal(absent) + Decimal(half) * Decimal('0.5') + late_part


def _local_time(moment) -> time | None:
    return None if moment is None else timezone.localtime(moment).time().replace(microsecond=0)


def simulate(summary: AutoDailySummary, authorization, cfg) -> dict:
    """The record the official rules would build from the automatic times of this day."""
    if summary.first_verified_in_at is None or authorization is None or summary.review_required:
        return AttendanceProcessorService.evaluate_times(None, None, cfg)
    first_in = _local_time(live_bridge._official_in_time(summary, authorization, summary.working_date))
    exited = summary.latest_out_at is not None and (summary.result.get('presence') or {}).get('state') != 'INSIDE'
    if not exited:   # still inside or never exited: an open session, as a live punch-in without a punch-out
        return AttendanceProcessorService._result_from_totals(first_in, None, 0, True, False, cfg)
    last_out = _local_time(summary.latest_out_at)
    result = AttendanceProcessorService.evaluate_times(first_in, last_out, cfg)
    if live_breaks.pairs_mode() and summary.outside_seconds and last_out and last_out > first_in:
        # break pairs are written as official punches, so the official day does not count the outside time either
        anchor = date(2000, 1, 3)
        span = int((datetime.combine(anchor, last_out) - datetime.combine(anchor, first_in)).total_seconds() / 60)
        return AttendanceProcessorService._result_from_totals(first_in, last_out, max(0, span - summary.outside_seconds // 60), False, True, cfg)
    return result


def _gap(a, b) -> int | None:
    return None if a is None or b is None else abs(int(a) - int(b))


def _row(summary, record, simulated, tolerance: int) -> dict:
    official_status = record.status if record else None
    worked_gap, ot_gap = _gap(simulated['total_working_minutes'], record.total_working_minutes) if record else None, \
        _gap(simulated['overtime_minutes'], record.overtime_minutes) if record else None
    return {
        'employeeId': str(summary.employee_id), 'date': summary.working_date.isoformat(), 'reviewRequired': summary.review_required,
        'autoStatus': simulated['status'], 'officialStatus': official_status,
        'statusMatch': (simulated['status'] in _PRESENT) == (official_status in _PRESENT),
        'exactStatusMatch': simulated['status'] == official_status,
        'autoLate': simulated['is_late'], 'officialLate': bool(record and record.is_late),
        'lateMatch': simulated['is_late'] == bool(record and record.is_late),
        'autoLop': str(day_lop(simulated['status'])), 'officialLop': str(day_lop(official_status or AttendanceRecord.STATUS_ABSENT)),
        'lopMatch': day_lop(simulated['status']) == day_lop(official_status or AttendanceRecord.STATUS_ABSENT),
        'workedGapMinutes': worked_gap, 'overtimeGapMinutes': ot_gap,
        'workedMatch': worked_gap is not None and worked_gap <= tolerance, 'overtimeMatch': ot_gap is not None and ot_gap <= tolerance,
        'autoOvertimeMinutes': simulated['overtime_minutes'], 'officialOvertimeMinutes': record.overtime_minutes if record else None,
    }


def manually_adjusted_days(start: date, end: date) -> set:
    """{(employee_id, date)} where a person, not the punch clock, shaped the official day: an approved correction, an HR edit or an import."""
    pairs = set(AttendanceCorrection.objects.filter(status=AttendanceCorrection.STATUS_APPROVED, date__gte=start, date__lte=end).values_list('employee_id', 'date'))
    pairs |= set(AttendanceAuditLog.objects.filter(
        event__in=[AttendanceAuditLog.EVENT_MANUALLY_EDITED, AttendanceAuditLog.EVENT_IMPORTED], date__gte=start, date__lte=end,
    ).values_list('employee_id', 'date'))
    return pairs


def leave_lop_by_employee(start: date, end: date) -> tuple[dict, int]:
    """Approved leave loss of pay for requests that lie fully inside [start, end]. It is the same on both sides of the comparison
    (it comes from the leave, not from punches). Requests only partly inside the range are left out and counted, because payroll
    prorates them by working days (apps/payroll/engine/legacy.py `_approved_leave_lop_by_employee`) and this report does not copy that."""
    from apps.hrms.models import LeaveRequest, REQ_APPROVED

    totals: dict = defaultdict(Decimal)
    partial = 0
    for leave in LeaveRequest.objects.filter(status=REQ_APPROVED, start_date__lte=end, end_date__gte=start):
        if leave.start_date < start or leave.end_date > end:
            partial += 1
            continue
        lop = Decimal(leave.total_days) if leave.is_lwp else Decimal(leave.lop_days)
        if lop > 0:
            totals[str(leave.employee_id)] += lop
    return totals, partial


def _percent(rows: list, key: str) -> float | None:
    return round(100 * sum(1 for row in rows if row[key]) / len(rows), 1) if rows else None


def _employee_totals(rows: list, per_lop: int, unit: Decimal, leave_lop: dict | None = None) -> list:
    leave_lop = leave_lop or {}
    grouped = defaultdict(lambda: {'official': [0, 0, 0], 'auto': [0, 0, 0]})
    for row in rows:
        for side, status, late in (('official', row['officialStatus'], row['officialLate']), ('auto', row['autoStatus'], row['autoLate'])):
            counts = grouped[row['employeeId']][side]
            counts[0] += status in (None, AttendanceRecord.STATUS_ABSENT)
            counts[1] += status == AttendanceRecord.STATUS_HALF_DAY
            counts[2] += status == AttendanceRecord.STATUS_LATE
    totals = []
    for employee_id, sides in sorted(grouped.items()):
        official, auto = lop_for_totals(*sides['official'], per_lop, unit), lop_for_totals(*sides['auto'], per_lop, unit)
        leave = leave_lop.get(employee_id, Decimal('0'))
        totals.append({'employeeId': employee_id, 'officialLopDays': str(official), 'autoLopDays': str(auto),
                       'approvedLeaveLopDays': str(leave), 'officialTotalLopDays': str(official + leave), 'autoTotalLopDays': str(auto + leave),
                       'officialLateMarks': sides['official'][2], 'autoLateMarks': sides['auto'][2]})
    return totals


def parity_report(start: date, end: date, branch_id=None) -> dict:
    if end < start or (end - start) > timedelta(days=rules.get('parity_max_days')):
        raise AutoApiError('INVALID_RANGE', f'Choose a range of at most {rules.get('parity_max_days')} days.', 400)
    tolerance = rules.get('parity_tolerance_minutes')
    cfg = _get_settings()
    summaries = AutoDailySummary.objects.filter(working_date__gte=start, working_date__lte=end)
    if branch_id is not None:
        summaries = summaries.filter(branch_id=branch_id)
    records = {(r.employee_id, r.date): r for r in AttendanceRecord.objects.filter(date__gte=start, date__lte=end)}
    authorizations = {(a.employee_id, a.working_date): a for a in AutoDailyAuthorization.objects.filter(working_date__gte=start, working_date__lte=end, face_verified=True)}
    adjusted = manually_adjusted_days(start, end)
    rows = []
    for summary in summaries.order_by('working_date', 'employee__full_name'):
        record = records.get((summary.employee_id, summary.working_date))
        if record is not None and record.status in _NOT_COMPARABLE:
            continue
        simulated = simulate(summary, authorizations.get((summary.employee_id, summary.working_date)), cfg)
        row = _row(summary, record, simulated, tolerance)
        row['manuallyAdjusted'] = (summary.employee_id, summary.working_date) in adjusted
        rows.append(row)
    per_lop, unit = late_mark_rule()
    leave_lop, partial_leaves = leave_lop_by_employee(start, end)
    untouched = [row for row in rows if not row['manuallyAdjusted']]
    both = [row for row in rows if row['workedGapMinutes'] is not None]
    gaps = [row['workedGapMinutes'] for row in both]
    return {
        'from': start.isoformat(), 'to': end.isoformat(), 'days': len(rows), 'toleranceMinutes': tolerance,
        'presenceMatchPercent': _percent(rows, 'statusMatch'), 'exactStatusMatchPercent': _percent(rows, 'exactStatusMatch'),
        'lateMarkMatchPercent': _percent(rows, 'lateMatch'), 'lopDayMatchPercent': _percent(rows, 'lopMatch'),
        'workedTimeMatchPercent': _percent(both, 'workedMatch'), 'overtimeMatchPercent': _percent(both, 'overtimeMatch'),
        'workedGapMedianMinutes': median(gaps) if gaps else None, 'workedGapMaxMinutes': max(gaps, default=None),
        'reviewDays': sum(1 for row in rows if row['reviewRequired']),
        'manuallyAdjustedDays': len(rows) - len(untouched), 'presenceMatchPercentExcludingAdjusted': _percent(untouched, 'statusMatch'),
        'partialLeaveRequestsLeftOut': partial_leaves,
        'lateMarksPerLop': per_lop, 'employeeTotals': _employee_totals(rows, per_lop, unit, leave_lop)[:500], 'rows': rows,
        'note': ('Automatic times are run through the official rules. Days a person shaped (approved correction, HR edit, import) are flagged manuallyAdjusted. '
                 'Approved-leave LOP is added to both sides of each employee total; leave requests only partly inside the range are left out and counted.'),
    }
