"""
Who heads an employee's department, read from the organisation chart. Nobody is ever picked by name or at random.

The rule, in one place:
  1. start at the employee's own org unit, or at the nearest unit above it marked "department" (OrgUnit.is_department_level);
  2. the head is the active person placed in that unit's chief position today;
  3. a unit with no head hands over to the unit above it, and so on up the chart;
  4. nobody is their own head: the head of a unit is headed by the unit above.

When no unit up the line has a head, there is no department head: the screens say so, and the approval chain falls back along
the employee's own reporting line (department_head_approver).
"""
from __future__ import annotations

from dataclasses import dataclass

from django.db.models import Q
from django.utils import timezone

from apps.accounts.models import OrgUnit, Placement, Position, User


@dataclass(frozen=True)
class DepartmentHead:
    user: User | None
    department: str = ''    # the department that was asked about ('' when the employee has no seat in the org chart)
    headed_unit: str = ''   # the unit whose head was found: another name than `department` when it was inherited from above

    @property
    def is_inherited(self) -> bool:
        return self.user is not None and self.headed_unit != self.department


def _department_line(unit_ids: list, is_from_department: bool) -> list[OrgUnit]:
    """The units to look for a head in, nearest first: from the nearest department-level unit when one is marked."""
    units = {unit.id: unit for unit in OrgUnit.objects.filter(id__in=unit_ids)}
    line = [units[unit_id] for unit_id in unit_ids if unit_id in units]
    if not is_from_department:
        return line
    marked = next((index for index, unit in enumerate(line) if unit.is_department_level), 0)
    return line[marked:]


def heads_today(units: list[OrgUnit]) -> dict:
    today = timezone.localdate()
    rows = (
        Placement.objects.filter(
            position__org_unit__in=units, position__is_chief=True, position__is_active=True, employee__is_active=True, employee__login_disabled=False,
            effective_from__lte=today,
        )
        .filter(Q(effective_to__isnull=True) | Q(effective_to__gte=today))
        .select_related('employee', 'position').order_by('effective_from')
    )
    heads: dict = {}
    for placement in rows:
        heads.setdefault(placement.position.org_unit_id, placement.employee)
    return heads


def _find(unit_ids: list, excluded_ids: set, *, is_from_department: bool = True) -> DepartmentHead:
    line = _department_line(unit_ids, is_from_department)
    if not line:
        return DepartmentHead(None)
    heads = heads_today(line)
    for unit in line:
        head = heads.get(unit.id)
        if head is not None and head.pk not in excluded_ids:
            return DepartmentHead(head, department=line[0].name, headed_unit=unit.name)
    return DepartmentHead(None, department=line[0].name)


def department_head(employee: User, *, excluding: tuple = ()) -> DepartmentHead:
    """The head of `employee`'s department. `excluding` skips people who already act at another stage of the same request."""
    from apps.accounts.services_approval import resolve_employee_org_unit_chain
    return _find(resolve_employee_org_unit_chain(employee), {employee.pk, *(person.pk for person in excluding if person)})


def unit_ids_of(position: Position) -> list:
    """The units above somebody hired into `position`, nearest first. A hire into the head's own seat starts one unit up."""
    unit_ids, unit = [], position.org_unit
    while unit is not None and unit.id not in unit_ids:
        unit_ids.append(unit.id)
        unit = unit.parent
    return unit_ids[1:] if position.is_chief else unit_ids


def department_head_for_position(position: Position, *, excluding: tuple = ()) -> DepartmentHead:
    """The department head of somebody about to be hired into `position`."""
    return _find(unit_ids_of(position), {person.pk for person in excluding if person})


def _can_approve(person: User, workflow_type: str) -> bool:
    from apps.accounts.services_approver_assignment import APPROVER_PERMISSION, WORKFLOW_APPROVE_PERMISSION
    from core.permissions import has_perm
    return has_perm(person, WORKFLOW_APPROVE_PERMISSION.get(workflow_type, APPROVER_PERMISSION))


def department_head_approver(employee: User, workflow_type: str, l1: User | None) -> User | None:
    """L2 when it belongs to the department head: that head, else the employee's own line (reporting manager, reporting
    approver, company HR/admin). Never the person who already decides at L1, and always someone able to approve this kind of
    request. With nobody left the answer is None, and the first stage is then the final one."""
    from apps.accounts.services_reporting_line import resolve_approver_route

    head = department_head(employee, excluding=(l1,)).user
    if head is not None and _can_approve(head, workflow_type):
        return head
    return resolve_approver_route(
        employee, exclude_sources=('branch_hr',),
        accepts=lambda person: (l1 is None or person.pk != l1.pk) and _can_approve(person, workflow_type),
    ).user


def _name(user: User) -> str:
    return user.full_name or user.email


def head_stage_note(head: DepartmentHead, approver: User | None) -> str:
    """What to say beside the department head stage. '' when the department's own head decides."""
    if head.user is not None and approver is not None and head.user.pk == approver.pk:
        return f'{head.department} has no head of its own. {_name(approver)} heads {head.headed_unit}, the unit above it.' if head.is_inherited else ''
    if head.user is not None:
        problem = f'{_name(head.user)} heads {head.headed_unit} but has no permission to approve this request.'
    elif head.department:
        problem = f'No department head is assigned for {head.department} in the organisation chart.'
    else:
        problem = 'No position in the organisation chart, so no department head can be found.'
    return f'{problem} {_name(approver)} approves instead.' if approver is not None else f'{problem} The first approval is then the final one.'
