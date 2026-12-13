"""Who may see/manage whom. Server-side only; mirrors the existing branch-scoped admin rule (no branch = no restriction)."""
from core.permissions import has_perm as _has_perm

MANAGE = 'auto_attendance.manage'
MANAGE_ALL = 'auto_attendance.manage_all_branches'
NO_BRANCH = 0  # a branch id that matches nothing: a manager without a branch can act on nobody
VIEW_EVIDENCE = 'auto_attendance.view_evidence'


def can_manage(user) -> bool:
    return bool(user and user.is_authenticated and _has_perm(user, MANAGE))


def can_view_evidence(user) -> bool:
    return bool(user and user.is_authenticated and _has_perm(user, VIEW_EVIDENCE))


def scope_branch_id(admin):
    """None = unrestricted (superuser, or holder of auto_attendance.manage_all_branches); otherwise the only branch id the
    admin may act on. Deny by default: a manager with no resolvable branch gets NO_BRANCH, which matches nobody."""
    if getattr(admin, 'is_superuser', False) or _has_perm(admin, MANAGE_ALL):
        return None
    return getattr(admin, 'branch_fk_id', None) or NO_BRANCH


def day_in_scope(admin, employee_id, working_date) -> bool:
    """Scope for one employee-DAY: the day belongs to the branch it was recorded at, not to wherever the employee works now.
    After a transfer, the new branch's manager cannot reach days recorded at the old branch. Unrestricted admins always pass."""
    scope = scope_branch_id(admin)
    if scope is None:
        return True
    from apps.auto_attendance.services.calc_inputs import resolve_branch_id

    return resolve_branch_id(employee_id, working_date) == scope


def covers_employee(admin, employee) -> bool:
    """True when `employee` is within the admin's scope (their current eligibility branch, else their profile branch)."""
    branch_id = scope_branch_id(admin)
    if branch_id is None:
        return True
    from apps.auto_attendance.services.eligibility import current_row

    row = current_row(employee.pk)
    employee_branch = row.monitoring_branch_id if row else getattr(employee, 'branch_fk_id', None)
    return employee_branch == branch_id
