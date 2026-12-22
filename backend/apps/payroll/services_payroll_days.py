"""
Payroll Days — HR's manual payroll LOP / pay days per employee per cycle.

* The override REPLACES the LOP calculated from attendance, leave and late marks
  (never added to it); days not employed stay as they are. HR enters either LOP
  days or Pay Days (half-day steps, 0 .. eligible days). Pay Days are turned into
  LOP at processing against the eligible days then (a corrected joining date is
  honoured; out of range → that employee is not processed, with the reason).
* Day basis: the branch's existing Salary Days Basis — nothing new.
* Saved in PayrollDaysOverride, so it exists before processing and survives Recompute.
  Attendance records are never created or changed.
* Allowed while the cycle is Draft / Attendance Pending / Attendance Approved /
  Payslips Generated, every payslip is still Draft and no salary transfer exists.
* After approvals exist (or payslips are computed) a change resets the L1 / L2
  attendance approvals (services_attendance_gate.invalidate, reason
  'payroll_days_changed'): re-approval and Recompute apply it. An import resets once.
* Permission: payroll.edit, the cycle in the user's payroll scope and the employee in
  their salary scope; nobody overrides their own payroll days (superusers excepted).
* Every set / reset / import is written to the AuditLog (old and new values, reason).
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation

from django.db import transaction

from apps.accounts.models import AuditLog
from apps.payroll.models import EmployeePayslip, PayrollCycle, PayrollDaysOverride, SalaryTransferBatch

HALF = Decimal('0.5')
MIN_REASON_LENGTH = 10
EDITABLE_STATUSES = (PayrollCycle.STATUS_DRAFT, PayrollCycle.STATUS_ATTENDANCE_PENDING,
                     PayrollCycle.STATUS_ATTENDANCE_APPROVED, PayrollCycle.STATUS_PAYSLIPS_GENERATED)
ACTION_SET = 'payroll_days_override_set'
ACTION_RESET = 'payroll_days_override_reset'
ACTION_IMPORT = 'payroll_days_override_import'
INVALIDATION_REASON = 'payroll_days_changed'


class PayrollDaysError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.message, self.status = message, status


# ── Reading ──────────────────────────────────────────────────────────────────

def overrides_by_employee(cycle) -> dict:
    return {o.employee_id: o for o in PayrollDaysOverride.objects.filter(cycle=cycle)}


def parse_days(raw, label='Days') -> tuple[Decimal | None, str | None]:
    """A non-negative number in half-day steps."""
    try:
        value = Decimal(str(raw).replace(',', '').strip())
        if not value.is_finite():
            raise InvalidOperation
    except (InvalidOperation, ValueError, TypeError):
        return None, f'{label}: "{raw}" is not a number.'
    if value < 0:
        return None, f'{label}: cannot be negative.'
    if value % HALF:
        return None, f'{label}: use whole or half days (e.g. 2 or 2.5).'
    return value.quantize(Decimal('0.1')), None


def lop_from_entry(entered_as, value, eligible) -> tuple[Decimal | None, str | None]:
    """LOP days for an entered LOP / Pay Days value against the eligible days."""
    eligible = Decimal(str(eligible))
    label = 'Pay days' if entered_as == PayrollDaysOverride.ENTERED_PAY_DAYS else 'LOP days'
    if value > eligible:
        return None, f'{label} {_fmt(value)} exceed the eligible days ({_fmt(eligible)}).'
    if entered_as == PayrollDaysOverride.ENTERED_PAY_DAYS:
        return eligible - value, None
    return value, None


def resolve_override(override, eligible) -> tuple[Decimal | None, str | None]:
    """LOP days processing uses for a saved override, or (None, reason) when it no
    longer fits the eligible days (e.g. the joining date changed since)."""
    lop, problem = lop_from_entry(override.entered_as, override.entered_value, eligible)
    if problem:
        return None, f'payroll days override: {problem} Update or reset it in Payroll Days'
    return lop, None


def _fmt(d) -> str:
    return format(Decimal(str(d)).normalize(), 'f')


def lock_reason(cycle, subject: str = 'payroll days') -> str | None:
    """Why payroll days (or `subject`, e.g. adjustments) can't be changed for the cycle now, or None."""
    if cycle.status not in EDITABLE_STATUSES:
        return f'The payroll run is {cycle.get_status_display().lower()}; {subject} can no longer be changed.'
    if cycle.payslips.exclude(status=EmployeePayslip.STATUS_DRAFT).exists():
        return f'Payslips have been sent to employees; {subject} can no longer be changed.'
    if SalaryTransferBatch.objects.filter(cycle=cycle).exists():
        return f'A salary transfer exists for this run; {subject} can no longer be changed.'
    return None


