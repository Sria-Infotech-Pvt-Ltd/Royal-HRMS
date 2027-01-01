"""
Who may be an employee's dotted-line manager or HR approver, and how those choices are saved.

The reporting manager and the L1 / L2 approvers are never chosen here: they follow the organisation chart
(services_manager_line). What HR chooses for one employee:
  - dotted-line manager : User.dotted_line_manager, who runs the daily work and approves daily requests first;
  - HR approver         : User.hr, the HR partner that the approval rules' "hr" kind resolves to.

One set of rules for every place that picks one of them (the hire wizard, the employee profile, the bulk action, the import),
so a dropdown only offers people a save will accept.
"""
from __future__ import annotations

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q

from apps.accounts.models import ApprovalWorkflowRule, AuditLog, User
from core.access import employees_in_scope, is_full_access, users_with_permission
from core.permissions import has_perm

KIND_DOTTED_LINE = 'dotted_line'
KIND_HR = 'l2'   # the name the screens have always used for the HR approver list
KINDS = (KIND_DOTTED_LINE, KIND_HR)
APPROVER_PERMISSION = 'leave.approve'   # the capability the leave approval screens require of whoever acts on a request
LEAVE = ApprovalWorkflowRule.WORKFLOW_LEAVE
LABELS = {KIND_DOTTED_LINE: 'dotted-line manager', KIND_HR: 'HR approver'}
FIELD_KINDS = {'dotted_line_manager_id': KIND_DOTTED_LINE, 'hr_id': KIND_HR}
REPORTING_MANAGER_FIELD = 'reporting_manager_id'
REPORTING_MANAGER_IS_AUTOMATIC = (
    'The reporting manager comes from the organisation chart and cannot be chosen here. '
    'For somebody who runs the daily work, choose a dotted-line manager.'
)
APPROVERS_ARE_AUTOMATIC = 'The L1 and L2 approvers come from the organisation chart and cannot be chosen by hand.'
AUTOMATIC_FIELDS = {
    REPORTING_MANAGER_FIELD: REPORTING_MANAGER_IS_AUTOMATIC,
    'l1_approver_id': APPROVERS_ARE_AUTOMATIC, 'l2_approver_id': APPROVERS_ARE_AUTOMATIC,
}
_OPTION_SCAN_LIMIT = 300
# The capability whoever acts on a request of each workflow must hold. Attendance corrections are decided on the leave
# approval screens, so they use the leave capability.
WORKFLOW_APPROVE_PERMISSION = {
    'leave': 'leave.approve', 'attendance_correction': 'leave.approve', 'expense': 'expenses.approve',
    'wfh': 'wfh.approve', 'timesheet': 'timesheet.approve',
}


class AssignmentError(Exception):
    """A choice that cannot be saved; `field` names the request key so the screen can show it beside the right box."""

    def __init__(self, field: str, message: str):
        super().__init__(message)
        self.field, self.message = field, message


def _name(user: User) -> str:
    return user.full_name or user.email


def user_ref(user: User | None, *, detail: bool = True) -> dict | None:
    """What a screen shows for a person. `detail=False` is the employee-facing form: name and role only."""
    if user is None:
        return None
    ref = {'full_name': _name(user), 'role': user.designation or ''}
    if detail:
        ref.update({'id': str(user.pk), 'employee_id': user.employee_id, 'branch': user.branch, 'is_active': user.is_active})
    return ref


def approver_refusal(candidate: User, employee: User | None, kind: str) -> str | None:
    """Why `candidate` cannot be `employee`'s `kind`, or None. `employee` is None for a hire that does not exist yet."""
    label, name = LABELS[kind], _name(candidate)
    if not candidate.is_available:
        return f'{name} is inactive and cannot be the {label}.'
    if not candidate.employee_id:
        return f'{name} has no employee record and cannot be the {label}.'
    if employee is not None and candidate.pk == employee.pk:
        return f'An employee cannot be their own {label}.'
    if not has_perm(candidate, APPROVER_PERMISSION):
        return f'{name} cannot approve leave requests (missing {APPROVER_PERMISSION}), so cannot be the {label}.'
    return None


def approver_options(actor: User, kind: str, employee: User | None, search: str = '') -> list[dict]:
    """People `actor` may pick as `kind` for `employee`, each already checked against approver_refusal()."""
    may_approve = users_with_permission(APPROVER_PERMISSION) | Q(is_superuser=True)
    pool = User.objects.filter(may_approve, is_active=True, login_disabled=False).exclude(employee_id='')
    if employee is not None:
        pool = pool.exclude(pk=employee.pk)
    if not is_full_access(actor):
        pool = pool.filter(employees_in_scope(actor)).distinct()
    if search.strip():
        pool = pool.filter(Q(full_name__icontains=search.strip()) | Q(employee_id__icontains=search.strip()))
    people = [person for person in pool.order_by('full_name')[:_OPTION_SCAN_LIMIT] if approver_refusal(person, employee, kind) is None]
    from apps.accounts.services_placement import org_unit_names_for
    units = org_unit_names_for([person.pk for person in people])
    return [{**user_ref(person), 'department': units.get(person.pk) or person.department} for person in people]


