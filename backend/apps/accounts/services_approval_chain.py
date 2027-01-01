"""
Who will approve an employee's request, stage by stage, described for people to read.

Used before a leave request is submitted (so nobody submits into a chain that cannot finish), on the employee dashboard, and
on the HR profile. It adds nothing to the decision itself: the approvers come from resolve_approval_chain(), the same function
the request is routed with, so what is shown is what will happen.
"""
from __future__ import annotations

from apps.accounts.models import ApprovalWorkflowRule, EmployeeApprovalOverride, User
from apps.accounts.services_approval import _named_person, follows_org_chart, resolve_approval_chain, workflow_rule
from apps.accounts.services_approver_assignment import APPROVER_PERMISSION, LEAVE, user_ref
from apps.accounts.services_approver_preview import NO_FIRST_APPROVER, NO_SECOND_APPROVER
from apps.accounts.services_department_head import department_head, head_stage_note
from apps.accounts.services_manager_line import branch_approver_exists, dotted_line_manager
from apps.accounts.services_reporting_line import resolve_manager_with_source
from core.access import can_manage_team
from core.permissions import has_perm

STAGE_ASSIGNED, STAGE_SKIPPED, STAGE_MISSING = 'assigned', 'skipped', 'missing'
NOBODY_AVAILABLE = 'Nobody is available to approve this request. Ask HR to assign an approver first.'
ADMIN_DECIDES = 'Nobody is placed above this position yet and the branch has no leave approver, so a company admin decides.'

# What an approver is to the employee, for a screen to name beside the person ('' for HR, a department head or a named person).
ROLE_DOTTED_LINE, ROLE_REPORTING_MANAGER, ROLE_NEXT_MANAGER = 'dotted_line_manager', 'reporting_manager', 'next_manager'
# First stages that apply to every employee: they do not depend on having a reporting manager.
_STAGES_FOR_EVERYONE = (ApprovalWorkflowRule.APPROVER_HR, ApprovalWorkflowRule.APPROVER_DEPARTMENT_HEAD)


def stage_kinds(workflow_type: str) -> tuple[str, str]:
    """(L1 kind, L2 kind) of the workflow's approval rule; blank where the rule names nobody."""
    rule = workflow_rule(workflow_type)
    return rule.l1_approver_kind, rule.l2_approver_kind


def stage_labels(workflow_type: str) -> tuple[str, str]:
    """What the two stages are called on a screen, following the approval rule."""
    l1_kind, l2_kind = stage_kinds(workflow_type)
    second = {ApprovalWorkflowRule.APPROVER_DEPARTMENT_HEAD: 'L2 approver (department head)', ApprovalWorkflowRule.APPROVER_NEXT_MANAGER: 'L2 approver'}
    return 'L1 HR approver' if l1_kind == ApprovalWorkflowRule.APPROVER_HR else 'L1 approver', second.get(l2_kind, 'L2 HR approver')


def skips_first_stage(employee: User, workflow_type: str) -> bool:
    """Where the second stage is HR's, managers skip a first stage that belongs to a reporting manager and go straight to HR.
    A first stage given by HR (or the department head) applies to everyone, and so does a rule that follows the organisation chart:
    a manager's request goes to the manager above them, like everybody's."""
    rule = workflow_rule(workflow_type)
    return can_manage_team(employee) and not follows_org_chart(rule) and rule.l1_approver_kind not in _STAGES_FOR_EVERYONE


def first_stage_skipped_note(employee: User, workflow_type: str) -> str:
    """Why a request starts at L2, recorded on the request so the stage never looks forgotten."""
    if skips_first_stage(employee, workflow_type):
        return "Manager stage skipped - managers' leave goes straight to HR."
    if follows_org_chart(workflow_rule(workflow_type)):
        return 'Manager stage skipped - nobody is placed above this employee in the organisation chart yet.'
    if stage_kinds(workflow_type)[0] == ApprovalWorkflowRule.APPROVER_HR:
        return 'HR stage skipped - no HR approver assigned.'
    return 'Manager stage skipped - no manager assigned.'


def _name(user: User) -> str:
    return user.full_name or user.email


def _inactive_assignments(employee: User, workflow: str) -> dict[str, User]:
    """Approvers somebody assigned (a dotted-line manager, an override, the HR partner, the rule's person) who are no longer active."""
    rule = workflow_rule(workflow)
    chosen_manager = employee.dotted_line_manager or (None if employee.reporting_manager_from_org_chart else employee.reporting_manager)
    daily_manager = chosen_manager if rule.l1_approver_kind == ApprovalWorkflowRule.APPROVER_REPORTING_MANAGER else None
    candidates = {'l1': daily_manager, 'l2': None}
    if not follows_org_chart(rule):
        override = EmployeeApprovalOverride.objects.filter(employee=employee, workflow_type=workflow).select_related('l1_override', 'l2_override').first()
        for level in ('l1', 'l2'):
            partner = employee.hr if getattr(rule, f'{level}_approver_kind') == ApprovalWorkflowRule.APPROVER_HR else None
            overriding = getattr(override, f'{level}_override') if override else None
            candidates[level] = overriding or candidates[level] or partner or _named_person(rule, level)
    return {stage: person for stage, person in candidates.items() if person is not None and not person.is_available}


def _is_department_head_stage(employee: User, workflow: str, inactive: dict) -> bool:
    """L2 is the department head's, and nobody named another person for this employee."""
    if stage_kinds(workflow)[1] != ApprovalWorkflowRule.APPROVER_DEPARTMENT_HEAD or 'l2' in inactive:
        return False
    return not EmployeeApprovalOverride.objects.filter(employee=employee, workflow_type=workflow, l2_override__isnull=False).exists()