def population(cycle, user) -> list:
    """Payroll-eligible employees of the cycle the user may manage."""
    from apps.payroll.services_attendance_gate import payroll_population
    from apps.payroll.services_payroll_approval import salary_employee_in_scope
    from apps.payroll.views.cycles import _is_admin
    employees = payroll_population(cycle)
    if user is None or _is_admin(user):
        return employees
    return [e for e in employees if e.branch and salary_employee_in_scope(user, e)]


def _branch_configs(employees) -> dict:
    from apps.branch.models import Branch
    return {b.branch_name: getattr(b, 'payroll_config', None)
            for b in Branch.objects.filter(branch_name__in={e.branch for e in employees})
            .select_related('payroll_config')}


def rows(cycle, user) -> list[dict]:
    """Per employee: calculated days (exactly as processing), the override, and the
    LOP / pay days payroll will use."""
    from apps.payroll.views.cycles import CycleAttendance
    employees = population(cycle, user)
    attendance = CycleAttendance(cycle, employees)
    configs = _branch_configs(employees)
    overrides = overrides_by_employee(cycle)
    out = []
    for e in employees:
        cfg = configs.get(e.branch)
        d = attendance.days(e, cfg)
        snap = d['snapshot']
        salary_days = Decimal(str(d['salary_days']))
        not_employed = Decimal(str(d['not_employed_days'] or 0))
        eligible = max(salary_days - not_employed, Decimal('0'))
        calculated = Decimal(str(d['lop_days']))
        o = overrides.get(e.id)
        lop, problem = (calculated, None) if o is None else resolve_override(o, eligible)
        lop_on = getattr(cfg, 'lop_deduction_enabled', True) is not False
        counts = snap.get('day_counts')
        out.append({
            'employee_uuid': str(e.id), 'employee_id': e.employee_id or '', 'full_name': e.full_name or '',
            'branch': e.branch or '',
            'salary_days_basis': d['salary_days_basis'], 'salary_days': _fmt(salary_days),
            'calendar_days': (cycle.cycle_end - cycle.cycle_start).days + 1,
            'not_employed_days': _fmt(not_employed), 'eligible_days': _fmt(eligible),
            'working_days': d['working_days'],
            'attendance': counts,
            'attendance_available': 'none' if not attendance.has_records(e) else (
                'partial' if counts and counts.get('no_record') else 'recorded'),
            'attendance_lop_days': _fmt(calculated),
            'lop_split': {k: snap.get(k) for k in ('attendance_lop_days', 'leave_lop_days', 'late_lop_days')}
            if 'leave_lop_days' in snap else None,
            'override': None if o is None else {
                'entered_as': o.entered_as, 'entered_value': _fmt(o.entered_value), 'reason': o.reason,
                'source': o.source, 'updated_at': o.updated_at.isoformat(),
                'updated_by': (o.updated_by.full_name or o.updated_by.email) if o.updated_by_id else None,
            },
            'override_problem': problem,
            'payroll_lop_days': None if lop is None else _fmt(lop),
            'pay_days': None if lop is None else _fmt(max(eligible - (lop if lop_on else 0), Decimal('0'))),
            'lop_deducted': lop_on,
            'source': 'attendance' if o is None else o.source,
        })
    return out


# ── Writing ──────────────────────────────────────────────────────────────────

def _employee_days(cycle, employee):
    """(eligible days, calculated LOP) for one employee, as processing computes them."""
    from apps.payroll.views.cycles import CycleAttendance
    cfg = _branch_configs([employee]).get(employee.branch)
    d = CycleAttendance(cycle, [employee]).days(employee, cfg)
    eligible = max(Decimal(str(d['salary_days'])) - Decimal(str(d['not_employed_days'] or 0)), Decimal('0'))
    return eligible, Decimal(str(d['lop_days']))


def _check_actor(cycle, user, employee):
    from apps.payroll.services_payroll_approval import cycle_in_scope
    if not cycle_in_scope(user, cycle):
        raise PayrollDaysError('Payroll cycle not found.', 404)
    if employee.id == user.id and not user.is_superuser:
        raise PayrollDaysError('You cannot change your own payroll days. Ask another HR / payroll user.', 403)
    if employee.id not in {e.id for e in population(cycle, user)}:
        raise PayrollDaysError('This employee is not in this payroll run, or not in your payroll branches.', 404)


