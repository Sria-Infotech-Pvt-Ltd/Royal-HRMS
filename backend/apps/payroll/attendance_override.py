"""A super admin giving the L1 attendance sign-off on behalf of managers who have not signed off yet.

L1 normally completes only when every reporting manager has approved their own ManagerAttendanceApproval row
(AttendanceApprovalView). When a manager is away, the cycle would wait on them; a super admin may close L1 instead. Each open row
is marked approved with approved_on_behalf_by set, so it never reads as the manager's own sign-off; the reason is mandatory and
kept on the rows, in the audit log and in the notice each manager receives. L2 stays a separate step (can_hr_sign_off).
"""
from __future__ import annotations

import logging

from django.db import transaction
from django.utils import timezone

logger = logging.getLogger(__name__)

MAX_REASON_LENGTH = 1000


class AttendanceOverrideError(Exception):
    """An override that may not be recorded. The message is written for the person and safe to show."""

    def __init__(self, message: str, http_status: int = 400):
        super().__init__(message)
        self.message = message
        self.http_status = http_status


def open_manager_rows(cycle):
    from apps.payroll.models import ManagerAttendanceApproval

    return ManagerAttendanceApproval.objects.filter(cycle=cycle, approved_at__isnull=True)


def override_available(user, cycle) -> bool:
    """The super admin can close L1 on this cycle now: it awaits attendance approval, L1 is open and a manager row is unsigned."""
    from apps.payroll.models import PayrollCycle
    from apps.payroll.signoff import can_override_l1

    return (
        can_override_l1(user)
        and cycle.status == PayrollCycle.STATUS_ATTENDANCE_PENDING
        and not cycle.attendance_approved_by_l1_id
        and open_manager_rows(cycle).exists()
    )


def reason_error(user, reason: str) -> str | None:
    """Why the note on an attendance approval cannot be accepted, or None. A super admin must give a reason at any level
    (signoff.approval_reason_required); nobody's note may run past MAX_REASON_LENGTH."""
    from apps.payroll.signoff import approval_reason_required

    reason = (reason or '').strip()
    if not reason and approval_reason_required(user):
        return 'Give a reason for your approval.'
    if len(reason) > MAX_REASON_LENGTH:
        return f'Keep the reason under {MAX_REASON_LENGTH} characters.'
    return None


def _validated_reason(user, reason: str) -> str:
    from apps.payroll.signoff import can_override_l1

    if not can_override_l1(user):
        raise AttendanceOverrideError('Only a super admin can approve L1 on the managers\' behalf.', http_status=403)
    reason = (reason or '').strip()
    if not reason:
        raise AttendanceOverrideError('Give a reason for approving L1 on the managers\' behalf.')
    problem = reason_error(user, reason)
    if problem:
        raise AttendanceOverrideError(problem)
    return reason


def approve_l1_on_behalf(user, cycle_id, *, reason: str, ip_address: str | None = None):
    """Sign every open manager row for `user`, complete L1 and record why. Locks the cycle so a manager signing at the same
    moment, or a second click, cannot complete L1 twice. Returns (cycle, managers signed for)."""
    from apps.payroll.models import ManagerAttendanceApproval, PayrollCycle, PayrollSettings

    reason = _validated_reason(user, reason)
    with transaction.atomic():
        cycle = PayrollCycle.objects.select_for_update(of=('self',)).select_related('branch').get(pk=cycle_id)
        if cycle.status != PayrollCycle.STATUS_ATTENDANCE_PENDING:
            raise AttendanceOverrideError('Attendance is not pending approval for this cycle.', http_status=409)
        if cycle.attendance_approved_by_l1_id:
            raise AttendanceOverrideError('L1 approval already recorded.', http_status=409)
        rows = list(open_manager_rows(cycle).select_related('manager'))
        if not rows:
            raise AttendanceOverrideError('No manager sign-off is waiting on this cycle.', http_status=409)

        now = timezone.now()
        ManagerAttendanceApproval.objects.filter(pk__in=[row.pk for row in rows]).update(
            approved_at=now, approved_on_behalf_by=user, note=reason, updated_at=now,
        )
        settings_obj = PayrollSettings.objects.first()
        requires_l2 = bool(settings_obj and settings_obj.approval_levels == PayrollSettings.APPROVAL_L1_L2)
        status_before = cycle.status
        cycle.attendance_approved_by_l1 = user
        cycle.attendance_l1_approved_at = now
        if not requires_l2:
            cycle.status = PayrollCycle.STATUS_ATTENDANCE_APPROVED
        cycle.save(update_fields=['attendance_approved_by_l1', 'attendance_l1_approved_at', 'status', 'updated_at'])
        _audit(user, cycle, rows, reason, status_before, requires_l2, ip_address)
        managers = [row.manager for row in rows]
        transaction.on_commit(lambda: _notify(cycle, user, managers, reason, requires_l2))
    logger.info('Cycle %s: super admin %s approved L1 on behalf of %d manager(s)', cycle.id, user.pk, len(rows))
    return cycle, managers


def _audit(user, cycle, rows, reason, status_before, requires_l2, ip_address) -> None:
    from apps.accounts.models import AuditLog

    branch = cycle.branch.branch_name if cycle.branch else ''
    AuditLog.objects.create(
        user=user, action='payroll_attendance_l1_approved', module='payroll', object_id=str(cycle.id), branch=branch,
        ip_address=ip_address,
        changes={
            'method': 'super_admin_on_behalf',
            'reason': reason,
            'on_behalf_of': [str(row.manager_id) for row in rows],
            'before': {'status': status_before, 'l1_approved': False, 'open_manager_signoffs': len(rows)},
            'after': {'status': cycle.status, 'l1_approved': True, 'open_manager_signoffs': 0},
        },
    )
    AuditLog.objects.create(
        user=user, action='payroll_attendance_l1_complete', module='payroll', object_id=str(cycle.id), branch=branch,
        ip_address=ip_address, changes={'requires_l2': requires_l2, 'method': 'super_admin_on_behalf'},
    )


def _notify(cycle, actor, managers, reason: str, requires_l2: bool) -> None:
    """Tell each manager their sign-off was given for them (a bell notice, which opens Attendance Approval), then ask for L2 as a
    normal L1 completion does."""
    try:
        from apps.payroll.notifications import _notify as bell, notify_l2_approval_required

        month = cycle.cycle_start.strftime('%B %Y')
        where = f' ({cycle.branch.branch_name})' if cycle.branch else ''
        by = actor.full_name or 'A super admin'
        for manager in managers:
            bell(manager, 'Attendance signed off on your behalf',
                 f'{by} approved attendance for {month}{where} on your behalf as super admin. Reason: {reason}', str(cycle.id))
        if requires_l2:
            notify_l2_approval_required(cycle)
    except Exception:
        logger.exception('Failed to send the L1 on-behalf notices for cycle %s', cycle.id)
