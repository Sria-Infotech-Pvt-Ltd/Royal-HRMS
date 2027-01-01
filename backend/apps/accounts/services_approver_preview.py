"""
Who an employee's managers and approvers are, with a plain message when the organisation chart names nobody.

Shown in the hire wizard before the employee exists (from the position) and on the employee record. The answers come from the same
functions the approval chain uses, so what is shown is what will be applied.
"""
from __future__ import annotations

from apps.accounts.models import ApprovalWorkflowRule, Position, User
from apps.accounts.services_approval import resolve_rule_approver, workflow_rule
from apps.accounts.services_approver_assignment import LEAVE, user_ref
from apps.accounts.services_department_head import DepartmentHead, department_head, department_head_for_position
from apps.accounts.services_hr_partner import branch_hr_partner, no_hr_partner_message
from apps.accounts.services_manager_line import (
    NO_MANAGER_NOTE, dotted_line_manager, first_of, managers_above, managers_above_position, next_of,
)

NO_FIRST_APPROVER = 'Nobody is placed above this position yet. Until then, a leave approver in the branch decides.'
NO_SECOND_APPROVER = 'Nobody is placed further up in the organisation chart, so the first approval is the final one.'


def _entry(user: User | None, message: str = '') -> dict:
    return {'user': user_ref(user), 'message': message}


def _head_entry(head: DepartmentHead) -> dict:
    if head.user is not None:
        return _entry(head.user, f'{head.department} has no head of its own, so this is the head of {head.headed_unit}.' if head.is_inherited else '')
    where = f'for {head.department} ' if head.department else ''
    return _entry(None, f'No department head is assigned {where}in the organisation chart. Assign one there.')


def _other_stage_entry(rule, level: str, *, position: Position | None, branch: str, employee: User | None, first: User | None) -> dict:
    """A stage the company gave to HR, the department head or one named person (Settings > Approval Rules)."""
    kind = getattr(rule, f'{level}_approver_kind')
    if kind == ApprovalWorkflowRule.APPROVER_HR:
        partner = (employee.hr if employee is not None else None) or branch_hr_partner(branch, employee=employee)
        return _entry(partner, '' if partner else no_hr_partner_message(branch))
    if kind == ApprovalWorkflowRule.APPROVER_DEPARTMENT_HEAD:
        if employee is not None:
            return _head_entry(department_head(employee, excluding=(first,)))
        return _head_entry(department_head_for_position(position, excluding=(first,))) if position else _entry(None)
    if kind == ApprovalWorkflowRule.APPROVER_PERSON:
        person = resolve_rule_approver(rule, level, employee or User())
        return _entry(person, '' if person else 'The person named in the approval rule is not available.')
    return _entry(None)


def automatic_approvers(*, position: Position | None = None, branch: str = '', employee: User | None = None,
                        dotted_line: User | None = None) -> dict:
    """{'reporting_manager', 'l1', 'l2'}: each {'user', 'message'}. Give `employee`, or `position` and `branch` for a hire.
    `dotted_line` is the dotted-line manager already chosen for a hire."""
    rule = workflow_rule(LEAVE)
    if employee is not None:
        line, dotted, branch = managers_above(employee), dotted_line_manager(employee), employee.branch
    else:
        line, dotted = managers_above_position(position) if position else [], dotted_line
    context = {'position': position, 'branch': branch, 'employee': employee}

    if rule.l1_approver_kind == ApprovalWorkflowRule.APPROVER_REPORTING_MANAGER:
        first = first_of(dotted, line, LEAVE)
        l1 = _entry(first, '' if first else NO_FIRST_APPROVER)
    else:
        l1 = _other_stage_entry(rule, 'l1', first=None, **context)
        first = User.objects.filter(pk=l1['user']['id']).first() if l1['user'] else None

    if rule.l2_approver_kind == ApprovalWorkflowRule.APPROVER_NEXT_MANAGER:
        second = next_of(first, line, LEAVE)
        l2 = _entry(second, '' if second or first is None else NO_SECOND_APPROVER)
    else:
        l2 = _other_stage_entry(rule, 'l2', first=first, **context)
    return {'reporting_manager': _entry(line[0] if line else None, '' if line else NO_MANAGER_NOTE), 'l1': l1, 'l2': l2}
