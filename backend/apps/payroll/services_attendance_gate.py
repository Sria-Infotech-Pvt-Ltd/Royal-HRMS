"""
Payroll attendance gate (controlled override).

* Gaps — working days with no attendance and incomplete records (see
  views.cycles.attendance_gaps) — are counted for the cycle's payroll-eligible
  employees only: the Process Payroll population that has a salary revision.
* While gaps exist, the final attendance approval and payroll computation are
  refused unless an authorised HR / System Admin user recorded an override
  with a reason. Nothing is marked absent and no LOP is applied.
* Every approval and override stores a fingerprint of the cycle's attendance
  (records and approved leave). When attendance changes afterwards, approvals
  and the override no longer match it: they are invalidated — the cycle goes
  back to Attendance Pending and must be approved again.

Everything is recorded in the existing AuditLog (module 'payroll', object_id =
cycle id); no extra tables or columns.
"""
from __future__ import annotations

import hashlib
import logging

from django.db import transaction

from apps.accounts.models import AuditLog
from apps.payroll.models import ManagerAttendanceApproval, PayrollCycle

logger = logging.getLogger(__name__)

ACTION_OVERRIDE = 'payroll_attendance_override'
ACTION_INVALIDATED = 'payroll_attendance_approvals_invalidated'
# Audit actions that record an approval / override against the current attendance.
FINGERPRINTED_ACTIONS = (
    'payroll_attendance_l1_approved', 'payroll_attendance_l1_complete',
    'payroll_attendance_l2_approved', ACTION_OVERRIDE,
)
# Cycles whose approvals can still be invalidated. Later stages (payslips
# published, paid, closed) are finalized and never reopened here.
INVALIDATABLE_STATUSES = (
    PayrollCycle.STATUS_ATTENDANCE_PENDING, PayrollCycle.STATUS_ATTENDANCE_APPROVED,
    PayrollCycle.STATUS_PAYSLIPS_GENERATED,
)
OVERRIDE_STATUSES = INVALIDATABLE_STATUSES
# Send Payroll Reminder: only before payroll is processed.
REMINDER_STATUSES = (PayrollCycle.STATUS_ATTENDANCE_PENDING, PayrollCycle.STATUS_ATTENDANCE_APPROVED)
MIN_REASON_LENGTH = 10


class AttendanceGateBlocked(Exception):
    def __init__(self, message: str, gate: dict):
        super().__init__(message)
        self.message, self.gate = message, gate


# ── Population, gaps, fingerprint ────────────────────────────────────────────

def payroll_population(cycle) -> list:
    """Payroll-eligible employees of the cycle (its branch): the Process Payroll
    population — not paid in an overlapping cycle, employed during the cycle —
    with a salary revision in force on the cycle end date."""
    from apps.payroll.services_salary_components import applicable_configs
    from apps.payroll.views.cycles import _eligible_employees_qs
    employees = list(_eligible_employees_qs(cycle).order_by('full_name'))
    configs = applicable_configs([e.id for e in employees], cycle.cycle_end)
    return [e for e in employees if e.id in configs]


def cycle_gaps(cycle, employees=None) -> list:
    from apps.payroll.views.cycles import attendance_gaps
    return attendance_gaps(cycle, payroll_population(cycle) if employees is None else employees)


def gap_totals(gaps) -> dict:
    return {
        'employees': len(gaps),
        'missing_days': sum(g['missing_count'] for g in gaps),
        'incomplete_days': sum(g['incomplete_count'] for g in gaps),
    }


