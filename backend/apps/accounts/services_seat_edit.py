"""What an edit of the seat itself (its title or org unit) means for the person in it. Who may edit is decided in
services_position_guard.seat_edit_refusal()."""
from __future__ import annotations

from typing import TYPE_CHECKING

from django.db.models import Q
from django.utils import timezone

from apps.accounts.services_placement import current_placement, sync_from_position

if TYPE_CHECKING:
    from datetime import date

    from apps.accounts.models import Placement, Position, User

# What the holder's designation and department are taken from. A grade or a job template says nothing about either.
NAMING_FIELDS = frozenset({'title', 'org_unit'})


def _titled_placement(position: 'Position', today: 'date') -> 'Placement | None':
    """Whose designation this seat gives today: its holder's, or that of a newcomer whose first day in it is still ahead."""
    from apps.accounts.models import Placement

    current = current_placement(position, today)
    if current is not None:
        return current
    upcoming = position.placements.filter(effective_from__gt=today).select_related('employee').order_by('effective_from').first()
    if upcoming is None:
        return None
    sits_elsewhere = Placement.objects.filter(employee=upcoming.employee, effective_from__lte=today).filter(
        Q(effective_to__isnull=True) | Q(effective_to__gte=today)).exists()
    return None if sits_elsewhere else upcoming


def sync_after_seat_edit(position: 'Position', *, actor: 'User', ip_address: str | None = None) -> None:
    """sync_from_position() after the seat itself was edited. The person in it then has another designation or department although
    nobody requested it, so it is written to their own history too, not only to the position's."""
    from apps.accounts.models import AuditLog, User

    today = timezone.localdate()
    placement = _titled_placement(position, today)
    if placement is None:
        return
    person = placement.employee
    fields = ('designation', 'department')
    before = [getattr(person, name) for name in fields]
    sync_from_position(position, as_of=max(placement.effective_from, today))
    after = User.objects.values_list(*fields).get(pk=person.pk)
    changes = {name: {'from': old, 'to': new} for name, old, new in zip(fields, before, after) if old != new}
    if changes:
        AuditLog.objects.create(
            user=actor, action='employee_updated', module='employees', object_id=str(person.pk), branch=person.branch, ip_address=ip_address,
            changes={'employee_id': person.employee_id, 'full_name': person.full_name, **changes},
        )
