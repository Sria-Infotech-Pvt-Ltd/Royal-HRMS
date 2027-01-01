"""Moves the employee once a position change is approved and its effective date has come."""
from __future__ import annotations

import logging
from datetime import date

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.accounts import services_position_change_notices as notices
from apps.accounts.audit_descriptions import person_change
from apps.accounts.models import AuditLog, PositionChangeRequest, PromotionRecord, User
from apps.accounts.services_access_guards import assignment_refusal
from apps.accounts.services_manager_line import set_dotted_line_manager
from apps.accounts.services_placement import assign_position
from apps.accounts.services_position_change_history import record_history
from apps.accounts.services_position_change_rules import change_errors
from apps.accounts.services_position_guard import PositionChangeRequired
from apps.accounts.services_sessions import force_relogin

logger = logging.getLogger(__name__)


def apply_change(change: PositionChangeRequest, actor: User | None, ip_address: str | None = None) -> None:
    """Runs inside the caller's transaction, on a request that is already saved as approved: the guard reads it back from there."""
    employee, previous_manager = change.employee, change.employee.reporting_manager
    assign_position(
        employee, change.new_position, effective_from=change.effective_date, created_by=change.decided_by,
        note=f'Position change {change.request_number}', position_change=change,
    )
    employee.refresh_from_db()
    if change.new_reporting_manager_id:
        # A request from before the organisation chart decided the reporting manager: the person named runs the daily work.
        employee.save(update_fields=[*set_dotted_line_manager(employee, change.new_reporting_manager), 'updated_at'])
    change.applied_at, change.apply_error = timezone.now(), ''
    change.save(update_fields=['applied_at', 'apply_error', 'updated_at'])
    if change.change_type == PositionChangeRequest.TYPE_PROMOTION:
        # Payroll links a pay change to a promotion through this record; its signal also sends the congratulation.
        PromotionRecord.objects.create(
            employee=employee, previous_designation=change.previous_position_title[:100], new_designation=employee.designation,
            effective_date=change.effective_date, promoted_by=change.decided_by,
        )
    force_relogin([employee.pk])  # access follows the position, so the next sign-in carries the new one
    AuditLog.objects.create(
        user=actor, action='position_change_applied', module='position_change', object_id=str(change.pk), branch=employee.branch or '', ip_address=ip_address,
        changes={
            'request_number': change.request_number, 'employee_id': employee.employee_id, 'full_name': employee.full_name,
            'position': {'from': change.previous_position_title, 'to': change.new_position_title},
            'department': {'from': change.previous_department, 'to': change.new_department}, 'effective_date': str(change.effective_date),
            'reporting_manager': person_change(previous_manager, employee.reporting_manager),
        },
    )


def _close_for_leaver(change: PositionChangeRequest) -> None:
    """The employee left before the change took effect: nobody is moved and the reserved seat becomes free again."""
    change.status, change.decided_at = PositionChangeRequest.STATUS_CANCELLED, timezone.now()
    change.decision_note = 'The employee is no longer active, so this change did not take effect.'
    change.save(update_fields=['status', 'decided_at', 'decision_note', 'updated_at'])
    record_history(change, is_by_system=True)
    AuditLog.objects.create(
        action='position_change_cancelled', module='position_change', object_id=str(change.pk), branch=change.employee.branch or '',
        changes={'request_number': change.request_number, 'employee_id': change.employee.employee_id, 'reason': change.decision_note},
    )


def _scheduled_error(change: PositionChangeRequest, today: date) -> str:
    """Why an approved change cannot take effect today, or ''. The seat may have been given more access since the approval, or the
    approver may have lost theirs, so the approver must still be somebody who may fill this seat."""
    error = next(iter(change_errors(change, today).values()), '')
    if error:
        return error
    refusal = assignment_refusal(change.decided_by, change.employee, change.new_position)
    return 'The position carries access its approver may not hand out any more.' if refusal else ''


def _apply_scheduled(change_id, today: date) -> str:
    """'applied', 'failed' or 'skipped'. The row is locked and re-read, so two workers cannot apply the same change twice."""
    with transaction.atomic():
        change = PositionChangeRequest.objects.select_for_update(skip_locked=True).filter(
            pk=change_id, status=PositionChangeRequest.STATUS_APPROVED, applied_at__isnull=True, effective_date__lte=today,
        ).first()
        if change is None:
            return 'skipped'
        change.employee = User.objects.select_for_update().get(pk=change.employee_id)
        if not change.employee.is_active:
            _close_for_leaver(change)
            return 'skipped'
        error = _scheduled_error(change, today)
        if not error:
            try:
                with transaction.atomic():
                    apply_change(change, None)
                transaction.on_commit(lambda: notices.tell_in_effect(change.pk))
                return 'applied'
            except (ValidationError, IntegrityError, PositionChangeRequired) as exc:
                logger.warning('Scheduled position change %s failed: %s', change_id, type(exc).__name__)
                error = 'Its dates clash with another record.'
        if error != change.apply_error:  # told once per cause, not at every retry
            PositionChangeRequest.objects.filter(pk=change.pk).update(apply_error=error, updated_at=timezone.now())
            AuditLog.objects.create(
                action='position_change_not_applied', module='position_change', object_id=str(change.pk), branch=change.employee.branch or '',
                changes={'request_number': change.request_number, 'employee_id': change.employee.employee_id, 'reason': error},
            )
            transaction.on_commit(lambda: notices.tell_apply_failed(change.pk))
        return 'failed'


def apply_due_changes(today: date | None = None) -> dict[str, int]:
    """Applies every approved change whose effective date has come. Safe to run as often as wanted. The change of somebody whose account
    is disabled waits until it is enabled again."""
    today = today or timezone.localdate()
    counts = {'applied': 0, 'failed': 0, 'skipped': 0}
    due = PositionChangeRequest.objects.filter(
        status=PositionChangeRequest.STATUS_APPROVED, applied_at__isnull=True, effective_date__lte=today, employee__login_disabled=False,
    ).order_by('effective_date', 'decided_at').values_list('pk', flat=True)
    for change_id in list(due):
        try:
            counts[_apply_scheduled(change_id, today)] += 1
        except Exception:  # one broken record must not keep everybody else from their new position
            logger.exception('Scheduled position change %s could not be processed', change_id)
            counts['failed'] += 1
    return counts
