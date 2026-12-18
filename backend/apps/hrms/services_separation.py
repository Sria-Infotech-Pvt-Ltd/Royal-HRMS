"""
Employment separation after an approved last working day.

Lifecycle: Notice (approved, serving) -> Separated (the day after the effective last
working day) -> exit clearance and Full & Final are separate stages and never hold
separation back.

* Automatic separation is per company and off by default: it needs the server-wide
  switch settings.AUTO_SEPARATION_ALLOWED and SeparationSettings.auto_separation_from.
  Only separations whose last working day is on/after that date are processed by the
  daily job (and enforced by the login / API backstop); earlier ones are "backlog" and
  wait for HR to review and process them.
* Separating sets the account inactive (every existing is_active filter then applies:
  payroll population, leave allocation, absence alerts, pickers, headcount), records
  User.separation_status / separated_at, and refuses all tokens issued before it
  (User.tokens_valid_after) — so an old session never comes back on reactivation.
  Face ID data is NOT deleted (unlike HR's manual Deactivate).
* Pending requests covering only dates after the last working day are cancelled;
  requests spanning it and approved ones are never changed — they are listed for HR.
  Pending approvals the employee held are moved to an eligible approver (the
  requester's HR, else a Branch Admin of their branch); HR is told about anything
  that could not be moved, direct reports and departments the employee managed.
"""
from __future__ import annotations

import datetime
import logging

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

logger = logging.getLogger(__name__)


class SeparationError(Exception):
    """A user-facing refusal of an HR separation action."""


# ─── Rollout boundary / backstop ─────────────────────────────────────────────

def auto_separation_from() -> datetime.date | None:
    """The company's automatic-separation start date, or None when it is off
    (here or server-wide)."""
    if not getattr(settings, 'AUTO_SEPARATION_ALLOWED', False):
        return None
    from apps.hrms.models import SeparationSettings
    return SeparationSettings.objects.filter(pk=1).values_list('auto_separation_from', flat=True).first()


def auto_applies(last_day: datetime.date | None) -> bool:
    start = auto_separation_from() if last_day else None
    return bool(start and last_day >= start)


def _fmt(day: datetime.date) -> str:
    return day.strftime('%d %b %Y')


def separation_block(user, today: datetime.date | None = None) -> str | None:
    """Why this account may no longer use normal employee access, or None.
    Separated -> blocked. Serving notice and past the last working day -> blocked from
    midnight only where automatic separation applies (the job may not have run yet);
    backlog cases stay as they are until HR processes them."""
    from apps.accounts.models import User
    status = getattr(user, 'separation_status', '')
    end = getattr(user, 'employment_end_date', None)
    if status == User.SEPARATION_SEPARATED:
        when = f' on {_fmt(end)}' if end else ''
        return f'Your employment ended{when}. Employee access is no longer available.'
    if status == User.SEPARATION_NOTICE and end:
        today = today or timezone.localdate()
        if end < today and auto_applies(end):
            return f'Your employment ended on {_fmt(end)}. Employee access is no longer available.'
    return None


def beyond_employment(user, day: datetime.date | None) -> str | None:
    """Refusal for a request / punch dated after the employee's last working day."""
    end = getattr(user, 'employment_end_date', None)
    if end and day and day > end and getattr(user, 'separation_status', ''):
        return (f'Your last working day is {_fmt(end)}. Requests and attendance after that date '
                'are not allowed.')
    return None


# ─── Approver eligibility ────────────────────────────────────────────────────

def is_eligible_approver(approver, employee=None) -> bool:
    """Active, not separated (or past an enforced last working day) and not the
    requester themselves."""
    if approver is None or not approver.is_active:
        return False
    if employee is not None and approver.pk == employee.pk:
        return False
    return separation_block(approver) is None


