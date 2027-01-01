"""
Managers and approvers of an employee. The reporting manager, L1 and L2 follow the organisation chart; the dotted-line manager and
the HR approver are chosen here.

  - ApproverOptionsView            people a screen may offer for one of the roles (the same rules a save enforces);
  - ApproverPreviewView            who the managers and approvers of a new hire will be;
  - EmployeeApproverAssignmentsView  an HR user viewing / changing one employee's assignments;
  - MyApprovalsView                the signed-in employee's own chain, read-only.

The rules live in services_approver_assignment.py and services_approval_chain.py; this module only checks who is asking.
"""
from __future__ import annotations

from django.core.exceptions import ValidationError
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from apps.accounts.models import ApprovalWorkflowRule, Position, User
from apps.accounts.services_approval_chain import describe_chain
from apps.accounts.services_approval import rule_stage_label, workflow_rule
from apps.accounts.services_approver_assignment import KINDS, LEAVE, AssignmentError, approver_options, assign_approvers, user_ref
from apps.accounts.services_approver_preview import automatic_approvers
from apps.accounts.services_manager_line import dotted_line_manager
from apps.accounts.views.shared import _get_employee
from core.access import employee_in_scope
from core.pagination import paginate, paginated_data
from core.permissions import has_perm as _has_perm
from core.responses import error, get_client_ip, success

_DENIED = 'You do not have permission to perform this action.'
_WORKFLOWS = [choice[0] for choice in ApprovalWorkflowRule.WORKFLOW_CHOICES]


def _employee_for(actor, employee_id: str):
    employee = _get_employee(employee_id)
    if employee is None:
        return None
    # A person may always look at their own approvers. Without this a team manager (whose scope is their direct reports only)
    # opened their own profile and the approvers section answered "Employee not found". Changing your own approvers stays
    # refused: put() returns 403 for the actor's own record.
    return employee if employee.pk == actor.pk or employee_in_scope(actor, employee) else None


def _rule_payload() -> dict:
    """The approval rule for leave: a screen names L1 and L2 by it and never assumes who they are."""
    rule = workflow_rule(LEAVE)
    return {
        'l1': rule_stage_label(rule, 'l1'), 'l2': rule_stage_label(rule, 'l2') if rule.l2_approver_kind else '',
        'l1_kind': rule.l1_approver_kind, 'l2_kind': rule.l2_approver_kind,
    }


def _assignments_payload(actor, employee) -> dict:
    return {
        'employee': {'id': str(employee.pk), 'employee_id': employee.employee_id, 'full_name': employee.full_name},
        'can_edit': _has_perm(actor, 'employees.edit') and actor.pk != employee.pk,
        'dotted_line_manager': {'assigned': user_ref(dotted_line_manager(employee))},
        'hr_approver': {'assigned': user_ref(employee.hr)},
        'automatic': automatic_approvers(employee=employee),
        'rule': _rule_payload(),
        'chain': describe_chain(employee, LEAVE, detail=True),
    }


class ApproverOptionsView(APIView):
    """GET /employees/approver-options/?kind=dotted_line|l2[&employee_id=][&q=]: who may be picked (l2 is the HR approver)."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not (_has_perm(request.user, 'employees.edit') or _has_perm(request.user, 'employees.create')):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        kind = request.query_params.get('kind', '')
        if kind not in KINDS:
            return error(f'kind must be one of: {", ".join(KINDS)}.')
        employee = None
        if request.query_params.get('employee_id'):
            employee = _employee_for(request.user, request.query_params['employee_id'])
            if employee is None:
                return error('Employee not found.', http_status=status.HTTP_404_NOT_FOUND)
        people = approver_options(request.user, kind, employee, request.query_params.get('q', ''))
        page_obj, paginator = paginate(people, request, default_page_size=20)
        data = paginated_data(paginator, page_obj, list(page_obj.object_list))
        return success('Approver options retrieved.', data={**data, 'rule': _rule_payload()})


def _first_or_none(queryset, pk):
    try:
        return queryset.filter(pk=pk).first() if pk else None
    except (ValidationError, ValueError):
        return None


class ApproverPreviewView(APIView):
    """GET /employees/approver-preview/?position=<id>&branch=<Company Code>[&dotted_line=<user id>]: the reporting manager, L1 and L2 a
    new hire will get, each with a message when the organisation chart names nobody."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not _has_perm(request.user, 'employees.create'):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        params = request.query_params
        position = _first_or_none(Position.objects.select_related('org_unit').filter(is_active=True), params.get('position'))
        if position is None:
            return error('Position not found or inactive.', http_status=status.HTTP_404_NOT_FOUND)
        dotted_line = _first_or_none(User.objects.filter(is_active=True, login_disabled=False), params.get('dotted_line'))
        found = automatic_approvers(position=position, branch=params.get('branch', ''), dotted_line=dotted_line)
        return success('Automatic approvers retrieved.', data={**found, 'rule': _rule_payload()})


class EmployeeApproverAssignmentsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, employee_id: str):
        if not _has_perm(request.user, 'employees.view'):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        employee = _employee_for(request.user, employee_id)
        if employee is None:
            return error('Employee not found.', http_status=status.HTTP_404_NOT_FOUND)
        return success('Approver assignments retrieved.', data=_assignments_payload(request.user, employee))

    def put(self, request, employee_id: str):
        if not _has_perm(request.user, 'employees.edit'):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        employee = _employee_for(request.user, employee_id)
        if employee is None:
            return error('Employee not found.', http_status=status.HTTP_404_NOT_FOUND)
        if employee.pk == request.user.pk:
            return error('You cannot change your own approvers.', http_status=status.HTTP_403_FORBIDDEN)
        try:
            changes = assign_approvers(request.user, employee, request.data, ip_address=get_client_ip(request))
        except AssignmentError as exc:
            return error(exc.message, data={exc.field: exc.message})
        employee.refresh_from_db()
        return success('Approver assignments saved.' if changes else 'No changes to save.',
                       data={**_assignments_payload(request.user, employee), 'changes': changes})

    patch = put


class MyApprovalsView(APIView):
    """The signed-in employee's own reporting manager and approvers. Read-only, and only ever about the caller."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        workflow = request.query_params.get('workflow', LEAVE)
        if workflow not in _WORKFLOWS:
            return error(f'workflow must be one of: {", ".join(_WORKFLOWS)}.')
        return success('Your approvers retrieved.', data=describe_chain(request.user, workflow, detail=False))
