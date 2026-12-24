"""
Shared approval-chain resolution for every two-stage (L1/L2) request
workflow — leave, attendance correction, work-from-home, and any future
one. Previously copy-pasted identically into apps/hrms/views/leave.py and
apps/attendance/services_hr_corrections.py; extracted here once a third
consumer (work-from-home) needed the exact same logic.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from apps.accounts.models import Role, User


def resolve_approver(role: 'Role | None', employee: 'User') -> 'User | None':
    """Resolve a Role FK to the actual User approver for a given employee."""
    if role is None:
        return None
    if role.can_manage_team:
        return getattr(employee, 'reporting_manager', None)
    return getattr(employee, 'hr', None)


def employee_branch(employee):
    """The Branch row of the employee's branch (User.branch holds its name), or None."""
    name = (getattr(employee, 'branch', '') or '').strip()
    if not name:
        return None
    from apps.branch.models import Branch
    return Branch.objects.filter(branch_name__iexact=name).order_by('pk').first()


def effective_rule(employee, workflow_type: str):
    """The rule for the employee's branch if one is set, else the company default."""
    from core.cache_service import ApprovalWorkflowCacheService
    branch = employee_branch(employee) if employee is not None else None
    if branch is not None:
        rule = ApprovalWorkflowCacheService.get_rule(workflow_type, branch.pk)
        if rule is not None:
            return rule
    return ApprovalWorkflowCacheService.get_rule(workflow_type)


def selected_approver(user_id, employee):
    """The specific employee chosen on the rule, read fresh (the rule itself may be
    cached), if they can still approve for this employee; else None."""
    if not user_id:
        return None
    from apps.accounts.models import User
    from apps.hrms.services_separation import is_eligible_approver
    user = User.objects.select_related('role').filter(pk=user_id).first()
    return user if is_eligible_approver(user, employee) else None


def rule_level_approver(rule, level: int, employee):
    """One level of a rule: the selected employee, else the role-based approver."""
    role = getattr(rule, f'l{level}_approver_role')
    if role is None:
        return None
    return selected_approver(getattr(rule, f'l{level}_approver_user_id'), employee) or resolve_approver(role, employee)


def resolve_approval_chain(employee: 'User', workflow_type: str) -> tuple:
    """
    Return (l1_approver, l2_approver) for the given employee and workflow.
    Checks EmployeeApprovalOverride first, then the rule of the employee's branch,
    then the company default rule. On a rule, a level's selected employee is used
    when set and eligible; otherwise the level's role decides (resolve_approver).
    """
    from apps.accounts.models import EmployeeApprovalOverride

    override = EmployeeApprovalOverride.objects.filter(
        employee=employee, workflow_type=workflow_type,
    ).first()
    if override:
        return _only_eligible(employee, override.l1_override, override.l2_override)

    rule = effective_rule(employee, workflow_type)
    if not rule:
        return None, None

    l1 = rule_level_approver(rule, 1, employee)
    l2 = rule_level_approver(rule, 2, employee)
    return _only_eligible(employee, l1, l2)


def _only_eligible(employee, l1, l2) -> tuple:
    """Never route a request to an inactive or separated approver, or to the requester.
    An ineligible L1 is skipped (the request goes straight to L2, as when no L1 exists);
    an ineligible L2 is replaced by the requester's HR, else a Branch Admin of their
    branch (apps.hrms.services_separation.fallback_approver), else left unassigned."""
    from apps.hrms.services_separation import fallback_approver, is_eligible_approver
    if l1 is not None and not is_eligible_approver(l1, employee):
        l1 = None
    if l2 is not None and not is_eligible_approver(l2, employee):
        l2 = fallback_approver(employee, exclude=[l2, l1])
    return l1, l2