def _current(employee: User, field: str) -> User | None:
    from apps.accounts.services_manager_line import dotted_line_manager
    return employee.hr if field == 'hr_id' else dotted_line_manager(employee)


def _resolve(field: str, raw, employee: User | None) -> User | None:
    if raw in (None, ''):
        return None
    try:
        user = User.objects.filter(pk=raw).first()
    except (ValidationError, ValueError):
        user = None
    if user is None:
        raise AssignmentError(field, 'Selected person was not found.')
    if employee is not None and user == _current(employee, field):
        return user   # unchanged: a form that sends the whole record back is not a new choice
    refusal = approver_refusal(user, employee, FIELD_KINDS[field])
    if refusal:
        raise AssignmentError(field, refusal)
    return user


def refuse_automatic_fields(employee: User | None, data: dict) -> None:
    """Raises AssignmentError when `data` names a reporting manager, an L1 or an L2 by hand. A form that sends back the manager the
    employee has today, or an empty value, is not such an attempt."""
    for field, message in AUTOMATIC_FIELDS.items():
        sent = str(data.get(field) or '').strip()
        if not sent:
            continue
        if field == REPORTING_MANAGER_FIELD and employee is not None:
            from apps.accounts.services_reporting_line import resolve_manager
            current = resolve_manager(employee)
            if sent in {str(employee.reporting_manager_id or ''), str(current.pk) if current else ''}:
                continue
        raise AssignmentError(field, message)


def validate_assignments(employee: User | None, data: dict) -> dict:
    """{field: User | None} for the keys present in `data`; raises AssignmentError on the first choice that cannot be saved."""
    refuse_automatic_fields(employee, data)
    return {field: _resolve(field, data[field], employee) for field in FIELD_KINDS if field in data}


def assign_approvers(actor: User, employee: User, data: dict, *, ip_address: str | None = None) -> dict:
    """Validate then save the assignments present in `data`; returns {field: {'from': name, 'to': name}} for what changed."""
    from apps.accounts.services_manager_line import set_dotted_line_manager

    resolved = validate_assignments(employee, data)
    before = {field: _current(employee, field) for field in resolved}
    changes = {
        field: {'from': _name(before[field]) if before[field] else None, 'to': _name(person) if person else None}
        for field, person in resolved.items() if before[field] != person
    }
    if not changes:
        return {}
    with transaction.atomic():
        columns = []
        if 'dotted_line_manager_id' in changes:
            columns += set_dotted_line_manager(employee, resolved['dotted_line_manager_id'])
        if 'hr_id' in changes:
            employee.hr = resolved['hr_id']
            columns.append('hr')
        employee.save(update_fields=[*columns, 'updated_at'])
        AuditLog.objects.create(
            user=actor, action='approver_assignment_changed', module='accounts', object_id=str(employee.pk),
            changes={'employee': employee.employee_id, **changes}, branch=employee.branch or '', ip_address=ip_address,
        )
    return changes


def rule_person_refusal(candidate: User, workflow_type: str) -> str | None:
    """Why `candidate` cannot be the named approver of a global `workflow_type` rule, or None."""
    name = _name(candidate)
    if not candidate.is_available:
        return f'{name} is inactive and cannot be an approver.'
    if not candidate.employee_id:
        return f'{name} has no employee record and cannot be an approver.'
    codename = WORKFLOW_APPROVE_PERMISSION.get(workflow_type, APPROVER_PERMISSION)
    if not has_perm(candidate, codename):
        return f'{name} cannot approve this kind of request (missing {codename}).'
    return None


def rule_person_options(workflow_type: str) -> list[dict]:
    """Everyone who may be named as the approver of a `workflow_type` rule: active people holding that workflow's approve
    capability (and superusers). Each was checked against rule_person_refusal(), the same check a save applies."""
    codename = WORKFLOW_APPROVE_PERMISSION.get(workflow_type, APPROVER_PERMISSION)
    pool = (
        User.objects.filter(is_active=True, login_disabled=False).exclude(employee_id='')
        .filter(users_with_permission(codename) | Q(is_superuser=True))
        .order_by('full_name')[:_OPTION_SCAN_LIMIT]
    )
    people = [u for u in pool if rule_person_refusal(u, workflow_type) is None]
    from apps.accounts.services_placement import org_unit_names_for
    units = org_unit_names_for([u.pk for u in people])
    return [{**user_ref(u), 'department': units.get(u.pk) or u.department} for u in people]
