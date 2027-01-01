"""
The position change workflow: draft -> submitted (Pending HR Approval) -> approved / rejected / cancelled.

An approved change is the ONLY way a held position changes (services_position_guard.py). A superuser's request is approved by its own
submission (a direct change). Every step runs in one transaction with the
request and the employee locked, so two approvals of the same request, or an approval racing a cancellation, cannot both succeed.
Who may do each step is decided in services_position_change_access.py; what makes a change valid, in services_position_change_rules.py.
"""
from __future__ import annotations

import logging
from datetime import date

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.accounts import services_position_change_notices as notices
from apps.accounts.models import AuditLog, Position, PositionChangeRequest, User
from apps.accounts.services_access_guards import assignment_refusal
from apps.accounts.services_placement import seat_title
from apps.accounts.services_position_change_access import RaiseAccess, cancel_scheduled_refusal, decide_refusal, raise_access, workflow_settings
from apps.accounts.services_position_change_apply import apply_change
from apps.accounts.services_position_change_errors import PositionChangeError
from apps.accounts.services_position_change_files import delete_stored_files
from apps.accounts.services_position_change_history import person_name, record_history
from apps.accounts.services_position_change_rules import (
    MAX_REASON_LENGTH, change_errors, held_placement, missing_field_errors, open_request_error, submission_window_error,
)
from apps.platform_core.models import NumberSeries
from apps.platform_core.services_numbering import allocate

logger = logging.getLogger(__name__)

NUMBER_SERIES = 'POSITION_CHANGE_REQUEST'
DRAFT_FIELDS = (
    'new_position', 'new_department', 'change_type', 'effective_date', 'reason', 'comments', 'override_reason',
)
CLOSED_MESSAGES = {
    PositionChangeRequest.STATUS_DRAFT: 'This request has not been submitted yet.',
    PositionChangeRequest.STATUS_APPROVED: 'This request is already approved.',
    PositionChangeRequest.STATUS_REJECTED: 'This request was already rejected.',
    PositionChangeRequest.STATUS_CANCELLED: 'This request was cancelled.',
}
DIRECT_CHANGE_NOTE = 'Changed directly by a system administrator, without an approval.'
GRANTED_CHANGE_NOTE = 'Changed directly, without an approval: an administrator allowed this person to change positions.'
DATE_CLASH_MESSAGE = 'The position could not be changed because its dates clash with another record. Nothing was saved.'


def _locked(change_id) -> PositionChangeRequest:
    """The request and its employee, locked until the transaction ends."""
    change = PositionChangeRequest.objects.select_for_update().filter(pk=change_id).first()
    if change is None:
        raise PositionChangeError('Request not found.', http_status=404)
    change.employee = User.objects.select_for_update().get(pk=change.employee_id)
    return change


def _audit(actor: User | None, change: PositionChangeRequest, action: str, ip_address: str | None, **details) -> None:
    AuditLog.objects.create(
        user=actor, action=action, module='position_change', object_id=str(change.pk), branch=change.employee.branch or '', ip_address=ip_address,
        changes={
            'request_number': change.request_number, 'employee_id': change.employee.employee_id, 'full_name': change.employee.full_name,
            'position': {'from': change.previous_position_title, 'to': change.new_position_title}, 'change_type': change.change_type,
            'effective_date': str(change.effective_date), **details,
        },
    )


# ── Drafting ───────────────────────────────────────────────────────────────────

def _require_raiser(actor: User, change: PositionChangeRequest) -> RaiseAccess:
    """Checked at every step, not only when the draft is made: the reporting line may have changed since."""
    if change.requested_by_id != actor.pk:
        raise PositionChangeError('Request not found.', http_status=404)
    access = raise_access(actor, change.employee)
    if not access.is_allowed:
        raise PositionChangeError(access.refusal, http_status=403)
    change.is_admin_override = access.is_admin_override
    return access


def save_draft(actor: User, employee: User, data: dict) -> PositionChangeRequest:
    """Creates the actor's draft for `employee`, or updates the one they already have, so a repeated save never leaves two."""
    access = raise_access(actor, employee)
    if not access.is_allowed:
        raise PositionChangeError(access.refusal, http_status=403)
    with transaction.atomic():
        User.objects.select_for_update().get(pk=employee.pk)
        change = (
            PositionChangeRequest.objects.filter(employee=employee, requested_by=actor, status=PositionChangeRequest.STATUS_DRAFT).first()
            or PositionChangeRequest(employee=employee, requested_by=actor)
        )
        return _write_draft(change, access.is_admin_override, data)


