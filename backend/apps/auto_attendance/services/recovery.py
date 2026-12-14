"""Evidence-backed recovery requests decided through AIRA's existing L1/L2 approver chain.

The approver chain and the stage-permission rule are the existing ones (apps.accounts.services_approval and
services_hr_corrections._can_approve_at_stage, which only reads l1/l2 approver ids and the employee). The existing
AttendanceCorrection WRITE path is deliberately NOT used: approving it creates AttendancePunch rows and runs
AttendanceProcessorService.process_day, which would change official, payroll-visible attendance. Approval here only
appends an AutoCorrection overlay and recalculates the Smart Geo summary.
"""
import logging
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from apps.auto_attendance.models import AutoCorrectionRequest
from apps.auto_attendance.services import audit, corrections, rules
from apps.auto_attendance.services.config import FeatureUnavailable, require_feature_enabled
from apps.auto_attendance.services.device_lifecycle import translate_feature_error
from apps.auto_attendance.services.eligibility import current_row
from apps.auto_attendance.services.errors import AutoApiError
from apps.auto_attendance.services.scope import day_in_scope

logger = logging.getLogger(__name__)
EMPLOYEE_KINDS = ('ADD_EVENT', 'CORRECT_TIME', 'EXCLUDE_EVENT')


def request_view(row: AutoCorrectionRequest) -> dict:
    return {
        'id': str(row.pk), 'employeeId': str(row.employee_id), 'workingDate': row.working_date.isoformat(), 'kind': row.kind,
        'payload': row.payload, 'reason': row.reason, 'status': row.status, 'basisRevision': row.basis_revision,
        'l1Status': row.l1_status, 'l2Status': row.l2_status, 'createdAt': row.created_at, 'decidedAt': row.decided_at,
    }


def _chain(employee):
    from apps.accounts.models import ApprovalWorkflowRule
    from apps.accounts.services_approval import resolve_approval_chain

    return resolve_approval_chain(employee, ApprovalWorkflowRule.WORKFLOW_ATTENDANCE_CORRECTION)


def create_request(employee, *, working_date, kind, payload, reason) -> AutoCorrectionRequest:
    try:
        require_feature_enabled()
    except FeatureUnavailable as exc:
        raise translate_feature_error(exc)
    eligibility = current_row(employee.pk)
    if kind not in EMPLOYEE_KINDS or eligibility is None:
        raise AutoApiError('INVALID_REQUEST', 'This recovery request is not allowed.', 400)
    today = timezone.localdate()
    if working_date > today or working_date < today - timedelta(days=rules.get('recovery_lookback_days')):
        raise AutoApiError('INVALID_DATE', f'Requests can cover the last {rules.get('recovery_lookback_days')} days only.', 400)
    clean = corrections._validate_payload(kind, payload)
    corrections._check_time_in_day(clean, working_date)   # refuse now what approval would refuse later
    reason = (reason or '').strip()
    if not corrections.MIN_REASON <= len(reason) <= corrections.MAX_REASON:
        raise AutoApiError('INVALID_REASON', 'A reason of 3 to 300 characters is required.', 400)
    l1, l2 = _chain(employee)
    row = AutoCorrectionRequest.objects.create(
        employee=employee, working_date=working_date, kind=kind, payload=clean, reason=reason,
        basis_revision=corrections.current_revision(employee.pk, working_date), l1_approver=l1, l2_approver=l2,
        status=AutoCorrectionRequest.STATUS_PENDING if (l1 or not l2) else AutoCorrectionRequest.STATUS_L2_PENDING,
    )
    audit.record(employee, 'auto_attendance_recovery_requested', object_id=row.pk, changes={'kind': kind, 'working_date': str(working_date)})
    _notify_first_approver(row)
    return row


def _notify_first_approver(row: AutoCorrectionRequest) -> None:
    from apps.notifications.signals import _notify

    approver = row.l1_approver if row.status == AutoCorrectionRequest.STATUS_PENDING else row.l2_approver
    if approver is not None:
        _notify(
            approver, 'Smart attendance recovery request',
            f'{row.employee.full_name or row.employee.email} submitted a recovery request for {row.working_date}.',
            'regularization', 'regularization', f'autogeo-req:{row.pk}', created_by=row.employee, for_approver=True,
        )