def fallback_approver(employee, exclude=()):
    """The requester's HR, else a Branch Admin of the requester's branch — never the
    requester, never anyone in `exclude`, never another branch."""
    from apps.accounts.models import User
    excluded = {getattr(u, 'pk', u) for u in exclude if u is not None}
    hr = getattr(employee, 'hr', None)
    if hr is not None and hr.pk not in excluded and is_eligible_approver(hr, employee):
        return hr
    branch = (employee.branch or '').strip()
    if not branch:
        return None
    candidates = (User.objects
                  .filter(is_active=True, role__can_manage_branch=True, branch=branch)
                  .exclude(pk=employee.pk).exclude(pk__in=excluded)
                  .exclude(separation_status=User.SEPARATION_SEPARATED)
                  .select_related('role').order_by('date_joined'))
    return next((u for u in candidates if is_eligible_approver(u, employee)), None)


# ─── Approval / HR actions ───────────────────────────────────────────────────

def on_separation_approved(sep_request) -> None:
    """Final approval: the employee is now serving notice until the last working day."""
    from apps.accounts.models import User
    User.objects.filter(pk=sep_request.employee_id).exclude(separation_status=User.SEPARATION_SEPARATED).update(
        employment_end_date=sep_request.proposed_last_working_day,
        separation_status=User.SEPARATION_NOTICE,
    )


def _log(sep_request, actor, message: str) -> None:
    from apps.hrms.models import SeparationActivity
    SeparationActivity.objects.create(request=sep_request, actor=actor, message=message[:255])


def _audit(actor, action: str, sep_request, changes: dict) -> None:
    from apps.accounts.models import AuditLog
    AuditLog.objects.create(
        user=actor, action=action, module='separation', object_id=str(sep_request.pk),
        changes=changes, branch=getattr(sep_request.employee, 'branch', '') or '',
    )


def _notify(user, title: str, message: str, ref) -> None:
    from apps.notifications.signals import _notify as notify
    notify(user, title, message, 'separation_status', 'separation', str(ref))


def _stage_approvers(sep_request) -> list:
    return [s.approver for s in sep_request.approval_stages.select_related('approver') if s.approver_id]


def withdraw(sep_request, actor, reason: str):
    """HR withdraws an approved separation before the employee is separated."""
    from apps.accounts.models import User
    from apps.hrms.models import SEP_APPROVED, SEP_WITHDRAWN, SeparationRequest
    reason = (reason or '').strip()
    if not reason:
        raise SeparationError('A reason is required to withdraw a separation.')
    with transaction.atomic():
        req = SeparationRequest.objects.select_for_update().select_related('employee').get(pk=sep_request.pk)
        if req.status != SEP_APPROVED:
            raise SeparationError('Only an approved separation can be withdrawn.')
        if req.separated_at:
            raise SeparationError('This employee has already been separated; it can no longer be withdrawn.')
        req.status = SEP_WITHDRAWN
        req.withdrawn_at = timezone.now()
        req.withdrawn_by = actor
        req.withdrawal_reason = reason
        req.save(update_fields=['status', 'withdrawn_at', 'withdrawn_by', 'withdrawal_reason', 'updated_at'])
        User.objects.filter(pk=req.employee_id, separation_status=User.SEPARATION_NOTICE).update(
            employment_end_date=None, separation_status=User.SEPARATION_NONE,
        )
        _log(req, actor, f'Separation withdrawn by {actor.full_name}. Reason: {reason}')
        _audit(actor, 'separation_withdrawn', req, {
            'last_working_day': req.proposed_last_working_day.isoformat(), 'reason': reason,
        })

    def _tell():
        msg = f'The separation with last working day {_fmt(req.proposed_last_working_day)} has been withdrawn by HR.'
        _notify(req.employee, 'Separation Withdrawn', msg, req.pk)
        for approver in {a.pk: a for a in _stage_approvers(req) if a.pk != actor.pk}.values():
            _notify(approver, 'Separation Withdrawn', f'{req.employee.full_name}: {msg}', req.pk)
    transaction.on_commit(_tell)
    return req