def update_draft(actor: User, change_id, data: dict) -> PositionChangeRequest:
    with transaction.atomic():
        change = _locked(change_id)
        _require_raiser(actor, change)
        _require_status(change, PositionChangeRequest.STATUS_DRAFT, 'Only a draft can be edited.')
        return _write_draft(change, change.is_admin_override, data)


def _write_draft(change: PositionChangeRequest, is_admin_override: bool, data: dict) -> PositionChangeRequest:
    for field in DRAFT_FIELDS:
        if field in data:
            setattr(change, field, data[field])
    position = change.new_position
    change.new_position_title = seat_title(position) if position else ''
    change.new_department = position.org_unit.name if position else ''
    change.is_admin_override = is_admin_override
    if not is_admin_override:
        change.override_reason = ''
    change.save()
    return change


def discard_draft(actor: User, change_id) -> None:
    with transaction.atomic():
        change = _locked(change_id)
        if change.requested_by_id != actor.pk:
            raise PositionChangeError('Request not found.', http_status=404)
        _require_status(change, PositionChangeRequest.STATUS_DRAFT, 'Only a draft can be discarded.')
        files = [document.file for document in change.documents.all()]
        change.delete()
        transaction.on_commit(lambda: delete_stored_files(files))


# ── Submitting ─────────────────────────────────────────────────────────────────

def _next_number() -> str:
    NumberSeries.objects.get_or_create(code=NUMBER_SERIES, defaults={
        'entity': 'position_change_request', 'prefix': 'PCR-', 'pattern': '{PREFIX}{YYYY}-{SEQ:5}', 'reset_period': NumberSeries.RESET_YEARLY,
    })
    return allocate(NUMBER_SERIES, on_date=timezone.localdate())


def _require_status(change: PositionChangeRequest, expected: str, message: str = '') -> None:
    if change.status != expected:
        raise PositionChangeError(message or CLOSED_MESSAGES.get(change.status, 'This request is waiting for HR approval.'), http_status=409)


def _submission_errors(change: PositionChangeRequest, today: date) -> dict[str, str]:
    errors = missing_field_errors(change)
    if errors:
        return errors
    window_error = submission_window_error(change.effective_date, today, workflow_settings().max_backdate_days)
    return {**change_errors(change, today), **({'effective_date': window_error} if window_error else {})}


def submit(actor: User, change_id, ip_address: str | None = None) -> PositionChangeRequest:
    today = timezone.localdate()
    try:
        with transaction.atomic():
            change = _locked(change_id)
            access = _require_raiser(actor, change)
            _require_status(change, PositionChangeRequest.STATUS_DRAFT, 'This request was already submitted.')
            blocking = open_request_error(change)
            if blocking:
                raise PositionChangeError(blocking, http_status=409)
            errors = _submission_errors(change, today)
            if errors:
                raise PositionChangeError.from_fields(errors)
            held = held_placement(change.employee, today)
            change.previous_position = held.position if held else None
            change.previous_position_title = seat_title(held.position) if held else ''
            change.previous_department = held.position.org_unit.name if held else (change.employee.department or '')
            change.new_position_title = seat_title(change.new_position)
            change.new_department = change.new_position.org_unit.name
            change.request_number = _next_number()
            change.status = PositionChangeRequest.STATUS_PENDING
            change.submitted_at = timezone.now()
            change.save()
            _audit(actor, change, 'position_change_submitted', ip_address)
            if change.is_admin_override:
                _audit(actor, change, 'position_change_admin_override', ip_address, override_reason=change.override_reason)
            if access.is_direct:
                _apply_directly(change, actor, ip_address, today)
            else:
                transaction.on_commit(lambda: notices.tell_approvers(change.pk))
    except IntegrityError as exc:  # pcr_one_pending_per_employee: somebody else submitted for this employee at the same moment
        raise PositionChangeError('A position change for this employee is already waiting for HR approval.', http_status=409) from exc
    return change


def _apply_directly(change: PositionChangeRequest, actor: User, ip_address: str | None, today: date) -> None:
    """A direct change needs nobody else. Runs inside the submission's transaction: if it cannot take effect, nothing is saved."""
    Position.objects.select_for_update().filter(pk=change.new_position_id).first()
    _require_still_valid(change, actor, today)
    try:
        note = DIRECT_CHANGE_NOTE if actor.is_superuser else GRANTED_CHANGE_NOTE
        _grant(change, actor, note, ip_address, today, action='position_change_direct', reason=change.reason)
    except (ValidationError, IntegrityError) as exc:
        logger.warning('Direct position change %s could not be applied: %s', change.pk, type(exc).__name__)
        raise PositionChangeError(DATE_CLASH_MESSAGE, http_status=409) from exc


# ── Deciding ───────────────────────────────────────────────────────────────────

