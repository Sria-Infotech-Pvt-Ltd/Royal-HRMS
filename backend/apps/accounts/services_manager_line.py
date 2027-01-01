"""
The managers of an employee, read from the organisation chart, and who approves what. Nobody is picked by name or at random.

  reporting manager    the available person (User.is_available: works here, account not disabled) in the head seat of the employee's own unit, or of the nearest unit above with one. A
                       vacant head seat is passed over. Never chosen by hand. Decides promotions, appraisals and separations.
  dotted-line manager  chosen for the employee (User.dotted_line_manager). Runs the daily work, so daily requests (leave,
                       attendance, work from home, timesheets) go to this person first. Without one: the reporting manager.
  L1 of a request      the dotted-line manager, else the reporting manager.
  L2 of a request      the next manager above the reporting manager who can act. Never HR by default, never chosen by hand.
  nobody above yet     any approver of the employee's branch; without one, a company admin (last_resort_approver).

A manager somebody chose by hand before this rule (stored as reporting_manager without the "from the org chart" flag) counts as
the dotted-line manager until services_org_chart_managers moves them there, so no employee loses their approver on the way.
"""
from __future__ import annotations

from django.db.models import Q

from apps.accounts.models import OrgUnit, Position, User

NO_MANAGER_NOTE = 'No manager is placed above this position in the organisation chart yet.'


def _usable(person: User | None, employee: User | None) -> bool:
    return person is not None and person.is_available and (employee is None or person.pk != employee.pk)


def heads_above(unit_ids: list, *, excluded_ids: set | None = None) -> list[User]:
    """The active heads of these units, in the order given (nearest first), each person once."""
    from apps.accounts.services_department_head import heads_today

    if not unit_ids:
        return []
    heads = heads_today(list(OrgUnit.objects.filter(id__in=unit_ids)))
    line, seen = [], set(excluded_ids or ())
    for unit_id in unit_ids:
        person = heads.get(unit_id)
        if person is not None and person.pk not in seen:
            seen.add(person.pk)
            line.append(person)
    return line


def managers_above(employee: User) -> list[User]:
    """Everybody above `employee` in the organisation chart, nearest first. The first one is the reporting manager."""
    from apps.accounts.services_approval import resolve_employee_org_unit_chain

    return heads_above(resolve_employee_org_unit_chain(employee), excluded_ids={employee.pk})


def managers_above_position(position: Position) -> list[User]:
    """managers_above() for somebody who is about to be hired into `position`."""
    from apps.accounts.services_department_head import unit_ids_of

    return heads_above(unit_ids_of(position))


def dotted_line_manager(employee: User) -> User | None:
    """The day-to-day manager: the one set for the employee, else a manager chosen by hand before the org chart decided."""
    if _usable(employee.dotted_line_manager, employee):
        return employee.dotted_line_manager
    if not employee.reporting_manager_from_org_chart and _usable(employee.reporting_manager, employee):
        return employee.reporting_manager
    return None


def set_dotted_line_manager(employee: User, chosen: User | None) -> list[str]:
    """Puts HR's choice on `employee` (not saved) and returns the changed columns. An older hand-picked reporting manager stood in for
    this choice until now, so the reporting manager starts to follow the organisation chart at the same time."""
    employee.dotted_line_manager = chosen
    if employee.reporting_manager_id is None or employee.reporting_manager_from_org_chart:
        return ['dotted_line_manager']
    from apps.accounts.services_org_chart_managers import org_chart_manager_for

    employee.reporting_manager = org_chart_manager_for(employee)
    employee.reporting_manager_from_org_chart = employee.reporting_manager is not None
    return ['dotted_line_manager', 'reporting_manager', 'reporting_manager_from_org_chart']


def _deciding_permission(workflow_type: str) -> str:
    from apps.accounts.services_approver_assignment import APPROVER_PERMISSION, WORKFLOW_APPROVE_PERMISSION

    return WORKFLOW_APPROVE_PERMISSION.get(workflow_type, APPROVER_PERMISSION)


def can_decide(person: User, workflow_type: str) -> bool:
    """Whether `person` holds the permission to decide a request of this kind."""
    from core.permissions import has_perm

    return has_perm(person, _deciding_permission(workflow_type))


def branch_approver_exists(employee: User, workflow_type: str) -> bool:
    """Whether somebody in the employee's branch (or without a branch) may decide a request that names nobody: the same rule the
    approval screens use (leave_shared._can_hr_access_request)."""
    from core.access import users_with_permission

    branch = (employee.branch or '').strip()
    may_decide = users_with_permission(_deciding_permission(workflow_type))
    pool = User.objects.filter(may_decide, is_active=True, login_disabled=False).exclude(pk=employee.pk)
    return pool.filter(Q(branch__iexact=branch) | Q(branch='')).exists() if branch else pool.exists()


def last_resort_approver(employee: User, workflow_type: str) -> User | None:
    """With nobody above the employee and no approver in the branch: a company admin, so the request is not refused for want of
    somebody to decide it. None while the branch has its own approver."""
    from core.access import users_with_permission

    if branch_approver_exists(employee, workflow_type):
        return None
    admins = User.objects.filter(users_with_permission('settings.edit') | Q(is_superuser=True), is_active=True, login_disabled=False)
    candidates = admins.exclude(pk=employee.pk).order_by('is_superuser', 'date_joined')
    return next((person for person in candidates if can_decide(person, workflow_type)), None)


def first_of(dotted: User | None, line: list[User], workflow_type: str) -> User | None:
    """L1 of a daily request: the dotted-line manager, else the reporting manager (`line` is nearest first). Someone who holds no
    permission to decide this kind of request is passed over, so a request never waits for a person who cannot act on it."""
    candidates = [*([dotted] if dotted is not None else []), *line]
    return next((person for person in candidates if can_decide(person, workflow_type)), None)


def next_of(first: User | None, line: list[User], workflow_type: str) -> User | None:
    """L2: the next manager above the reporting manager who can decide, skipping vacant seats and whoever already acts at L1.
    With nobody further up, the reporting manager is the second level of a request the dotted-line manager decided first."""
    taken = first.pk if first is not None else None
    return next((person for person in [*line[1:], *line[:1]] if person.pk != taken and can_decide(person, workflow_type)), None)


def first_approver(employee: User, workflow_type: str, *, line: list[User] | None = None) -> User | None:
    return first_of(dotted_line_manager(employee), managers_above(employee) if line is None else line, workflow_type)


def next_level_approver(employee: User, workflow_type: str, first: User | None, *, line: list[User] | None = None) -> User | None:
    return next_of(first, managers_above(employee) if line is None else line, workflow_type)


def managers_to_inform(employee: User) -> list[User]:
    """The reporting manager and the dotted-line manager, each once: the people employee communications go to."""
    from apps.accounts.services_reporting_line import resolve_manager

    people, seen = [], {employee.pk}
    for person in (resolve_manager(employee), dotted_line_manager(employee)):
        if person is not None and person.is_available and person.pk not in seen:
            seen.add(person.pk)
            people.append(person)
    return people
