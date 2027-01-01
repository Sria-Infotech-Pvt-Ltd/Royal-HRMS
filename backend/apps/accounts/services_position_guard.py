"""
NO DIRECT POSITION EDITING. The rule, in one place:

  * the FIRST position of a person who never held one (hire, import, onboarding) is given directly;
  * any other position is reached only through an approved PositionChangeRequest (services_position_change.py). A superuser, and
    somebody an administrator allowed to (services_position_editors), approves their own by submitting it, so they change a position
    directly, but through the same record;
  * a filled seat keeps its title, org unit and job template. Only a superuser may correct the title and the job template
    (seat_edit_refusal); the holder's designation follows and is recorded (services_seat_edit).

services_placement.assign_position() is the only code that creates a Placement and calls enforce_assignment() first, so every door
(employee edit, org chart, bulk move, onboarding approval, personnel actions, scheduled actions, imports) is covered, including one
added later. The doors also ask direct_change_refusal() themselves, only to answer with a clear message before doing any work.
"""
from __future__ import annotations

from datetime import timedelta
from typing import TYPE_CHECKING

from django.db.models import Q
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import APIException

if TYPE_CHECKING:
    from datetime import date

    from apps.accounts.models import Placement, Position, PositionChangeRequest, User

DIRECT_CHANGE_MESSAGE = (
    'A position cannot be changed here. The reporting manager raises a position change request (Change Position on the '
    'employee\'s record) and HR approves it.'
)


HELD_POSITION_MESSAGE = (
    'An active employee keeps their position until an approved change or separation ends it. Use Change Position or Separation instead.'
)
KEPT_PLACEMENT_MESSAGE = 'Position history cannot be deleted. Only a first position that has not started yet can be cancelled.'
HELD_DATES_MESSAGE = 'This employee already holds this position. The date they started in it cannot be changed here.'
OWN_SEAT_MESSAGE = 'You cannot change your own position. Ask another administrator.'

# What stays as it is while somebody holds the seat: the title and the org unit are the holder's designation and department, and the
# job template sets their grade.
SEAT_IDENTITY_FIELDS = ('title', 'org_unit', 'job_template')
# What a superuser may still correct on a filled seat (user decision, 31 Dec 2026): the holder stays in the same seat and unit. The org
# unit is not in this list: it moves the holder to another department, which is a position change.
SUPERUSER_SEAT_FIELDS = frozenset({'title', 'job_template'})


class PositionChangeRequired(APIException):
    """A code path tried to move somebody without an approved request. Views turn it into a 409 with the message."""
    status_code = status.HTTP_409_CONFLICT
    default_detail = DIRECT_CHANGE_MESSAGE
    default_code = 'position_change_required'


def latest_placement(employee: 'User') -> 'Placement | None':
    """The placement with the latest start: the seat held today, one starting later, or the last one held."""
    from apps.accounts.models import Placement

    return Placement.objects.filter(employee=employee).select_related('position').order_by('-effective_from').first()


def direct_change_refusal(employee: 'User', position: 'Position | None', until: 'date | None' = None) -> str | None:
    """Why `employee` may not be put on `position` outside the workflow, or None: a first position, or the one already held.
    Re-sending the held position with an end date (`until`) would take it away, so that is refused as well."""
    latest = latest_placement(employee)
    if latest is None:
        return None
    if position is not None and latest.position_id == position.pk:
        return HELD_POSITION_MESSAGE if until is not None else None
    return DIRECT_CHANGE_MESSAGE


def held_dates_refusal(employee: 'User', position: 'Position', start: 'date') -> str | None:
    """Giving somebody the seat they hold again, with another start date, would rewrite since when they hold it."""
    held = latest_placement(employee)
    is_held = held is not None and held.position_id == position.pk and held.effective_to is None
    return HELD_DATES_MESSAGE if is_held and held.effective_from != start else None


def placement_is_kept(placement: 'Placement', today: 'date') -> bool:
    """True unless `placement` is somebody's first position and has not started: only that one may be cancelled outright."""
    from apps.accounts.models import Placement

    has_other = Placement.objects.filter(employee_id=placement.employee_id).exclude(pk=placement.pk).exists()
    return has_other or placement.effective_from <= today


def is_leaving_before(employee: 'User', on_date: 'date') -> bool:
    """True when the employee's approved last working day is before `on_date`, so their seat may be filled from that day."""
    from apps.accounts.models import User
    from apps.accounts.services_lifecycle_status import ended_separation_q

    return User.objects.filter(ended_separation_q(on_date), pk=employee.pk).exists()


def same_day_refusal(employee: 'User', position: 'Position', on_date: 'date') -> str | None:
    """Deactivating somebody ends their placement the same day, and a seat has one holder a day: it is free from the day after."""
    last = (
        position.placements.filter(effective_from__lte=on_date, effective_to__gte=on_date, employee__is_active=False)
        .exclude(employee=employee).order_by('-effective_to').first()
    )
    if last is None:
        return None
    return f'"{position.title}" is free from {(last.effective_to + timedelta(days=1)).strftime("%d-%m-%Y")}. Choose that date or a later one.'


