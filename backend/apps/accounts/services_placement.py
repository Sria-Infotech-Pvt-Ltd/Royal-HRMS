"""
Position-assignment write path — the single place that creates a
`Placement` and keeps `User.designation`/`department` in sync with it.
Moved here from apps/accounts/views.py (formerly `_current_placement`/
`_sync_designation_from_position`, module-private helpers) once a second
consumer (Create Employee's Position picker) needed the exact same
auto-close-prior-placement logic that `PositionPlacementListCreateView`
already had, per this codebase's convention: business logic lives in
services, not views.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import TYPE_CHECKING

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

if TYPE_CHECKING:
    from apps.accounts.models import Placement, Position, PositionChangeRequest, User


def seat_title(position: 'Position') -> str:
    """What the person in this seat is called. The job template only stands for a grade and never names anybody."""
    return position.title


def current_placement(position: 'Position', as_of=None) -> 'Placement | None':
    """The Placement occupying `position` on `as_of` (default: today), or
    None if the seat is vacant on that date."""
    as_of = as_of or timezone.localdate()
    return (
        position.placements
        .filter(effective_from__lte=as_of)
        .filter(Q(effective_to__isnull=True) | Q(effective_to__gte=as_of))
        .select_related('employee')
        .first()
    )


def occupied_seat_refusal(employee: 'User', position: 'Position', as_of=None) -> str | None:
    """Why `employee` cannot be moved into `position` on `as_of` (default today) without pushing someone out, or None when
    the seat is free then (or already theirs). Used where a move must never displace the current holder.

    A seat someone else is due to start in AFTER `as_of` is not vacant either: the new placement would be open-ended and
    overlap theirs, which Placement.full_clean() rejects only when the move is finally applied."""
    from apps.accounts.services_position_guard import is_leaving_before, same_day_refusal

    as_of = as_of or timezone.localdate()
    ended_that_day = same_day_refusal(employee, position, as_of)
    if ended_that_day:
        return ended_that_day
    holder = current_placement(position, as_of)
    if holder is not None and holder.employee_id != employee.pk and not is_leaving_before(holder.employee, as_of):
        return f'"{position.title}" is held by {holder.employee.full_name or holder.employee.employee_id}. Choose a vacant position.'
    upcoming = (
        position.placements.filter(effective_from__gt=as_of).exclude(employee=employee)
        .select_related('employee').order_by('effective_from').first()
    )
    if upcoming is not None:
        who = upcoming.employee.full_name or upcoming.employee.employee_id
        return f'"{position.title}" is taken by {who} from {upcoming.effective_from.isoformat()}. Choose a vacant position.'
    from apps.accounts.services_position_guard import reservation_refusal

    return reservation_refusal(employee, position)


def active_position_for_assignment(position_id: str) -> 'Position | None':
    """The active Position with this id (org unit and job template loaded), or None for an unknown, inactive or malformed id."""
    from django.core.exceptions import ValidationError
    from apps.accounts.models import Position

    try:
        return Position.objects.select_related('org_unit', 'job_template').get(pk=position_id, is_active=True)
    except (Position.DoesNotExist, ValueError, ValidationError):
        return None


def requested_vacant_seat_refusal(employee: 'User', position: 'Position', data) -> str | None:
    """For an employee-record edit: when the request asks for a vacant seat (`position_must_be_vacant`, sent by Org assignment),
    why `position` is not free on the request's effective date, else None. Edit Record's "Reassign Position" leaves the flag off
    and may still replace the holder, as before. A blank or malformed date is checked for today (the edit refuses a malformed
    date itself later on)."""
    if str(data.get('position_must_be_vacant') or '').lower() not in ('true', '1'):
        return None
    try:
        seat_date = datetime.strptime(str(data.get('effective_date') or '').strip(), '%Y-%m-%d').date()
    except ValueError:
        seat_date = None
    return occupied_seat_refusal(employee, position, seat_date)


def org_unit_names_for(employee_ids) -> dict:
    """{employee pk: name of the org unit they sit in today}, for many employees in ONE query.

    This is the single source of truth for the "Department" / "Org unit" shown on screens (profile, drawer, attendance, weekly
    off): the unit of the seat the person holds. The legacy `User.department` text is only a fallback for people with no seat,
    because it is blank for everyone hired onto a Position."""
    from apps.accounts.models import Placement

    today = timezone.localdate()
    rows = (
        Placement.objects.filter(employee_id__in=list(employee_ids), effective_from__lte=today)
        .filter(Q(effective_to__isnull=True) | Q(effective_to__gte=today))
        .values_list('employee_id', 'position__org_unit__name')
    )
    return {employee_id: name for employee_id, name in rows}


def org_unit_name_for(employee: 'User') -> str:
    """One employee's org unit name (see org_unit_names_for); falls back to the legacy department text."""
    return org_unit_names_for([employee.pk]).get(employee.pk) or employee.department or ''


