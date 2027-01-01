"""
In-app (and phone) notices of the position change workflow. Called after the transaction commits, so nobody is ever told about
something that was rolled back. `_notify` never raises: a notice that cannot be sent does not undo a decision.
"""
from __future__ import annotations

import logging

from apps.accounts.models import PositionChangeRequest, User
from apps.notifications.manager_notices import inform_managers
from apps.notifications.signals import _notify
from core.date_utils import format_date_display

logger = logging.getLogger(__name__)

MODULE = 'position_change'
TYPE_REQUEST = 'position_change_request'    # for the people who raise and decide: opens the request
TYPE_EMPLOYEE = 'position_changed'          # for the employee: opens their own employment details


def _load(change_id) -> PositionChangeRequest | None:
    return PositionChangeRequest.objects.select_related('employee', 'requested_by', 'decided_by').filter(pk=change_id).first()


def _name(user: User) -> str:
    return user.full_name or user.employee_id or 'the employee'


def _tell_requester(change: PositionChangeRequest, title: str, message: str) -> None:
    is_own_act = change.requested_by_id == change.decided_by_id   # a superuser's direct change: they know
    if change.requested_by.is_available and not is_own_act:
        _notify(change.requested_by, title, message, TYPE_REQUEST, MODULE, str(change.pk), change.decided_by)


def is_celebrated(change: PositionChangeRequest) -> bool:
    """A promotion that has taken effect already sends "Congratulations on Your Promotion!" (the PromotionRecord signal)."""
    return bool(
        change.applied_at and change.change_type == PositionChangeRequest.TYPE_PROMOTION
        and change.previous_position_title != change.new_position_title
    )


def tell_approvers(change_id) -> None:
    from apps.accounts.services_position_change_access import approvers_for, unblockers_for

    change = _load(change_id)
    if change is None:
        return
    message = (
        f'{_name(change.requested_by)} requested a position change for {_name(change.employee)} to {change.new_position_title}, '
        f'effective {format_date_display(change.effective_date)} ({change.request_number}).'
    )
    approvers = approvers_for(change)
    for approver in approvers:
        _notify(approver, 'Position Change Request Pending Your Approval', message, TYPE_REQUEST, MODULE, str(change.pk), change.requested_by, category='approval')
    if approvers:
        return
    logger.warning('Position change %s has nobody who can decide it', change.pk)
    for person in unblockers_for(change):
        _notify(
            person, 'Position Change Request Has No Approver', f'{message} Nobody can approve it yet: name an approver in Position Change settings.',
            TYPE_REQUEST, MODULE, str(change.pk), change.requested_by, category='approval',
        )


def tell_approved(change_id) -> None:
    change = _load(change_id)
    if change is None:
        return
    effective = format_date_display(change.effective_date)
    _tell_requester(
        change, 'Position Change Approved',
        f'{change.request_number} is approved: {_name(change.employee)} moves to {change.new_position_title}, effective {effective}.',
    )
    if change.employee.is_available and not is_celebrated(change):
        _notify(
            change.employee, 'Your Position Change Is Approved', f'Your new position is {change.new_position_title}, effective {effective}.',
            TYPE_EMPLOYEE, MODULE, str(change.pk), change.decided_by,
        )
    if not is_celebrated(change):   # a promotion in effect tells the managers itself
        inform_managers(
            change.employee, 'Position Change in Your Team', f'{_name(change.employee)} moves to {change.new_position_title}, effective {effective}.',
            'promotion', 'promotion', told=(change.requested_by, change.decided_by),
        )


def tell_rejected(change_id) -> None:
    change = _load(change_id)
    if change is not None:
        _tell_requester(
            change, 'Position Change Rejected',
            f'{change.request_number} for {_name(change.employee)} was rejected. Reason: {change.decision_note}',
        )


def tell_cancelled(change_id, was_approved: bool) -> None:
    """A withdrawn request is the raiser's own act and concerns nobody else. Calling off an APPROVED change is told to both people
    who were told it was coming."""
    change = _load(change_id)
    if change is None or not was_approved:
        return
    _tell_requester(change, 'Position Change Cancelled', f'{change.request_number} for {_name(change.employee)} was cancelled. Reason: {change.decision_note}')
    if change.employee.is_available:
        _notify(
            change.employee, 'Your Position Change Is Cancelled',
            f'Your move to {change.new_position_title} will not take place. Your position stays the same.',
            TYPE_EMPLOYEE, MODULE, str(change.pk), change.decided_by,
        )


def tell_in_effect(change_id) -> None:
    change = _load(change_id)
    if change is not None and change.employee.is_available and not is_celebrated(change):
        _notify(
            change.employee, 'Your New Position Starts Today', f'Your position is now {change.new_position_title}.',
            TYPE_EMPLOYEE, MODULE, str(change.pk), change.decided_by,
        )


def tell_apply_failed(change_id) -> None:
    """The approver has to act: until then the employee keeps the old position. If they left, whoever decides requests now is told."""
    from apps.accounts.services_position_change_access import approvers_for, holds_approver_permissions

    change = _load(change_id)
    if change is None:
        return
    message = f'{change.request_number} for {_name(change.employee)} could not take effect. {change.apply_error} Cancel it or free the position.'
    is_approver_here = change.decided_by is not None and holds_approver_permissions(change.decided_by)
    for person in [change.decided_by] if is_approver_here else approvers_for(change):
        _notify(person, 'Approved Position Change Could Not Take Effect', message, TYPE_REQUEST, MODULE, str(change.pk), None, category='approval')