def cancel_request(employee, request_id) -> AutoCorrectionRequest:
    with transaction.atomic():
        row = AutoCorrectionRequest.objects.select_for_update().filter(pk=request_id, employee=employee).first()
        if row is None:
            raise AutoApiError('NOT_FOUND', 'Request not found.', 404)
        if row.status not in (AutoCorrectionRequest.STATUS_PENDING, AutoCorrectionRequest.STATUS_L2_PENDING):
            raise AutoApiError('ALREADY_DECIDED', 'This request was already decided.', 409)
        row.status = AutoCorrectionRequest.STATUS_CANCELLED
        row.save(update_fields=['status', 'updated_at'])
    return row


def decide(request_id, actor, *, approve: bool, remarks: str = '', basis_revision: str | None = None, ip_address=None) -> AutoCorrectionRequest:
    from apps.attendance.services_hr_corrections import _can_approve_at_stage

    with transaction.atomic():
        row = AutoCorrectionRequest.objects.select_for_update().select_related('employee').filter(pk=request_id).first()
        if row is None:
            raise AutoApiError('NOT_FOUND', 'Request not found.', 404)
        stage = {'pending': 'l1', 'l2_pending': 'l2'}.get(row.status)
        if stage is None:
            raise AutoApiError('ALREADY_DECIDED', 'This request was already decided.', 409)
        if row.employee_id == actor.pk or not _can_approve_at_stage(actor, row, stage):
            raise AutoApiError('NOT_AUTHORIZED', 'You are not authorised to act on this request at this stage.', 403)
        assigned = actor.pk in (row.l1_approver_id, row.l2_approver_id)
        if not assigned and not day_in_scope(actor, row.employee_id, row.working_date):  # not the named approver: branch scope applies
            raise AutoApiError('NOT_AUTHORIZED', 'You are not authorised to act on this request at this stage.', 403)
        if stage == 'l2' and row.l1_approver_id == actor.pk:
            raise AutoApiError('NOT_AUTHORIZED', 'The second approval must come from a different person.', 403)
        _apply_stage(row, actor, stage, approve, remarks[:300])
        if row.status == AutoCorrectionRequest.STATUS_APPROVED:
            corrections.append_correction(
                employee=row.employee, working_date=row.working_date, kind=row.kind, payload=row.payload, reason=row.reason,
                basis_revision=basis_revision or row.basis_revision,  # default to what the request was raised against
                created_by=actor, request=row, ip_address=ip_address,
            )
        row.save()
        audit.record(actor, 'auto_attendance_recovery_decided', object_id=row.pk, changes={'stage': stage, 'approved': approve}, ip_address=ip_address)
    if row.status == AutoCorrectionRequest.STATUS_L2_PENDING:
        _notify_first_approver(row)
    return row


def _apply_stage(row, actor, stage: str, approve: bool, remarks: str) -> None:
    now = timezone.now()
    result = 'approved' if approve else 'rejected'
    if stage == 'l1':
        row.l1_approver, row.l1_status, row.l1_remarks, row.l1_actioned_at = actor, result, remarks, now
        if not approve:
            row.status = AutoCorrectionRequest.STATUS_REJECTED
        elif row.l2_approver_id:
            row.status = AutoCorrectionRequest.STATUS_L2_PENDING
        else:
            row.status = AutoCorrectionRequest.STATUS_APPROVED
    else:
        row.l2_approver, row.l2_status, row.l2_remarks, row.l2_actioned_at = actor, result, remarks, now
        row.status = AutoCorrectionRequest.STATUS_APPROVED if approve else AutoCorrectionRequest.STATUS_REJECTED
    if row.status in (AutoCorrectionRequest.STATUS_APPROVED, AutoCorrectionRequest.STATUS_REJECTED):
        row.decided_at = now