def change_last_working_day(sep_request, actor, new_date: datetime.date, reason: str):
    """Early release / notice extension of an approved, not yet separated request."""
    from apps.accounts.models import User
    from apps.hrms.models import (
        HR_INITIATED_SEPARATION_TYPES, SEP_APPROVED, SeparationDateChange, SeparationRequest,
    )
    reason = (reason or '').strip()
    if not reason:
        raise SeparationError('A reason is required to change the last working day.')
    if not isinstance(new_date, datetime.date):
        raise SeparationError('Enter a valid last working day.')
    with transaction.atomic():
        req = SeparationRequest.objects.select_for_update().select_related('employee').get(pk=sep_request.pk)
        if req.status != SEP_APPROVED:
            raise SeparationError('Only an approved separation\'s last working day can be changed.')
        if req.separated_at:
            raise SeparationError('This employee has already been separated; the last working day can no longer be changed.')
        old = req.proposed_last_working_day
        if new_date == old:
            raise SeparationError('The new last working day is the same as the current one.')
        if req.separation_type not in HR_INITIATED_SEPARATION_TYPES:
            if new_date < req.request_date:
                raise SeparationError('The last working day cannot be before the request date.')
            if new_date < timezone.localdate():
                raise SeparationError('The last working day cannot be in the past.')
        if req.original_last_working_day is None:
            req.original_last_working_day = old
        req.proposed_last_working_day = new_date
        req.save(update_fields=['proposed_last_working_day', 'original_last_working_day', 'updated_at'])
        SeparationDateChange.objects.create(request=req, old_date=old, new_date=new_date, reason=reason, changed_by=actor)
        User.objects.filter(pk=req.employee_id).exclude(separation_status=User.SEPARATION_SEPARATED).update(
            employment_end_date=new_date, separation_status=User.SEPARATION_NOTICE,
        )
        kind = 'Early release' if new_date < old else 'Notice extended'
        _log(req, actor, f'{kind}: last working day changed from {_fmt(old)} to {_fmt(new_date)} by '
                         f'{actor.full_name}. Reason: {reason}')
        _audit(actor, 'separation_last_day_changed', req, {
            'old_date': old.isoformat(), 'new_date': new_date.isoformat(), 'reason': reason,
        })

    def _tell():
        msg = f'Your last working day has been changed from {_fmt(old)} to {_fmt(new_date)}.'
        _notify(req.employee, 'Last Working Day Changed', msg, req.pk)
        for approver in {a.pk: a for a in _stage_approvers(req) if a.pk != actor.pk}.values():
            _notify(approver, 'Last Working Day Changed',
                    f'{req.employee.full_name}: last working day changed from {_fmt(old)} to {_fmt(new_date)}.', req.pk)
    transaction.on_commit(_tell)
    return req


# ─── Separating one employee ─────────────────────────────────────────────────

def _cancel_post_employment_requests(user, last_day) -> dict:
    """Pending leave / WFH lying wholly after the last working day are cancelled (no
    leave was deducted for them). Everything else is left for HR (see _needs_review)."""
    from apps.hrms.models import REQ_CANCELLED, REQ_L2_PENDING, REQ_PENDING, LeaveRequest, WorkFromHomeRequest
    pending = (REQ_PENDING, REQ_L2_PENDING)
    leaves = list(LeaveRequest.objects.select_for_update().filter(
        employee=user, status__in=pending, start_date__gt=last_day))
    for leave in leaves:
        leave.status = REQ_CANCELLED
        leave.save(update_fields=['status', 'updated_at'])
    if leaves:
        from apps.hrms.views.leave import _after_request_closed
        for leave in leaves:
            transaction.on_commit(lambda lr=leave: _after_request_closed(lr))
    wfh = WorkFromHomeRequest.objects.filter(employee=user, status__in=pending, start_date__gt=last_day)
    wfh_count = wfh.update(status=REQ_CANCELLED, updated_at=timezone.now())
    return {'leave_cancelled': len(leaves), 'wfh_cancelled': wfh_count}