def _locked_for_decision(actor: User, change_id) -> PositionChangeRequest:
    change = _locked(change_id)
    refusal = decide_refusal(actor, change)
    if refusal:
        raise PositionChangeError(refusal, http_status=403)
    _require_status(change, PositionChangeRequest.STATUS_PENDING)
    return change


def _require_still_valid(change: PositionChangeRequest, actor: User, today: date) -> None:
    held = held_placement(change.employee, today)
    if (held.position_id if held else None) != change.previous_position_id:
        raise PositionChangeError('The employee\'s position changed after this request was raised. Reject it and ask for a new one.', http_status=409)
    if (seat_title(change.new_position), change.new_position.org_unit.name) != (change.new_position_title, change.new_department):
        raise PositionChangeError(
            'The requested position was renamed or moved to another department after this request was raised. Reject it and ask for a new one.',
            http_status=409)
    errors = change_errors(change, today)
    if errors:
        raise PositionChangeError.from_fields(errors, http_status=409)
    refusal = assignment_refusal(actor, change.employee, change.new_position)
    if refusal:
        raise PositionChangeError(refusal.message, http_status=403)


def _close(change: PositionChangeRequest, actor: User, status: str, note: str) -> None:
    if len(note) > MAX_REASON_LENGTH:
        raise PositionChangeError(f'Use at most {MAX_REASON_LENGTH} characters.', field='reason')
    change.status, change.decided_by, change.decided_at, change.decision_note = status, actor, timezone.now(), note
    change.save(update_fields=['status', 'decided_by', 'decided_at', 'decision_note', 'updated_at'])


def _grant(change: PositionChangeRequest, actor: User, note: str, ip_address: str | None, today: date, *, action: str, **details) -> None:
    """Records the approval and moves the employee, now or (scheduled) on the effective date."""
    _close(change, actor, PositionChangeRequest.STATUS_APPROVED, note)
    record_history(change)
    _audit(actor, change, action, ip_address, note=note, requested_by=person_name(change.requested_by), **details)
    if change.effective_date <= today:
        apply_change(change, actor, ip_address)
    transaction.on_commit(lambda: notices.tell_approved(change.pk))


def approve(actor: User, change_id, note: str = '', ip_address: str | None = None) -> PositionChangeRequest:
    today = timezone.localdate()
    try:
        with transaction.atomic():
            change = _locked_for_decision(actor, change_id)
            # The seat too: two requests for the same vacant position may be approved at the same moment by two people.
            Position.objects.select_for_update().filter(pk=change.new_position_id).first()
            _require_still_valid(change, actor, today)
            _grant(change, actor, note.strip(), ip_address, today, action='position_change_approved')
    except (ValidationError, IntegrityError) as exc:
        logger.warning('Position change %s could not be applied: %s', change_id, type(exc).__name__)
        raise PositionChangeError(DATE_CLASH_MESSAGE, http_status=409) from exc
    return change


def reject(actor: User, change_id, reason: str, ip_address: str | None = None) -> PositionChangeRequest:
    if not reason.strip():
        raise PositionChangeError('Enter the reason for rejecting this request.', field='reason')
    with transaction.atomic():
        change = _locked_for_decision(actor, change_id)
        _close(change, actor, PositionChangeRequest.STATUS_REJECTED, reason.strip())
        record_history(change)
        _audit(actor, change, 'position_change_rejected', ip_address, reason=change.decision_note, requested_by=person_name(change.requested_by))
        transaction.on_commit(lambda: notices.tell_rejected(change.pk))
    return change


def cancel(actor: User, change_id, reason: str = '', ip_address: str | None = None) -> PositionChangeRequest:
    """The raiser withdraws a request HR has not decided yet; an HR approver calls off an approved change before its date, with a reason."""
    with transaction.atomic():
        change = _locked(change_id)
        if change.is_scheduled:
            refusal = cancel_scheduled_refusal(actor, change)
            if refusal:
                raise PositionChangeError(refusal, http_status=403)
            if not reason.strip():
                raise PositionChangeError('Enter the reason for cancelling this approved change.', field='reason')
        elif change.requested_by_id != actor.pk:
            raise PositionChangeError('Only the person who raised this request can cancel it.', http_status=403)
        else:
            _require_status(change, PositionChangeRequest.STATUS_PENDING)
        was_approved = change.is_scheduled
        _close(change, actor, PositionChangeRequest.STATUS_CANCELLED, reason.strip())
        record_history(change)
        _audit(actor, change, 'position_change_cancelled', ip_address, reason=change.decision_note, was_approved=was_approved)
        transaction.on_commit(lambda: notices.tell_cancelled(change.pk, was_approved))
    return change
