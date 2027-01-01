"""
What makes a position change request acceptable. Checked when it is submitted and again, against the data of that moment, when it is
approved and when a scheduled one takes effect: a seat may have been filled or a manager may have left in between.
"""
from __future__ import annotations

from datetime import date, timedelta

from apps.accounts.models import Placement, Position, PositionChangeRequest, User
from apps.accounts.services_approver_assignment import KIND_DOTTED_LINE, approver_refusal
from apps.accounts.services_lifecycle_status import ended_separation_q
from apps.accounts.services_placement import occupied_seat_refusal
from apps.accounts.services_position_guard import is_leaving_before
from core.date_utils import format_date_display

MAX_DAYS_AHEAD = 365
MAX_REASON_LENGTH = 1000
MAX_COMMENTS_LENGTH = 2000


def held_placement(employee: User, on_date: date) -> Placement | None:
    """The placement in force on `on_date`, else the one that starts next (somebody hired who has not joined yet)."""
    placements = Placement.objects.filter(employee=employee).select_related('position__org_unit', 'position__job_template')
    in_force = placements.filter(effective_from__lte=on_date).exclude(effective_to__lt=on_date).first()
    return in_force or placements.filter(effective_from__gt=on_date).order_by('effective_from').first()


def _date_error(change: PositionChangeRequest, held: Placement | None) -> str | None:
    """The new position must start after the one it replaces, or that one would vanish from the employee's record."""
    if is_leaving_before(change.employee, change.effective_date):
        return 'The employee leaves before this date (approved separation).'
    joining = change.employee.date_of_joining
    if joining and change.effective_date < joining:
        return f'The effective date cannot be before the joining date ({format_date_display(joining)}).'
    if held is not None and change.effective_date <= held.effective_from:
        return f'The effective date must be after {format_date_display(held.effective_from)}, when the current position started.'
    if held is None:
        last = Placement.objects.filter(employee=change.employee, effective_to__isnull=False).order_by('-effective_to').first()
        if last is not None and change.effective_date <= last.effective_to:
            return f'The effective date must be after {format_date_display(last.effective_to)}, when the last position ended.'
    return None


def submission_window_error(effective_date: date, today: date, max_backdate_days: int) -> str | None:
    if effective_date < today - timedelta(days=max_backdate_days):
        return f'The effective date cannot be more than {max_backdate_days} days in the past.'
    if effective_date > today + timedelta(days=MAX_DAYS_AHEAD):
        return 'The effective date cannot be more than a year ahead.'
    return None


def _position_error(change: PositionChangeRequest, held: Placement | None) -> str | None:
    position = change.new_position
    if not position.is_active or not position.org_unit.is_active:
        return f'"{position.title}" is no longer active. Choose another position.'
    if held is not None and held.position_id == position.pk:
        return 'The employee already holds this position.'
    return occupied_seat_refusal(change.employee, position, change.effective_date)


def _manager_error(change: PositionChangeRequest) -> str | None:
    """Only requests from before the organisation chart decided name a manager; that person becomes the dotted-line manager."""
    if change.new_reporting_manager_id is None:
        return None
    return approver_refusal(change.new_reporting_manager, change.employee, KIND_DOTTED_LINE)


def missing_field_errors(change: PositionChangeRequest) -> dict[str, str]:
    errors = {}
    if change.new_position_id is None:
        errors['new_position'] = 'Choose the new position.'
    if not change.change_type:
        errors['change_type'] = 'Choose the change type.'
    if change.effective_date is None:
        errors['effective_date'] = 'Enter the effective date.'
    if not change.reason.strip():
        errors['reason'] = 'Enter the reason for the change.'
    if change.is_admin_override and not change.override_reason.strip():
        errors['override_reason'] = 'Say why this is raised by an administrator.'
    return errors


def change_errors(change: PositionChangeRequest, today: date) -> dict[str, str]:
    """{field: message} for everything that stops this change from taking effect as things stand today."""
    held = held_placement(change.employee, today)
    checks = {
        'employee': None if change.employee.is_active else 'This employee is no longer active.',
        'new_position': _position_error(change, held),
        'effective_date': _date_error(change, held),
        'new_reporting_manager': _manager_error(change),
    }
    return {field: message for field, message in checks.items() if message}


def open_request_error(change: PositionChangeRequest) -> str | None:
    """One change at a time: nothing else may be waiting for HR, or approved and waiting for its date."""
    others = PositionChangeRequest.objects.filter(employee_id=change.employee_id).exclude(pk=change.pk)
    if others.filter(status=PositionChangeRequest.STATUS_PENDING).exists():
        return 'A position change for this employee is already waiting for HR approval.'
    scheduled = others.filter(status=PositionChangeRequest.STATUS_APPROVED, applied_at__isnull=True).first()
    if scheduled is not None:
        return f'{scheduled.request_number} is approved and takes effect on {format_date_display(scheduled.effective_date)}. Wait until then, or ask HR to cancel it.'
    return None


def vacant_positions(employee: User, as_of: date) -> list[Position]:
    """Active seats `employee` could take on `as_of`: nobody holds them then or later, and no approved change reserves them."""
    taken = Placement.objects.exclude(effective_to__lt=as_of).exclude(employee__in=User.objects.filter(ended_separation_q(as_of))).values('position_id')
    reserved = PositionChangeRequest.objects.filter(
        status=PositionChangeRequest.STATUS_APPROVED, applied_at__isnull=True, employee__is_active=True,
    ).exclude(employee=employee).values('new_position_id')
    seats = (
        Position.objects.filter(is_active=True, org_unit__is_active=True)
        .exclude(pk__in=taken).exclude(pk__in=reserved)
        .select_related('org_unit', 'job_template').order_by('org_unit__name', 'title')
    )
    return list(seats)