def _check_reason(reason) -> str:
    reason = ' '.join((reason or '').split())
    if len(reason) < MIN_REASON_LENGTH:
        raise PayrollDaysError(f'Enter a reason of at least {MIN_REASON_LENGTH} characters.')
    return reason


def _state(o) -> dict | None:
    return None if o is None else {'entered_as': o.entered_as, 'entered_value': _fmt(o.entered_value),
                                   'lop_days': _fmt(o.lop_days), 'source': o.source}


def _audit(request, cycle, action, changes):
    from core.responses import get_client_ip
    AuditLog.objects.create(
        user=request.user if request is not None else None, action=action, module='payroll',
        object_id=str(cycle.pk), changes=changes,
        branch=cycle.branch.branch_name if cycle.branch_id else '',
        ip_address=get_client_ip(request) if request is not None else None,
    )


def _invalidate_if_approved(cycle, request) -> bool:
    """Reset L1 / L2 attendance approvals when they exist or payslips are computed."""
    from apps.payroll import services_attendance_gate as gate
    if cycle.status in gate.INVALIDATABLE_STATUSES and gate._has_approval_state(cycle):
        gate.invalidate(cycle, request=request, reason=INVALIDATION_REASON)
        return True
    return False


def set_override(cycle, employee, *, entered_as, value, reason, request, source=PayrollDaysOverride.SOURCE_MANUAL,
                 invalidate=True) -> dict:
    """Save one employee's payroll days. Returns {'changed', 'approvals_reset'}."""
    user = request.user
    if entered_as not in (PayrollDaysOverride.ENTERED_LOP, PayrollDaysOverride.ENTERED_PAY_DAYS):
        raise PayrollDaysError('Enter either LOP days or pay days.')
    label = 'Pay days' if entered_as == PayrollDaysOverride.ENTERED_PAY_DAYS else 'LOP days'
    value, problem = parse_days(value, label)
    if problem:
        raise PayrollDaysError(problem)
    reason = _check_reason(reason)
    with transaction.atomic():
        locked = PayrollCycle.objects.select_for_update().get(pk=cycle.pk)
        _check_actor(locked, user, employee)
        blocked = lock_reason(locked)
        if blocked:
            raise PayrollDaysError(blocked, 409)
        eligible, calculated = _employee_days(locked, employee)
        lop, problem = lop_from_entry(entered_as, value, eligible)
        if problem:
            raise PayrollDaysError(problem)
        existing = PayrollDaysOverride.objects.select_for_update().filter(cycle=locked, employee=employee).first()
        before = _state(existing)
        if existing and existing.entered_as == entered_as and existing.entered_value == value:
            return {'changed': False, 'approvals_reset': False}       # same value again: no-op, no audit
        o = existing or PayrollDaysOverride(cycle=locked, employee=employee, created_by=user)
        o.entered_as, o.entered_value, o.lop_days = entered_as, value, lop
        o.eligible_days_at_entry, o.attendance_lop_at_entry = eligible, calculated
        o.reason, o.source, o.updated_by = reason, source, user
        o.save()
        _audit(request, locked, ACTION_SET, {
            'employee_id': employee.employee_id, 'employee': str(employee.id), 'reason': reason,
            'old': before, 'new': _state(o), 'eligible_days': _fmt(eligible),
            'attendance_lop_days': _fmt(calculated), 'source': source,
        })
    reset = _invalidate_if_approved(cycle, request) if invalidate else False
    return {'changed': True, 'approvals_reset': reset}


def reset_override(cycle, employee, *, reason, request) -> dict:
    """Back to the attendance calculation (deletes the override)."""
    reason = _check_reason(reason)
    with transaction.atomic():
        locked = PayrollCycle.objects.select_for_update().get(pk=cycle.pk)
        _check_actor(locked, request.user, employee)
        blocked = lock_reason(locked)
        if blocked:
            raise PayrollDaysError(blocked, 409)
        existing = PayrollDaysOverride.objects.select_for_update().filter(cycle=locked, employee=employee).first()
        if existing is None:
            return {'changed': False, 'approvals_reset': False}
        before = _state(existing)
        existing.delete()
        _audit(request, locked, ACTION_RESET, {
            'employee_id': employee.employee_id, 'employee': str(employee.id), 'reason': reason, 'old': before,
            'new': None,
        })
    return {'changed': True, 'approvals_reset': _invalidate_if_approved(cycle, request)}


# ── Excel / CSV import (preview → confirm, all or nothing) ───────────────────

