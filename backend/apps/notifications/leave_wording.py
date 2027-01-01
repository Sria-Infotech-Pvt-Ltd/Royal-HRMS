"""
Who decided a leave request, in words. The stages follow the approval rules (HR first and the department head second by default),
so a message must name the role of the person who actually decided, never assume "manager first, HR second".
"""
from __future__ import annotations


def approver_role(employee, approver) -> str:
    """'HR', 'Dotted-line Manager', 'Reporting Manager', 'Department Head', 'Next-level Manager' or 'Approver'. No named approver means
    the branch's HR team decided. Somebody with two of these roles is named by the one the approval rule asks for."""
    from apps.accounts.services_approval import follows_org_chart, workflow_rule
    from apps.accounts.services_approval_chain import stage_kinds
    from apps.accounts.services_department_head import department_head
    from apps.accounts.services_manager_line import dotted_line_manager, managers_above
    from apps.accounts.services_reporting_line import resolve_manager_with_source

    if approver is None:
        return 'HR'
    dotted, manager = dotted_line_manager(employee), resolve_manager_with_source(employee).reporting_manager
    if follows_org_chart(workflow_rule('leave')):
        if dotted is not None and approver.pk == dotted.pk:
            return 'Dotted-line Manager'
        if manager is not None and approver.pk == manager.pk:
            return 'Reporting Manager'
        if approver.pk in {person.pk for person in managers_above(employee)}:
            return 'Next-level Manager'
    if approver.pk == employee.hr_id:
        return 'HR'
    head = department_head(employee).user
    is_manager = manager is not None and approver.pk == manager.pk
    is_head = head is not None and approver.pk == head.pk
    if is_head and (not is_manager or 'department_head' in stage_kinds('leave')):
        return 'Department Head'
    if is_manager:
        return 'Reporting Manager'
    return 'Dotted-line Manager' if dotted is not None and approver.pk == dotted.pk else 'Approver'


def approver_name(approver, role: str) -> str:
    return (approver.full_name or approver.email) if approver else role


def decided_by(employee, approver) -> tuple[str, str]:
    """(name, role) for a message such as 'approved by Asha Rao (Department Head)'."""
    role = approver_role(employee, approver)
    return approver_name(approver, role), role


def forwarded_to(employee, approver) -> str:
    """Who has the request now: 'HR', or 'Asha Rao (Department Head)'."""
    role = approver_role(employee, approver)
    return 'HR' if role == 'HR' else f'{approver_name(approver, role)} ({role})'