def attendance_fingerprint(cycle) -> str:
    """Hash of the attendance payroll and the gap check read for this cycle: the
    cycle's employees (its branch), their attendance records (status, punches,
    late excused), their approved leave, their effective weekly offs and the
    holiday calendar of their branches in the cycle. Salary assignments do not
    change it — they are not attendance.

    Any future attendance source payroll reads for the cycle (e.g. an imported
    monthly attendance summary) must be added here, so a change to it resets
    approvals like a change to daily records does."""
    from core.cache_service import HolidayCacheService
    from apps.attendance.models import AttendanceRecord
    from apps.hrms.models import REQ_APPROVED, LeaveRequest
    from apps.payroll.services_payroll_approval import cycle_population
    from apps.payroll.views.cycles import weekly_offs_bulk
    employees = sorted(cycle_population(cycle), key=lambda e: str(e.id))
    ids = [str(e.id) for e in employees]
    h = hashlib.sha256()
    h.update(('|'.join(ids)).encode())
    # Weekly offs (employee assignments, else the company default) and holidays.
    offs = weekly_offs_bulk(employees, cycle.cycle_start, cycle.cycle_end)
    for e in employees:
        h.update(repr((str(e.id), sorted((d.isoformat(), tuple(sorted(v))) for d, v in offs[e.id].items()))).encode())
    for branch in sorted({e.branch or '' for e in employees}):
        dates = HolidayCacheService.get_holiday_dates(cycle.cycle_start, cycle.cycle_end, branch)
        h.update(repr((branch, sorted(d.isoformat() for d in dates))).encode())
    for row in (AttendanceRecord.objects
                .filter(employee_id__in=ids, date__range=(cycle.cycle_start, cycle.cycle_end))
                .order_by('employee_id', 'date')
                .values_list('employee_id', 'date', 'status', 'first_punch_in', 'last_punch_out', 'late_excused')):
        h.update(repr(row).encode())
    for row in (LeaveRequest.objects
                .filter(employee_id__in=ids, status=REQ_APPROVED,
                        start_date__lte=cycle.cycle_end, end_date__gte=cycle.cycle_start)
                .order_by('id')
                .values_list('id', 'start_date', 'end_date', 'duration', 'leave_type', 'is_lwp', 'lop_days',
                             'cancellation_status')):
        h.update(repr(row).encode())
    return h.hexdigest()


def pending_corrections(cycle, employees) -> list:
    """Attendance correction requests and late-arrival justifications of the cycle's payroll
    employees, dated in the cycle and not yet decided (awaiting L1 / L2, or sent back for
    resubmission) — payroll would change once they are decided. One query."""
    from apps.attendance.models import AttendanceCorrection
    if not employees:
        return []
    by_emp: dict = {}
    for r in (AttendanceCorrection.objects
              .filter(employee_id__in=[e.id for e in employees], date__range=(cycle.cycle_start, cycle.cycle_end),
                      status__in=(AttendanceCorrection.STATUS_PENDING, AttendanceCorrection.STATUS_L2_PENDING,
                                  AttendanceCorrection.STATUS_RESUBMIT))
              .order_by('date').values('employee_id', 'employee__employee_id', 'employee__full_name', 'date', 'kind')):
        row = by_emp.setdefault(r['employee_id'], {
            'employee_uuid': str(r['employee_id']), 'employee_id': r['employee__employee_id'] or '',
            'full_name': r['employee__full_name'] or '', 'pending_count': 0, 'dates': []})
        row['pending_count'] += 1
        row['dates'].append(r['date'].isoformat())
    return sorted(by_emp.values(), key=lambda g: g['full_name'])


def snapshot(cycle) -> dict:
    """Gaps, pending correction requests, totals and fingerprint for the cycle as it is now
    (one population load)."""
    employees = payroll_population(cycle)
    gaps = cycle_gaps(cycle, employees)
    pending = pending_corrections(cycle, employees)
    # A payroll-days override replaces that employee's attendance-based LOP, so their
    # missing / incomplete days and pending corrections no longer block payroll.
    from apps.payroll.models import PayrollDaysOverride
    covered = {str(i) for i in PayrollDaysOverride.objects.filter(cycle=cycle).values_list('employee_id', flat=True)}
    if covered:
        gaps = [g for g in gaps if g['employee_uuid'] not in covered]
        pending = [p for p in pending if p['employee_uuid'] not in covered]
    totals = {**gap_totals(gaps), 'pending_corrections': sum(p['pending_count'] for p in pending)}
    return {'gaps': gaps, 'pending': pending, 'totals': totals, 'fingerprint': attendance_fingerprint(cycle),
            'employee_ids': [e.id for e in employees]}