def sync_from_position(position: 'Position', *, force: bool = False, as_of=None) -> None:
    """Push the Position's effective title onto its current holder's (as of
    today, via the current Placement) User.designation, and the nearest
    is_department_level unit in the holder's Org Unit chain (self-first —
    see services_approval.resolve_employee_department_name()) onto
    User.department, when one exists in that chain.

    `as_of` lets a caller that just created/assigned a specific Placement
    look that placement up by ITS effective date rather than today's date —
    without it, current_placement() defaults to today, so a Placement whose
    effective_from is in the future (e.g. bulk-imported/hired employees with
    a future Date of Joining) would resolve to "no current holder" and
    silently skip the designation/department sync entirely, even though
    assign_position() had just called this with force=True specifically to
    set it (QA #59 — Position saved via Placement, but Designation stayed
    blank in the Employee Directory table for anyone whose DOJ is upcoming).

    Each half respects its own *_synced_from_position flag independently —
    designation_synced_from_position and department_synced_from_position —
    so a manual correction to one doesn't silently freeze sync on the
    other, unless force=True (an explicit assignment always wins for both)."""
    from apps.accounts.services_approval import resolve_employee_department_name

    current = current_placement(position, as_of=as_of)
    if current is None:
        return
    holder = current.employee
    update_fields = []

    if force or holder.designation_synced_from_position:
        effective_title = seat_title(position)
        if holder.designation != effective_title or not holder.designation_synced_from_position:
            holder.designation = effective_title
            holder.designation_synced_from_position = True
            update_fields += ['designation', 'designation_synced_from_position']

    if force or holder.department_synced_from_position:
        dept_name = resolve_employee_department_name(holder)
        if dept_name and (holder.department != dept_name or not holder.department_synced_from_position):
            holder.department = dept_name
            holder.department_synced_from_position = True
            update_fields += ['department', 'department_synced_from_position']

    if update_fields:
        holder.save(update_fields=[*update_fields, 'updated_at'])


def vacate_employee(employee: 'User') -> None:
    """Closes out any open Placement for `employee` (effective_to=today),
    freeing the seat. Deactivating/deleting an employee only ever flipped
    User.is_active — the Placement itself was left open indefinitely, so
    Position.holder / current_placement() kept resolving to the departed
    employee forever, permanently under-reporting that seat as filled.
    Call this from every place an employee is deactivated or deleted."""
    from apps.accounts.models import Placement

    open_placement = Placement.objects.filter(employee=employee, effective_to__isnull=True).first()
    if open_placement is None:
        return
    today = timezone.localdate()
    if open_placement.effective_from > today:
        # Never actually started (a future-dated assignment) — nothing to
        # vacate "as of today"; just drop it rather than writing a
        # effective_to before effective_from.
        open_placement.delete()
        return
    open_placement.effective_to = today
    open_placement.save(update_fields=['effective_to', 'updated_at'])


def end_placements_of_departed(position: 'Position') -> None:
    """An approved separation does not end its employee's placement. Before their empty seat is renamed, moved or closed, the placement
    ends on their last working day: the edit would otherwise count as a change of their own position."""
    from apps.accounts.models import User
    from apps.accounts.services_lifecycle_status import approved_last_working_days, ended_separation_q, latest_last_working_day

    departed = User.objects.filter(ended_separation_q())
    for placement in position.placements.filter(effective_to__isnull=True, employee__in=departed).select_related('employee'):
        last_day = latest_last_working_day(placement.employee.date_of_joining, approved_last_working_days(placement.employee))
        placement.effective_to = max(last_day, placement.effective_from)
        placement.save(update_fields=['effective_to', 'updated_at'])