def displacement_refusal(employee: 'User', position: 'Position', on_date: 'date') -> str | None:
    """Assigning an occupied seat used to end the holder's placement, which took their position away without any request."""
    holder = (
        position.placements.filter(effective_to__isnull=True, employee__is_active=True)
        .exclude(employee=employee).select_related('employee').first()
    )
    if holder is None or is_leaving_before(holder.employee, on_date):
        return None
    name = holder.employee.full_name or holder.employee.employee_id
    return f'"{position.title}" is held by {name}. Choose a vacant position.'


def reservation_refusal(employee: 'User', position: 'Position') -> str | None:
    """A seat promised to someone by an approved change that has not taken effect yet cannot be given to anybody else."""
    from apps.accounts.models import PositionChangeRequest

    reserved = (
        PositionChangeRequest.objects
        .filter(new_position=position, status=PositionChangeRequest.STATUS_APPROVED, applied_at__isnull=True, employee__is_active=True)
        .exclude(employee=employee).first()
    )
    if reserved is None:
        return None
    return f'"{position.title}" is reserved by an approved position change ({reserved.request_number}). Choose another position.'


def _reserved_claim(position: 'Position') -> str | None:
    from apps.accounts.models import PositionChangeRequest

    promised = PositionChangeRequest.objects.filter(
        new_position=position, status=PositionChangeRequest.STATUS_APPROVED, applied_at__isnull=True, employee__is_active=True).first()
    return f'reserved by an approved position change ({promised.request_number})' if promised else None


def seat_in_use(position: 'Position') -> str | None:
    """Who has a claim on this seat, in words ("held by ..."), or None when it is free: an active employee who holds it now or is
    due to start in it, or an approved change that has not taken effect yet. Somebody whose last working day has passed has none."""
    held_now_or_later = Q(effective_to__isnull=True) | Q(effective_to__gte=timezone.localdate())
    from apps.accounts.models import User
    from apps.accounts.services_lifecycle_status import ended_separation_q

    placement = (
        position.placements.filter(held_now_or_later, employee__is_active=True).exclude(employee__in=User.objects.filter(ended_separation_q()))
        .select_related('employee').order_by('effective_from').first()
    )
    if placement is not None:
        return f'held by {placement.employee.full_name or placement.employee.employee_id}'
    return _reserved_claim(position)


def seat_edit_refusal(actor: 'User', position: 'Position', data: dict) -> str | None:
    """Why `actor` may not save these fields on the seat itself, or None. Retitling a filled seat, or moving it to another unit,
    would change its holder's position without a request; only a superuser may correct the title and the job template. A seat promised
    by an approved change stays as it was approved. Nobody edits their own seat: heading a unit also grants team access."""
    from apps.accounts.services_access_guards import holds_position

    changed = {name for name, value in data.items() if getattr(position, name) != value}
    if not changed:
        return None
    if holds_position(actor, position):
        return OWN_SEAT_MESSAGE
    locked = changed & set(SEAT_IDENTITY_FIELDS)
    if not locked:
        return None
    is_correction = actor.is_superuser and locked <= SUPERUSER_SEAT_FIELDS
    claim = _reserved_claim(position) if is_correction else seat_in_use(position)
    if claim is None:
        return None
    return f'"{position.title}" is {claim}, so its title, org unit and job template cannot be changed. Use Change Position for the employee instead.'


def seat_deactivation_refusal(position: 'Position') -> str | None:
    """A deactivated seat gives its holder nothing any more, so it must be free first."""
    claim = seat_in_use(position)
    return f'"{position.title}" is {claim}, so it cannot be deactivated.' if claim else None


def _is_authorised(employee: 'User', position: 'Position', on_date: 'date', request: 'PositionChangeRequest | None') -> bool:
    """`request` is re-read from the database, so an unsaved or edited copy authorises nothing."""
    from apps.accounts.models import PositionChangeRequest

    return request is not None and PositionChangeRequest.objects.filter(
        pk=request.pk, status=PositionChangeRequest.STATUS_APPROVED, applied_at__isnull=True,
        employee=employee, new_position=position, effective_date=on_date,
    ).exists()


def enforce_assignment(
    employee: 'User', position: 'Position', on_date: 'date', request: 'PositionChangeRequest | None', until: 'date | None' = None,
) -> None:
    """Raises PositionChangeRequired unless this assignment is a first position, the seat already held, or an approved change."""
    if not _is_authorised(employee, position, on_date, request):
        refusal = direct_change_refusal(employee, position, until)
        if refusal:
            raise PositionChangeRequired(refusal)
    refusal = (
        displacement_refusal(employee, position, on_date) or same_day_refusal(employee, position, on_date)
        or reservation_refusal(employee, position)
    )
    if refusal:
        raise PositionChangeRequired(refusal)