def _blocking(snap: dict) -> bool:
    """Missing / incomplete attendance, or undecided correction requests."""
    return bool(snap['gaps'] or snap.get('pending'))


def audit_payload(snap: dict) -> dict:
    """What an approval / override audit entry records about attendance."""
    return {'attendance_fingerprint': snap['fingerprint'], 'attendance_gaps': snap['totals']}


# ── Current approval round ───────────────────────────────────────────────────

def _cycle_logs(cycle):
    return AuditLog.objects.filter(module='payroll', object_id=str(cycle.pk))


def _round_logs(cycle):
    """Audit entries since the last invalidation (the current approval round)."""
    logs = _cycle_logs(cycle)
    last_reset = logs.filter(action=ACTION_INVALIDATED).order_by('-created_at').values_list('created_at', flat=True).first()
    return logs.filter(created_at__gt=last_reset) if last_reset else logs


def _has_approval_state(cycle) -> bool:
    return bool(
        cycle.status != PayrollCycle.STATUS_ATTENDANCE_PENDING
        or cycle.attendance_approved_by_l1_id or cycle.attendance_approved_by_l2_id
        or ManagerAttendanceApproval.objects.filter(cycle=cycle, approved_at__isnull=False).exists()
        or _round_logs(cycle).filter(action=ACTION_OVERRIDE).exists()
    )


def refresh(cycle, request=None, snap=None) -> bool:
    """Invalidate the cycle's approvals and override when attendance changed
    since they were given. Returns True when they were invalidated (the cycle
    is back to Attendance Pending). Approvals given before this check existed
    carry no fingerprint and are left as they are."""
    if cycle.status not in INVALIDATABLE_STATUSES:
        return False
    recorded = {
        (c or {}).get('attendance_fingerprint')
        for c in _round_logs(cycle).filter(action__in=FINGERPRINTED_ACTIONS).values_list('changes', flat=True)
    } - {None}
    if not recorded or not _has_approval_state(cycle):
        return False
    current = (snap or {}).get('fingerprint') or attendance_fingerprint(cycle)
    if recorded == {current}:
        return False
    invalidate(cycle, request=request, reason='attendance_changed')
    return True


def invalidate(cycle, request=None, reason='attendance_changed') -> None:
    from core.responses import get_client_ip
    with transaction.atomic():
        locked = PayrollCycle.objects.select_for_update().get(pk=cycle.pk)
        previous = locked.status
        ManagerAttendanceApproval.objects.filter(cycle=locked).update(approved_at=None, self_approved_at=None)
        locked.attendance_approved_by_l1 = None
        locked.attendance_l1_approved_at = None
        locked.attendance_approved_by_l2 = None
        locked.attendance_l2_approved_at = None
        locked.hr_self_approved_at = None
        locked.status = PayrollCycle.STATUS_ATTENDANCE_PENDING
        locked.save(update_fields=[
            'attendance_approved_by_l1', 'attendance_l1_approved_at', 'attendance_approved_by_l2',
            'attendance_l2_approved_at', 'hr_self_approved_at', 'status', 'updated_at',
        ])
        AuditLog.objects.create(
            user=getattr(request, 'user', None) if request and request.user.is_authenticated else None,
            action=ACTION_INVALIDATED, module='payroll', object_id=str(locked.pk),
            changes={'reason': reason, 'previous_status': previous},
            branch=locked.branch.branch_name if locked.branch else '',
            ip_address=get_client_ip(request) if request else None,
        )
    for field in ('status', 'attendance_approved_by_l1_id', 'attendance_l1_approved_at', 'attendance_approved_by_l2_id',
                  'attendance_l2_approved_at', 'hr_self_approved_at'):
        setattr(cycle, field, getattr(locked, field))
    logger.info('Cycle %s: attendance approvals invalidated (%s), was %s', cycle.pk, reason, previous)
    try:
        from apps.payroll.notifications import notify_l1_approval_required
        notify_l1_approval_required(cycle)
    except Exception:
        logger.exception('Failed to notify approvers after invalidation of cycle %s', cycle.pk)


# ── Override and gate ────────────────────────────────────────────────────────