def _needs_review(user, last_day) -> dict:
    """Requests HR must decide on: pending ones spanning the last working day,
    approved ones extending past it, open attendance requests after it."""
    from apps.attendance.models import AttendanceCorrection
    from apps.hrms.models import REQ_APPROVED, REQ_L2_PENDING, REQ_PENDING, LeaveRequest, WorkFromHomeRequest
    open_ = (REQ_PENDING, REQ_L2_PENDING, REQ_APPROVED)
    spans = Q(end_date__gt=last_day, start_date__lte=last_day) | Q(status=REQ_APPROVED, start_date__gt=last_day)
    return {
        'leave_to_review': LeaveRequest.objects.filter(spans, employee=user, status__in=open_).count(),
        'wfh_to_review': WorkFromHomeRequest.objects.filter(spans, employee=user, status__in=open_).count(),
        'attendance_to_review': AttendanceCorrection.objects.filter(
            employee=user, date__gt=last_day, status__in=AttendanceCorrection.OPEN_STATUSES).count(),
    }


def _reassign_two_level(model, departed, pending_l1, pending_l2) -> tuple[int, int]:
    """Moves L1/L2 approvals held by `departed`. L1: escalate to L2 when an eligible L2
    approver exists, else the requester's fallback approver. L2: the fallback approver,
    else left unassigned (any authorised approver in scope may act) and reported."""
    moved = unassigned = 0
    for item in model.objects.select_for_update(of=('self',)).select_related('employee', 'employee__hr').filter(
            l1_approver=departed, status=pending_l1):
        if item.l2_approver_id and is_eligible_approver(item.l2_approver, item.employee):
            item.l1_approver = None
            item.status = pending_l2
        else:
            new = fallback_approver(item.employee, exclude=[departed, item.l2_approver])
            item.l1_approver = new
            if new is None:
                unassigned += 1
                item.status = pending_l2
        item.save(update_fields=['l1_approver', 'status', 'updated_at'])
        moved += 1
    for item in model.objects.select_for_update(of=('self',)).select_related('employee', 'employee__hr').filter(
            l2_approver=departed, status=pending_l2):
        new = fallback_approver(item.employee, exclude=[departed, item.l1_approver])
        item.l2_approver = new
        if new is None:
            unassigned += 1
        item.save(update_fields=['l2_approver', 'updated_at'])
        moved += 1
    return moved, unassigned


def _reassign_pending_approvals(departed) -> dict:
    from apps.attendance.models import AttendanceCorrection
    from apps.hrms.models import (
        APPROVAL_PENDING, REQ_L2_PENDING, REQ_PENDING, LeaveRequest, SeparationApprovalStage, WorkFromHomeRequest,
    )
    moved = unassigned = 0
    for model, l1, l2 in ((LeaveRequest, REQ_PENDING, REQ_L2_PENDING),
                          (WorkFromHomeRequest, REQ_PENDING, REQ_L2_PENDING),
                          (AttendanceCorrection, AttendanceCorrection.STATUS_PENDING,
                           AttendanceCorrection.STATUS_L2_PENDING)):
        m, u = _reassign_two_level(model, departed, l1, l2)
        moved += m
        unassigned += u
    # Separation stages: an unassigned stage is open to any separation approver of the
    # employee's branch (existing rule), so the stage is simply released.
    stages = SeparationApprovalStage.objects.filter(approver=departed, status=APPROVAL_PENDING)
    released = stages.update(approver=None, updated_at=timezone.now())
    return {'approvals_reassigned': moved + released, 'approvals_unassigned': unassigned}


def _hr_recipients(employee) -> list:
    from apps.accounts.models import User
    people = []
    hr = getattr(employee, 'hr', None)
    if hr is not None and is_eligible_approver(hr, employee):
        people.append(hr)
    branch = (employee.branch or '').strip()
    if branch:
        people += [u for u in User.objects.filter(is_active=True, role__can_manage_branch=True, branch=branch)
                   .exclude(pk=employee.pk) if is_eligible_approver(u, employee)]
    if not people:   # nobody in the branch: the company's administrators
        people = [u for u in User.objects.filter(
            is_active=True, role__role_permissions__permission__codename='settings.edit').exclude(pk=employee.pk).distinct()
            if is_eligible_approver(u, employee)]
    return list({p.pk: p for p in people}.values())


