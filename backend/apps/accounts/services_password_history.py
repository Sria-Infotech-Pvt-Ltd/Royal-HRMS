"""
Admin Changed Employee Passwords (Organization): recording administrator password changes and reading them back.

record_admin_password_change() is called by Change Password inside its own transaction, after the password is set, so only a
successful change is recorded. No password is ever stored here (see models_password_history).

The page lists only employees whose password an administrator has changed (changed_by_admin), one row each, with the latest
change (with_latest_change); the earlier changes are the employee's history (changes_of). Who sees whom: the same employees as
Change Password itself. manageable_employees() narrows the list the way views.shared._employee_out_of_branch_scope narrows one
employee (settings.edit: everyone; a team manager: their direct reports; anyone else with a company code: employees of that
company code), and a superuser only to a superuser.
"""
from __future__ import annotations

from django.db.models import Exists, OuterRef, Q, QuerySet, Subquery
from django.db.models.functions import Coalesce
from django.utils import timezone

from apps.accounts.models import AuditLog, EmployeePasswordChange, Placement, User

# What the employee's own password flows write to the audit log (change password, forgot password, activation link).
SELF_SERVICE_PASSWORD_ACTIONS = ('password_changed', 'password_reset', 'account_activated')


def record_admin_password_change(*, employee: User, actor: User, audit_log: AuditLog | None, ip_address: str | None):
    """The history row for one successful administrator password change, with the employee's details as they are now."""
    return EmployeePasswordChange.objects.create(
        employee=employee, changed_by=actor, changed_at=timezone.now(),
        employee_code=employee.employee_id or '', employee_name=employee.full_name or employee.email,
        branch=employee.branch or '', department=employee.department or '', designation=employee.designation or '',
        changed_by_name=actor.full_name or actor.email, ip_address=ip_address or None, audit_log=audit_log,
    )


def manageable_employees(user: User) -> QuerySet:
    """Every employee `user` may act on here (the caller has already checked they may manage accounts at all). Portal
    candidates (no employee ID yet) are not employees."""
    from core.access import can_manage_team, direct_reports
    from core.permissions import has_perm

    employees = User.objects.exclude(employee_id='')
    if not user.is_superuser:
        employees = employees.exclude(is_superuser=True)
    if has_perm(user, 'settings.edit'):
        return employees
    if can_manage_team(user):
        return employees.filter(direct_reports(user))
    if user.branch:
        return employees.filter(_in_branch(user.branch))
    return employees


def _in_branch(branch: str) -> Q:
    """The employee is in `branch`; one not yet given a company code counts by their candidate record's, as in the
    single-employee check."""
    from apps.recruitment.models import Candidate

    candidate_in_branch = Candidate.objects.filter(portal_user_id=OuterRef('pk'), branch__branch_name=branch)
    return Q(branch=branch) | (Q(branch='') & Exists(candidate_in_branch))


def changed_by_admin(employees: QuerySet) -> QuerySet:
    """Only those whose password an administrator has changed at least once."""
    return employees.filter(Exists(EmployeePasswordChange.objects.filter(employee_id=OuterRef('pk'))))


def with_current_department(employees: QuerySet) -> QuerySet:
    """`current_department`, as the Employee Directory shows it: the org unit of the seat they hold now, or the department text
    on the employee when they hold none. The column, the filter and its choices all use this one value."""
    seats = Placement.objects.filter(employee_id=OuterRef('pk'), effective_to__isnull=True).order_by('-effective_from')
    return employees.annotate(
        current_department=Coalesce(Subquery(seats.values('position__org_unit__name')[:1]), 'department'),
    )


def department_names(employees: QuerySet) -> list[str]:
    """The departments of these employees (from with_current_department), for the department filter."""
    names = employees.order_by().values_list('current_department', flat=True).distinct()
    return sorted(name for name in names if name)


def search_employees(employees: QuerySet, text: str) -> QuerySet:
    """One box for both: part of the name or part of the employee ID."""
    text = text.strip()
    return employees.filter(Q(full_name__icontains=text) | Q(employee_id__icontains=text)) if text else employees


def with_latest_change(employees: QuerySet) -> QuerySet:
    """Each employee with their latest administrator change, most recent change first. `changed_by_employee_since`: they chose
    their own password after it, so the assigned one no longer works."""
    latest = EmployeePasswordChange.objects.filter(employee_id=OuterRef('pk')).order_by('-changed_at', '-pk')
    chosen_since = AuditLog.objects.filter(
        user_id=OuterRef('pk'), action__in=SELF_SERVICE_PASSWORD_ACTIONS, created_at__gt=OuterRef('last_changed_at'),
    )
    return employees.select_related('branch_fk').annotate(
        last_change_id=Subquery(latest.values('pk')[:1]),
        last_changed_at=Subquery(latest.values('changed_at')[:1]),
        last_changed_by=Subquery(latest.values('changed_by_name')[:1]),
    ).annotate(changed_by_employee_since=Exists(chosen_since)).order_by('-last_changed_at', 'pk')


def changes_of(employee: User) -> QuerySet:
    """Every administrator change of one employee's password, newest first (the first one is the latest)."""
    return EmployeePasswordChange.objects.filter(employee=employee).order_by('-changed_at', '-pk')
