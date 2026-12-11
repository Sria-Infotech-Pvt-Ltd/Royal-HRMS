"""Who may see/manage whom. Server-side only; mirrors the existing branch-scoped admin rule (no branch = no restriction)."""
from core.permissions import has_perm as _has_perm

MANAGE = 'auto_attendance.manage'
VIEW_EVIDENCE = 'auto_attendance.view_evidence'


def can_manage(user) -> bool:
    return bool(user and user.is_authenticated and _has_perm(user, MANAGE))


def can_view_evidence(user) -> bool:
    return bool(user and user.is_authenticated and _has_perm(user, VIEW_EVIDENCE))


def scope_branch_id(admin):
    """None = unrestricted; otherwise the only branch id the admin may act on."""
    if getattr(admin, 'is_superuser', False):
        return None
    return getattr(admin, 'branch_fk_id', None) or None


def covers_employee(admin, employee) -> bool:
    """True when `employee` is within the admin's scope (their current eligibility branch, else their profile branch)."""
    branch_id = scope_branch_id(admin)
    if branch_id is None:
        return True
    from apps.auto_attendance.services.eligibility import current_row

    row = current_row(employee.pk)
    employee_branch = row.monitoring_branch_id if row else getattr(employee, 'branch_fk_id', None)
    return employee_branch == branch_id