def _stage(stage: str, label: str, user: User | None, *, skipped: bool, inactive: User | None, detail: bool) -> dict:
    if skipped:
        return {'stage': stage, 'label': label, 'status': STAGE_SKIPPED, 'user': None,
                'note': "Managers' leave goes straight to HR."}
    if user is None:
        note = f'{_name(inactive)} is inactive and nobody else is assigned.' if inactive else 'Nobody is assigned.'
        return {'stage': stage, 'label': label, 'status': STAGE_MISSING, 'user': None, 'note': note}
    note = f'The assigned {label.lower()} ({_name(inactive)}) is inactive, so {_name(user)} will approve instead.' if inactive else ''
    return {'stage': stage, 'label': label, 'status': STAGE_ASSIGNED, 'user': user_ref(user, detail=detail), 'note': note}


def _role_of(person: User | None, dotted: User | None, manager: User | None) -> str:
    if person is None:
        return ''
    if dotted is not None and person.pk == dotted.pk:
        return ROLE_DOTTED_LINE
    return ROLE_REPORTING_MANAGER if manager is not None and person.pk == manager.pk else ROLE_NEXT_MANAGER


def _describe_org_chart_gaps(employee: User, workflow: str, stages: list[dict]) -> list[str]:
    """Says what an empty stage of a rule that follows the organisation chart means, and returns what blocks a request. A gap is not
    something the employee has to accept: the request still has its deciders (services_manager_line)."""
    has_first, has_second = (item['status'] == STAGE_ASSIGNED for item in stages)
    if has_first and not has_second:
        stages[1]['note'] = NO_SECOND_APPROVER
    if has_second and not has_first:   # services_manager_line.last_resort_approver
        stages[0]['note'], stages[1]['approver_role'] = ADMIN_DECIDES, ''
    if not has_first and not has_second:
        if not branch_approver_exists(employee, workflow):
            return [NOBODY_AVAILABLE]
        stages[0]['note'] = NO_FIRST_APPROVER
        stages[1]['note'] = ''
    return []


def describe_chain(employee: User, workflow: str = LEAVE, *, detail: bool = False) -> dict:
    """The approval chain for `employee`: the managers, each stage, warnings, and whether a request can be submitted.

    `can_submit` is False only when the request could never finish: nobody at all would decide it (no named approver and no
    leave approver in the employee's branch), or a named approver cannot act on it (no approval permission). Softer gaps
    (no L1, no L2) are warnings: the request still has a decider.
    """
    manager, dotted = resolve_manager_with_source(employee).reporting_manager, dotted_line_manager(employee)
    is_org_chart_rule = follows_org_chart(workflow_rule(workflow))
    l1, l2 = resolve_approval_chain(employee, workflow)
    skip_l1 = skips_first_stage(employee, workflow)
    l1_label, l2_label = stage_labels(workflow)
    inactive = _inactive_assignments(employee, workflow)
    stages = [
        _stage('l1', l1_label, l1, skipped=skip_l1, inactive=inactive.get('l1'), detail=detail),
        _stage('l2', l2_label, l2, skipped=False, inactive=inactive.get('l2'), detail=detail),
    ]
    warnings, blocking = [], []
    for item, person in zip(stages, (l1, l2)):
        item['approver_role'] = _role_of(person, dotted, manager) if is_org_chart_rule and item['status'] == STAGE_ASSIGNED else ''
        if item['status'] == STAGE_MISSING and is_org_chart_rule:
            continue   # explained below, beside the stage
        if item['status'] == STAGE_MISSING:
            warnings.append(f"{item['label']}: {item['note']}")
        elif item['note']:
            warnings.append(f"{item['label']}: {item['note']}")
        if person is not None and item['status'] == STAGE_ASSIGNED and not has_perm(person, APPROVER_PERMISSION):
            blocking.append(f"{item['label']} {_name(person)} cannot approve leave requests (missing {APPROVER_PERMISSION}). Ask HR to fix this first.")
    if is_org_chart_rule:
        blocking += _describe_org_chart_gaps(employee, workflow, stages)
    elif _is_department_head_stage(employee, workflow, inactive):
        # An empty department head seat is explained beside the stage, not raised as a warning the employee has to accept: the
        # request still has its deciders.
        stages[1]['note'] = head_stage_note(department_head(employee, excluding=(l1,)), l2)
        warnings = [warning for warning in warnings if not warning.startswith(l2_label)]
        if stages[0]['status'] != STAGE_ASSIGNED and stages[1]['status'] != STAGE_ASSIGNED and not branch_approver_exists(employee, workflow):
            blocking.append(NOBODY_AVAILABLE)
    elif stages[1]['status'] == STAGE_MISSING and branch_approver_exists(employee, workflow):
        stages[1]['note'] = "No HR approver is named, so any leave approver in your branch can decide it."
        warnings = [w for w in warnings if not w.startswith(f'{l2_label}: Nobody')] + [f"{l2_label}: {stages[1]['note']}"]
    elif stages[0]['status'] != STAGE_ASSIGNED and stages[1]['status'] != STAGE_ASSIGNED:
        blocking.append(NOBODY_AVAILABLE)
    return {
        'workflow': workflow,
        'reporting_manager': user_ref(manager, detail=detail),
        'dotted_line_manager': user_ref(dotted, detail=detail),
        'stages': stages,
        'warnings': warnings,
        'blocking': blocking,
        'can_submit': not blocking,
    }