def _revoke_recorded_tokens(user) -> int:
    """Blacklists every refresh token SimpleJWT recorded for the user. Rotated tokens are
    not recorded by SimpleJWT, so the real guarantee is tokens_valid_after."""
    try:
        from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken
        count = 0
        for token in OutstandingToken.objects.filter(user=user).exclude(blacklistedtoken__isnull=False):
            BlacklistedToken.objects.get_or_create(token=token)
            count += 1
        return count
    except Exception:
        logger.exception('Could not blacklist recorded tokens for user %s', user.pk)
        return 0


def separate_employee(sep_request, *, actor=None) -> dict | None:
    """Separates the employee of an approved request. Idempotent: returns None when the
    request is no longer approved or was already processed. One transaction."""
    from apps.accounts.models import Department, User
    from apps.hrms.models import SEP_APPROVED, SeparationRequest
    with transaction.atomic():
        req = (SeparationRequest.objects.select_for_update()
               .select_related('employee').filter(pk=sep_request.pk).first())
        if req is None or req.status != SEP_APPROVED or req.separated_at:
            return None
        user = User.objects.select_for_update().get(pk=req.employee_id)
        last_day = req.proposed_last_working_day
        now = timezone.now()
        was_active = user.is_active
        user.is_active = False
        user.separation_status = User.SEPARATION_SEPARATED
        user.separated_at = now
        user.employment_end_date = last_day
        user.tokens_valid_after = now
        user.save(update_fields=['is_active', 'separation_status', 'separated_at', 'employment_end_date',
                                 'tokens_valid_after', 'updated_at'])
        req.separated_at = now
        req.separated_by = actor
        req.save(update_fields=['separated_at', 'separated_by', 'updated_at'])

        summary = {'employee_id': user.employee_id, 'last_working_day': last_day.isoformat(),
                   'was_active': was_active, 'source': 'hr' if actor else 'automatic'}
        summary.update(_cancel_post_employment_requests(user, last_day))
        summary.update(_needs_review(user, last_day))
        summary.update(_reassign_pending_approvals(user))
        summary['direct_reports'] = User.objects.filter(reporting_manager=user, is_active=True).count()
        summary['departments_managed'] = list(Department.objects.filter(manager=user).values_list('name', flat=True))

        by = f' by {actor.full_name}' if actor else ' automatically'
        _log(req, actor, f'Employee separated{by} after the last working day ({_fmt(last_day)}).')
        _audit(actor, 'employee_separated', req, {k: v for k, v in summary.items() if k != 'employee_id'})

    def _after():
        _revoke_recorded_tokens(user)
        _tell_hr(req, summary)
    transaction.on_commit(_after)
    logger.info('Separated employee %s (request %s): %s', user.pk, req.pk, summary)
    return summary


def _tell_hr(req, summary: dict) -> None:
    employee = req.employee
    lines = [f'{employee.full_name} ({employee.employee_id or "no ID"}) has been separated; '
             f'last working day {_fmt(req.proposed_last_working_day)}.']
    if summary['approvals_reassigned']:
        lines.append(f'{summary["approvals_reassigned"]} pending approval(s) they held were moved.')
    if summary['approvals_unassigned']:
        lines.append(f'{summary["approvals_unassigned"]} could not be assigned to anyone — please assign an approver.')
    review = summary['leave_to_review'] + summary['wfh_to_review'] + summary['attendance_to_review']
    if review:
        lines.append(f'{review} of their request(s) cover dates after the last working day and need HR review.')
    if summary['direct_reports']:
        lines.append(f'{summary["direct_reports"]} employee(s) still report to them — assign a new reporting manager.')
    if summary['departments_managed']:
        lines.append(f'They manage: {", ".join(summary["departments_managed"])} — assign a new department manager.')
    for person in _hr_recipients(employee):
        _notify(person, 'Employee Separated', ' '.join(lines), req.pk)


# ─── Daily job / backlog ─────────────────────────────────────────────────────

