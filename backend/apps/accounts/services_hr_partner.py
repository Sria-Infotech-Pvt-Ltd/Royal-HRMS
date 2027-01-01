"""
The HR approver of a branch (an employee's L1 for leave), taken from the organisation's own configuration.

  1. the HR person set on the branch (Company Codes > HR), when they are active;
  2. otherwise the one active HR person working in that branch, when there is exactly one;
  3. otherwise nobody: with several HR people and none configured, choosing one would be a guess, so the screen asks HR to set
     the branch's HR person instead.
"""
from __future__ import annotations

from apps.accounts.models import User
from core.access import users_with_permission

HR_PERMISSION = 'employees.edit'      # what makes somebody an HR person here
_APPROVE_PERMISSION = 'leave.approve'


def branch_hr_partner(branch_name: str, *, employee: User | None = None) -> User | None:
    """The HR approver for people in `branch_name`; `employee` (who may be HR themselves) is never their own approver."""
    from apps.branch.models import Branch

    name = (branch_name or '').strip()
    if not name:
        return None
    branch = Branch.objects.select_related('hr').filter(branch_name__iexact=name).first()
    own_id = employee.pk if employee is not None else None
    if branch is not None and branch.hr is not None and branch.hr.is_available:
        return branch.hr if branch.hr.pk != own_id else None   # the branch's HR person: nobody stands in for them by guess
    people = User.objects.filter(users_with_permission(HR_PERMISSION), branch__iexact=name, is_active=True, login_disabled=False).exclude(pk=own_id)
    # Only people able to approve count when there are any: a data-entry HR user cannot be anyone's approver.
    approvers = people.filter(pk__in=User.objects.filter(users_with_permission(_APPROVE_PERMISSION)).values('pk'))
    candidates = list((approvers if approvers.exists() else people).distinct()[:2])
    return candidates[0] if len(candidates) == 1 else None


def no_hr_partner_message(branch_name: str) -> str:
    name = (branch_name or '').strip()
    if not name:
        return 'Choose the Company Code to find its HR approver.'
    return f'No HR approver is set for {name}. Set the HR person on this Company Code, or choose one here.'