def current_override(cycle, fingerprint: str | None = None, totals: dict | None = None):
    """The override of the current round that still matches the attendance, or
    None. It also lapses when more gaps exist than were overridden (e.g. a
    salary was assigned to another employee with missing attendance)."""
    log = (_round_logs(cycle).filter(action=ACTION_OVERRIDE).select_related('user')
           .order_by('-created_at').first())
    if log is None:
        return None
    changes = log.changes or {}
    if fingerprint and changes.get('attendance_fingerprint') != fingerprint:
        return None
    covered = changes.get('attendance_gaps') or {}
    if totals and any(totals.get(k, 0) > covered.get(k, 0)
                      for k in ('employees', 'missing_days', 'incomplete_days', 'pending_corrections')):
        return None
    return log


def last_invalidation(cycle):
    return _cycle_logs(cycle).filter(action=ACTION_INVALIDATED).order_by('-created_at').first()


def can_override(user, cycle) -> bool:
    from core.permissions import has_perm
    from apps.payroll.services_payroll_approval import cycle_in_scope
    return bool(user and user.is_authenticated and has_perm(user, 'payroll.edit') and cycle_in_scope(user, cycle))


def gate_status(cycle, snap: dict, user=None) -> dict:
    """What the Approval step shows: totals, whether final approval / processing
    is blocked, the active override and the last invalidation."""
    override = current_override(cycle, snap['fingerprint'], snap['totals'])
    inval = last_invalidation(cycle)
    has_gaps = _blocking(snap)
    return {
        **snap['totals'],
        'has_gaps': has_gaps,
        'blocked': has_gaps and override is None,
        'can_override': bool(user and has_gaps and override is None and cycle.status in OVERRIDE_STATUSES
                             and can_override(user, cycle)),
        # Send Payroll Reminder (payroll run): same access, before payroll is processed.
        'can_send_reminder': bool(user and cycle.status in REMINDER_STATUSES and can_override(user, cycle)),
        'pending': snap.get('pending', []),
        'override': None if override is None else {
            'by': (override.user.full_name or override.user.email) if override.user else None,
            'at': override.created_at.isoformat(),
            'reason': (override.changes or {}).get('reason', ''),
            **((override.changes or {}).get('attendance_gaps') or {}),
        },
        'last_invalidated_at': inval.created_at.isoformat() if inval else None,
    }


def blocked_message(totals: dict, action: str) -> str:
    parts = []
    if totals.get('missing_days') or totals.get('incomplete_days'):
        parts.append(f"{totals['employees']} employee(s) have {totals['missing_days']} working day(s) without "
                     f"attendance and {totals['incomplete_days']} incomplete record(s)")
    if totals.get('pending_corrections'):
        parts.append(f"{totals['pending_corrections']} attendance correction / late-arrival request(s) for this "
                     'period are still awaiting a decision')
    return (f"{action} is blocked: {'; '.join(parts)}. Correct or decide them in Attendance, or an authorised "
            'HR / System Admin user can override with a reason.')


def check_gate(cycle, snap: dict, action: str) -> None:
    """Raise AttendanceGateBlocked when gaps exist and no valid override is recorded."""
    if _blocking(snap) and current_override(cycle, snap['fingerprint'], snap['totals']) is None:
        raise AttendanceGateBlocked(blocked_message(snap['totals'], action),
                                    {**snap['totals'], 'attendance_gaps': snap['gaps'],
                                     'pending_corrections': snap.get('pending', [])})


def record_override(cycle, user, reason: str, snap: dict, request=None) -> AuditLog:
    from core.responses import get_client_ip
    return AuditLog.objects.create(
        user=user, action=ACTION_OVERRIDE, module='payroll', object_id=str(cycle.pk),
        changes={
            'reason': reason, **audit_payload(snap),
            'employees': [{'employee_id': g['employee_id'], 'missing_days': g['missing_count'],
                           'incomplete_days': g['incomplete_count']} for g in snap['gaps']],
            'pending_corrections': [{'employee_id': p['employee_id'], 'dates': p['dates']}
                                    for p in snap.get('pending', [])],
        },
        branch=cycle.branch.branch_name if cycle.branch else '',
        ip_address=get_client_ip(request) if request else None,
    )