def process_due_separations(today: datetime.date | None = None) -> dict:
    """One company: separate every approved employee whose last working day is before
    today and on/after the company's automatic-separation start. Safe to re-run."""
    from apps.accounts.models import User
    from apps.hrms.models import SEP_APPROVED, SeparationRequest
    start = auto_separation_from()
    if not start:
        return {'enabled': False}
    today = today or timezone.localdate()
    open_reqs = SeparationRequest.objects.filter(status=SEP_APPROVED, separated_at__isnull=True,
                                                 proposed_last_working_day__gte=start)
    # Keep the login / API backstop in step with approved dates (approvals made before
    # this release never set them).
    for req in open_reqs.filter(proposed_last_working_day__gte=today):
        User.objects.filter(pk=req.employee_id).exclude(separation_status=User.SEPARATION_SEPARATED).exclude(
            employment_end_date=req.proposed_last_working_day, separation_status=User.SEPARATION_NOTICE,
        ).update(employment_end_date=req.proposed_last_working_day, separation_status=User.SEPARATION_NOTICE)
    separated, failed = 0, 0
    for req in open_reqs.filter(proposed_last_working_day__lt=today).order_by('proposed_last_working_day'):
        try:
            if separate_employee(req):
                separated += 1
        except Exception:
            failed += 1
            logger.exception('Automatic separation failed for request %s', req.pk)
    return {'enabled': True, 'separated': separated, 'failed': failed}


def backlog_queryset(today: datetime.date | None = None):
    """Approved, not yet separated, last working day already passed, and not covered by
    automatic separation — they wait for HR."""
    from apps.hrms.models import SEP_APPROVED, SeparationRequest
    today = today or timezone.localdate()
    qs = SeparationRequest.objects.filter(status=SEP_APPROVED, separated_at__isnull=True,
                                          proposed_last_working_day__lt=today)
    start = auto_separation_from()
    if start:
        qs = qs.filter(proposed_last_working_day__lt=start)
    return qs.select_related('employee').order_by('proposed_last_working_day')


def _final_payroll_status(employee, last_day) -> str:
    try:
        from apps.payroll.models import EmployeePayslip
        slip = (EmployeePayslip.objects.select_related('cycle')
                .filter(employee=employee, cycle__cycle_start__lte=last_day, cycle__cycle_end__gte=last_day)
                .exclude(cycle__status='cancelled').order_by('-cycle__cycle_start').first())
    except Exception:
        logger.exception('Final payroll status lookup failed for %s', employee.pk)
        return 'Unknown'
    if slip is None:
        return 'Not processed'
    return f'{slip.get_status_display()} ({slip.cycle.get_status_display()})'


def pending_approvals_held(user) -> int:
    from apps.attendance.models import AttendanceCorrection
    from apps.hrms.models import (
        APPROVAL_PENDING, REQ_L2_PENDING, REQ_PENDING, LeaveRequest, SeparationApprovalStage, WorkFromHomeRequest,
    )
    two = Q(l1_approver=user, status=REQ_PENDING) | Q(l2_approver=user, status=REQ_L2_PENDING)
    corr = (Q(l1_approver=user, status=AttendanceCorrection.STATUS_PENDING)
            | Q(l2_approver=user, status=AttendanceCorrection.STATUS_L2_PENDING))
    return (LeaveRequest.objects.filter(two).count() + WorkFromHomeRequest.objects.filter(two).count()
            + AttendanceCorrection.objects.filter(corr).count()
            + SeparationApprovalStage.objects.filter(approver=user, status=APPROVAL_PENDING).count())


def backlog_row(req) -> dict:
    from apps.hrms.models import APPROVAL_APPROVED
    employee = req.employee
    clearances = list(req.clearances.values_list('status', flat=True))
    cleared = sum(1 for s in clearances if s == APPROVAL_APPROVED)
    return {
        'request_id': str(req.pk),
        'request_number': req.request_number,
        'employee_id': employee.employee_id,
        'employee_name': employee.full_name,
        'branch': employee.branch,
        'separation_type': req.get_separation_type_display(),
        'last_working_day': req.proposed_last_working_day.isoformat(),
        'account_status': 'Active' if employee.is_active else 'Inactive',
        'clearance_status': f'{cleared}/{len(clearances)} cleared' if clearances else 'None',
        'pending_approvals': pending_approvals_held(employee),
        'final_payroll_status': _final_payroll_status(employee, req.proposed_last_working_day),
    }
