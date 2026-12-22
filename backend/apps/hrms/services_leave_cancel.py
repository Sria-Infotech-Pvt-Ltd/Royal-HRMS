"""Cancelling an approved leave request (ATT-010).

Approval deducts the leave balance and marks every day On Leave in attendance. Cancelling an approved request must undo
both, together, or the employee permanently loses days they never took. Everything here runs in one transaction: either
the status, the balance, the attendance rows and the audit entry all change, or none of them do.
"""
import logging
from datetime import date

from django.db import transaction
from django.utils import timezone

from apps.accounts.models import AuditLog
from apps.attendance.models import AttendanceRecord

from .models import REQ_APPROVED, REQ_CANCELLED, LeaveBalance, LeaveRequest

logger = logging.getLogger(__name__)


class LeaveCancelError(Exception):
    """The request cannot be cancelled; the message is safe to show the caller."""


def earned_days_to_restore(leave_request: LeaveRequest) -> float:
    """The days approval took from the balance. Mirrors _deduct_balance_safe: total days minus the part converted to
    loss-of-pay, and nothing for a pure LWP request."""
    if leave_request.is_lwp:
        return 0.0
    return max(0.0, float(leave_request.total_days) - float(leave_request.lop_days or 0))


def cancel_approved_leave(leave_request_id, actor, ip_address: str = '') -> LeaveRequest:
    """Cancel an approved leave that has not started, give the days back and clear its On Leave attendance rows.

    Raises LeaveCancelError when the request is not approved or its first day is today or earlier (a leave already under
    way is corrected by HR through the attendance records, so past attendance is never rewritten here)."""
    with transaction.atomic():
        leave_request = (
            LeaveRequest.objects.select_for_update().select_related('employee').get(pk=leave_request_id)
        )
        if leave_request.status != REQ_APPROVED:
            raise LeaveCancelError('Only approved leave can be cancelled here.')
        today = timezone.localdate()
        if leave_request.start_date <= today:
            raise LeaveCancelError(
                'This leave has already started and can no longer be cancelled. Ask HR to correct the attendance.'
            )

        restored = _restore_balance(leave_request)
        cleared = _clear_leave_attendance(leave_request)

        leave_request.status = REQ_CANCELLED
        leave_request.save(update_fields=['status', 'updated_at'])
        AuditLog.objects.create(
            user=actor, action='leave_cancelled_after_approval', module='leave', object_id=str(leave_request.id),
            changes={
                'employee': leave_request.employee.full_name,
                'leave_type': leave_request.leave_type,
                'days_restored': restored,
                'attendance_rows_cleared': cleared,
                'start_date': str(leave_request.start_date),
                'end_date': str(leave_request.end_date),
            },
            branch=leave_request.employee.branch or '',
            ip_address=ip_address or None,
        )
        logger.info('Approved leave %s cancelled by %s; %s day(s) restored', leave_request.id, actor.pk, restored)
        return leave_request


def _restore_balance(leave_request: LeaveRequest) -> float:
    days = earned_days_to_restore(leave_request)
    if days <= 0:
        return 0.0
    balance = (
        LeaveBalance.objects.select_for_update()
        .filter(employee=leave_request.employee, leave_type=leave_request.leave_type, year=leave_request.start_date.year)
        .first()
    )
    if balance is None:
        logger.warning('No %s balance row to restore for leave %s', leave_request.leave_type, leave_request.id)
        return 0.0
    balance.used_days = max(0, float(balance.used_days) - days)
    balance.save(update_fields=['used_days', 'updated_at'])
    return days


def _clear_leave_attendance(leave_request: LeaveRequest) -> int:
    """Remove only the placeholder rows approval created: On Leave, no punches, inside the leave's own dates."""
    deleted, _ = AttendanceRecord.objects.filter(
        employee=leave_request.employee,
        date__gte=leave_request.start_date, date__lte=leave_request.end_date,
        status=AttendanceRecord.STATUS_ON_LEAVE,
        first_punch_in__isnull=True, last_punch_out__isnull=True,
    ).delete()
    return deleted
