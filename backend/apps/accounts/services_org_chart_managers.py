"""
Keeps each employee's stored reporting manager ("the immediate head") in step with the org chart.

The rule, in one place:
  - the reporting manager is the chief of the nearest org unit in the employee's chain, walking up when their own unit has none
    (a head therefore reports to the head above). The head may be in any branch. Nobody chooses it by hand;
  - a manager somebody chose by hand before this rule (reporting_manager set, reporting_manager_from_org_chart False) becomes the
    employee's dotted-line manager, so the person who runs the daily work stays the same and no approver is lost;
  - when that employee already has another dotted-line manager, the hand-picked one stays where it is until the org chart has a head
    for them, and is then written to the audit trail;
  - no seat in the org chart, or nobody placed as chief above them, means no reporting manager.

The stored value is a copy of what the org chart says. This module recomputes it, and the receivers in signals.py call it whenever
a placement, a position or an org unit changes; disabling or enabling an account calls it too (services_account_access). Every change leaves a row in the audit trail.
"""
from __future__ import annotations

import logging

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.accounts.models import AuditLog, OrgUnit, Placement, User

logger = logging.getLogger(__name__)

SYNC_ACTION = 'reporting_manager_from_org_chart'


def is_manually_assigned(employee: User) -> bool:
    """A manager somebody picked: stored, and not copied from the org chart."""
    return employee.reporting_manager_id is not None and not employee.reporting_manager_from_org_chart


def _current_placements(employee_ids) -> dict:
    today = timezone.localdate()
    rows = (
        Placement.objects.filter(employee_id__in=list(employee_ids), effective_from__lte=today)
        .filter(Q(effective_to__isnull=True) | Q(effective_to__gte=today))
        .select_related('position')
    )
    found: dict = {}
    for placement in rows:
        found.setdefault(placement.employee_id, []).append(placement)
    return found


def _chief_for(employee: User, placements: list, page_cache: dict) -> User | None:
    from apps.accounts.services_approval import resolve_employee_org_unit_chief
    from apps.accounts.services_reporting_line import _chain_from_placement, _usable

    chain = _chain_from_placement(placements[0], page_cache) if placements else []
    chief = resolve_employee_org_unit_chief(employee, chain=chain, chief_cache=page_cache.setdefault('chiefs', {}))
    return chief if _usable(chief, employee) else None


def org_chart_manager_for(employee: User) -> User | None:
    """The immediate head the org chart gives this one employee today, or None."""
    return _chief_for(employee, _current_placements([employee.pk]).get(employee.pk, []), {})


def _dotted_line_after(employee: User, chief: User | None) -> int | None:
    """Who the dotted-line manager is once the reporting manager follows the org chart: a manager chosen by hand moves there when
    the place is free and the org chart does not name the same person anyway."""
    is_moved = is_manually_assigned(employee) and employee.dotted_line_manager_id is None
    if is_moved and (chief is None or chief.pk != employee.reporting_manager_id):
        return employee.reporting_manager_id
    return employee.dotted_line_manager_id


def _is_waiting_for_a_head(employee: User, chief: User | None) -> bool:
    """A hand-picked manager who fits nowhere else yet: another dotted-line manager is set and no head is placed above."""
    return (
        chief is None and is_manually_assigned(employee)
        and employee.dotted_line_manager_id not in (None, employee.reporting_manager_id)
    )


def _audit_row(employee: User, chief: User | None, dotted_line_id, names: dict) -> AuditLog:
    changes = {
        'employee_id': employee.employee_id, 'full_name': employee.full_name,
        'reporting_manager': {'from': names.get(employee.reporting_manager_id, ''), 'to': names.get(chief.pk, '') if chief else ''},
    }
    if dotted_line_id != employee.dotted_line_manager_id:
        changes['dotted_line_manager'] = {'from': '', 'to': names.get(dotted_line_id, '')}
    return AuditLog(action=SYNC_ACTION, module='employees', object_id=str(employee.pk), changes=changes, branch=employee.branch or '')


def _save(changed: list) -> None:
    """`changed`: (employee, chief, dotted-line manager id). The employees and their audit rows are saved together."""
    ids = {pk for employee, chief, dotted in changed for pk in (employee.reporting_manager_id, chief.pk if chief else None, dotted) if pk}
    names = {user.pk: f'{user.full_name} ({user.employee_id})' for user in User.objects.filter(pk__in=ids)}
    with transaction.atomic():
        for employee, chief, dotted_line_id in changed:
            User.objects.filter(pk=employee.pk).update(
                reporting_manager=chief, reporting_manager_from_org_chart=chief is not None,
                dotted_line_manager_id=dotted_line_id, updated_at=timezone.now(),
            )
        AuditLog.objects.bulk_create([_audit_row(employee, chief, dotted, names) for employee, chief, dotted in changed])


def sync_employees(employees, *, dry_run: bool = False) -> list:
    """Bring each employee's stored manager in line with the org chart.

    Returns [(employee, old_manager_id, new_manager_id)] for every employee whose record changed (or would, for a dry run)."""
    candidates = list(employees)
    if not candidates:
        return []
    placements = _current_placements(employee.pk for employee in candidates)
    page_cache: dict = {}
    changed = []
    for employee in candidates:
        chief = _chief_for(employee, placements.get(employee.pk, []), page_cache)
        if _is_waiting_for_a_head(employee, chief):
            continue
        dotted_line_id = _dotted_line_after(employee, chief)
        before = (employee.reporting_manager_id, employee.reporting_manager_from_org_chart, employee.dotted_line_manager_id)
        if before != (chief.pk if chief else None, chief is not None, dotted_line_id):
            changed.append((employee, chief, dotted_line_id))
    if changed and not dry_run:
        _save(changed)
    return [(employee, employee.reporting_manager_id, chief.pk if chief else None) for employee, chief, _dotted in changed]


def _units_with_descendants(unit_ids) -> set:
    children: dict = {}
    for unit_id, parent_id in OrgUnit.objects.values_list('id', 'parent_id'):
        children.setdefault(parent_id, []).append(unit_id)
    found, stack = set(), list(unit_ids)
    while stack:
        unit_id = stack.pop()
        if unit_id in found:
            continue
        found.add(unit_id)
        stack.extend(children.get(unit_id, []))
    return found


def resync_units(unit_ids, *, dry_run: bool = False) -> list:
    """Everyone currently seated in these org units or any unit below them (their chain runs through the changed units)."""
    units = _units_with_descendants(unit_ids)
    today = timezone.localdate()
    seated = (
        Placement.objects.filter(position__org_unit_id__in=units, effective_from__lte=today)
        .filter(Q(effective_to__isnull=True) | Q(effective_to__gte=today))
        .values_list('employee_id', flat=True)
    )
    return sync_employees(User.objects.filter(pk__in=list(seated), is_active=True), dry_run=dry_run)


def resync_team_of(head: User) -> list:
    """Everyone below the head seats `head` holds today. Their manager is the next head up while `head` is disabled, and `head` again
    once the account is enabled."""
    today = timezone.localdate()
    units = (
        Placement.objects.filter(employee=head, position__is_chief=True, effective_from__lte=today)
        .filter(Q(effective_to__isnull=True) | Q(effective_to__gte=today))
        .values_list('position__org_unit_id', flat=True)
    )
    return resync_units(list(units))


def resync_all(*, dry_run: bool = False) -> list:
    """Every active employee."""
    return sync_employees(User.objects.filter(is_active=True).exclude(employee_id=''), dry_run=dry_run)