def assign_position(
    employee: 'User', position: 'Position', *, effective_from, effective_to=None,
    note: str = '', created_by: 'User | None' = None, position_change: 'PositionChangeRequest | None' = None,
) -> 'Placement':
    """NO DIRECT POSITION EDITING: only a person's FIRST position may be assigned directly. Moving somebody who has (or had)
    a position needs `position_change`, the approved request being applied; anything else raises PositionChangeRequired, and an
    occupied seat is never taken from its holder (services_position_guard.enforce_assignment).

    Assigns `employee` to `position` starting `effective_from`. Closes
    whichever placement is currently open on that seat (turning "assign"
    and "reassign" into the same operation for the position side), AND
    whichever placement `employee` currently holds elsewhere — required
    because a company-wide "one active position per employee" rule is
    enforced at the DB level (`placement_employee_no_overlap`), so moving
    someone to a different seat would otherwise collide with their own
    still-open placement on the old one. Then syncs designation (always)
    and department (when the nearest is_department_level unit in the
    position's Org Unit chain resolves one) from the position. Returns the
    new Placement."""
    from apps.accounts.models import Placement, Position
    from apps.accounts.services_position_guard import enforce_assignment

    with transaction.atomic():
        # Locked first, so two people cannot be given the same vacant seat at the same moment.
        Position.objects.select_for_update().filter(pk=position.pk).first()
        enforce_assignment(employee, position, effective_from, position_change, effective_to)
        day_before = effective_from - timedelta(days=1)

        prior_on_seat = position.placements.filter(effective_to__isnull=True).first()

        # Already exactly this placement — same employee, same open-ended
        # start date already on this seat. Re-running the close-then-create
        # logic below would try to open a second placement on the same seat
        # starting the same day, which Placement.full_clean() correctly
        # rejects as an overlap (closing "the day before" an identical start
        # date produces an inverted effective_to < effective_from window).
        # A real caller hits this whenever a position is confirmed twice for
        # the same hire — e.g. Add Employee assigns the position at creation
        # time, then Onboarding Approval re-submits that same position for
        # the same employee/date to (re-)derive designation/department.
        if (
            prior_on_seat is not None
            and prior_on_seat.employee_id == employee.id
            and prior_on_seat.effective_from == effective_from
            and effective_to is None
        ):
            placement = prior_on_seat
        else:
            if prior_on_seat is not None and prior_on_seat.effective_from < effective_from:
                prior_on_seat.effective_to = day_before
                prior_on_seat.save(update_fields=['effective_to', 'updated_at'])

            prior_for_employee = (
                Placement.objects.filter(employee=employee, effective_to__isnull=True)
                .exclude(pk=getattr(prior_on_seat, 'pk', None))
                .first()
            )
            if prior_for_employee is not None:
                if prior_for_employee.effective_from < effective_from:
                    prior_for_employee.effective_to = day_before
                    prior_for_employee.save(update_fields=['effective_to', 'updated_at'])
                else:
                    # New assignment starts on or before the prior
                    # placement's own start date (a same-day move to a
                    # different seat, or a back-dated override) — the prior
                    # placement never had any active days before being
                    # superseded, so it is removed outright rather than
                    # given an effective_to earlier than its own
                    # effective_from (which placement_effective_to_gte_from
                    # forbids). Phase 5B Task J fix: the old `< effective_from`
                    # -only check left this branch unhandled, so a same-day
                    # reassignment to a vacant seat fell through to creating
                    # a second open placement for the same employee and hit
                    # placement_employee_no_overlap.
                    prior_for_employee.delete()

            placement = Placement(
                position=position, employee=employee,
                effective_from=effective_from, effective_to=effective_to,
                note=note, created_by=created_by,
            )
            placement.full_clean()  # friendly-path 400 for an overlap the pre-close above didn't resolve
            placement.save()

    sync_from_position(position, force=True, as_of=effective_from)
    return placement