HEADERS = ['Employee Code', 'Employee Name', 'Eligible Days', 'Attendance LOP Days', 'LOP Days', 'Pay Days', 'Reason']
COLUMNS = {
    'employee code': 'employee_code', 'employee_code': 'employee_code', 'employee id': 'employee_code',
    'emp code': 'employee_code', 'emp id': 'employee_code',
    'lop days': 'lop_days', 'lop': 'lop_days', 'ncp days': 'lop_days', 'ncp': 'lop_days',
    'pay days': 'pay_days', 'salary pay days': 'pay_days', 'paid days': 'pay_days',
    'reason': 'reason',
}
REQUIRED = {'employee_code': 'Employee Code'}
READY, SKIP, ERROR = 'ready', 'no_change', 'error'


def plan_import(cycle, user, parsed_rows) -> list[dict]:
    by_code = {(e.employee_id or '').strip().upper(): e for e in population(cycle, user)}
    current = rows(cycle, user)
    info = {r['employee_uuid']: r for r in current}
    seen = set()
    out = []
    for idx, row in enumerate(parsed_rows, start=2):
        code = (row.get('employee_code') or '').strip()
        lop_raw, pay_raw = (row.get('lop_days') or '').strip(), (row.get('pay_days') or '').strip()
        p = {'row': idx, 'employee_code': code, 'name': '', 'entered_as': None, 'value': None,
             'reason': ' '.join((row.get('reason') or '').split()), 'status': ERROR, 'message': ''}
        out.append(p)
        emp = by_code.get(code.upper())
        if not code:
            p['message'] = 'Employee Code: required.'
            continue
        if emp is None:
            p['message'] = f'Employee Code: "{code}" is not in this payroll run or not in your payroll branches.'
            continue
        p.update(employee_code=emp.employee_id, name=emp.full_name, employee_uuid=str(emp.id))
        if emp.id in seen:
            p['message'] = 'This employee appears more than once in the file.'
            continue
        seen.add(emp.id)
        if emp.id == user.id and not user.is_superuser:
            p['message'] = 'You cannot change your own payroll days.'
            continue
        if not lop_raw and not pay_raw:
            p.update(status=SKIP, message='Blank — no change.')
            continue
        if lop_raw and pay_raw:
            p['message'] = 'Fill either LOP Days or Pay Days, not both.'
            continue
        entered_as = PayrollDaysOverride.ENTERED_LOP if lop_raw else PayrollDaysOverride.ENTERED_PAY_DAYS
        value, problem = parse_days(lop_raw or pay_raw, 'LOP Days' if lop_raw else 'Pay Days')
        if problem is None:
            _, problem = lop_from_entry(entered_as, value, info[str(emp.id)]['eligible_days'])
        if problem:
            p['message'] = problem
            continue
        o = info[str(emp.id)]['override']
        if o and o['entered_as'] == entered_as and Decimal(o['entered_value']) == value:
            p.update(status=SKIP, entered_as=entered_as, value=_fmt(value), message='Same as saved — no change.')
            continue
        p.update(status=READY, entered_as=entered_as, value=_fmt(value))
    return out


def summarise(plan) -> dict:
    return {s: sum(1 for p in plan if p['status'] == s) for s in (READY, SKIP, ERROR)}


def apply_import(cycle, plan, *, batch_reason, request) -> dict:
    """Save every ready row in one transaction; one approval reset for the file."""
    from apps.accounts.models import User
    batch_reason = _check_reason(batch_reason)
    blocked = lock_reason(cycle)
    if blocked:
        raise PayrollDaysError(blocked, 409)
    ready = [p for p in plan if p['status'] == READY]
    with transaction.atomic():
        users = {str(u.id): u for u in User.objects.filter(id__in=[p['employee_uuid'] for p in ready])}
        for p in ready:
            set_override(cycle, users[p['employee_uuid']], entered_as=p['entered_as'], value=p['value'],
                         reason=f"{batch_reason} — {p['reason']}" if p['reason'] else batch_reason,
                         request=request, source=PayrollDaysOverride.SOURCE_IMPORT, invalidate=False)
        _audit(request, cycle, ACTION_IMPORT, {
            'reason': batch_reason, 'imported': len(ready),
            'employees': sorted(p['employee_code'] for p in ready),
        })
    reset = _invalidate_if_approved(cycle, request) if ready else False
    return {'imported': len(ready), 'approvals_reset': reset}


def template_rows(cycle, user) -> list[list]:
    return [[r['employee_id'], r['full_name'], r['eligible_days'], r['attendance_lop_days'], '', '', '']
            for r in rows(cycle, user)]

