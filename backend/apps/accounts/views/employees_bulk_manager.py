"""POST /employees/bulk-assign-manager/: HR picks several employees and one dotted-line manager; one audit entry per change.

The reporting manager follows the organisation chart, so it is never assigned here (services_manager_line)."""
from __future__ import annotations

from django.db import transaction
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from apps.accounts.models import AuditLog, User
from apps.accounts.services_approver_assignment import KIND_DOTTED_LINE, approver_refusal
from apps.accounts.services_manager_line import dotted_line_manager, set_dotted_line_manager
from core.permissions import has_perm as _has_perm
from core.responses import error, get_client_ip, success
from apps.accounts.views.shared import _employee_out_of_branch_scope, _get_employee

MAX_BULK = 200


class EmployeeBulkAssignManagerView(APIView):
    """Body: {"manager_id": "<employee code or uuid>", "employee_ids": ["EMP001", ...]}. Each employee is changed or skipped with a reason."""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        if not _has_perm(request.user, 'employees.edit'):
            return error('You do not have permission to perform this action.', http_status=status.HTTP_403_FORBIDDEN)

        employee_ids = request.data.get('employee_ids') or []
        if not isinstance(employee_ids, list) or not employee_ids:
            return error('Select at least one employee.', data={'employee_ids': 'Select at least one employee.'})
        if len(employee_ids) > MAX_BULK:
            return error(f'Select at most {MAX_BULK} employees at a time.', data={'employee_ids': f'At most {MAX_BULK}.'})

        manager_ref = str(request.data.get('manager_id') or '').strip()
        manager = _get_employee(manager_ref) if manager_ref else None
        if manager is None or not manager.is_available:
            return error('Choose an active dotted-line manager.', data={'manager_id': 'Choose an active dotted-line manager.'})
        refusal = approver_refusal(manager, None, KIND_DOTTED_LINE)
        if refusal:
            return error(refusal, data={'manager_id': refusal})

        assigned, skipped = [], []
        with transaction.atomic():
            for reference in employee_ids:
                reason = self._assign(request, str(reference), manager)
                if reason:
                    skipped.append({'employee_id': str(reference), 'reason': reason})
                else:
                    assigned.append(str(reference))

        message = f'{len(assigned)} employee(s) now have {manager.full_name} as dotted-line manager.' + (f' {len(skipped)} skipped.' if skipped else '')
        return success(message, data={'assigned': assigned, 'skipped': skipped})

    @staticmethod
    def _assign(request, reference: str, manager: User) -> str:
        """Saves one employee, with an audit entry. Returns why they were skipped, or ''."""
        employee = _get_employee(reference)
        if employee is None or _employee_out_of_branch_scope(request.user, employee):
            return 'Employee not found.'
        if employee.pk == manager.pk:
            return 'An employee cannot be their own manager.'
        if employee.pk == request.user.pk:
            return 'You cannot change your own dotted-line manager.'
        before = dotted_line_manager(employee)
        if before == manager:
            return 'Already has this dotted-line manager.'
        columns = set_dotted_line_manager(employee, manager)
        employee.save(update_fields=[*columns, 'updated_at'])
        AuditLog.objects.create(
            user=request.user, action='employee_updated', module='employees', object_id=str(employee.id),
            changes={
                'employee_id': employee.employee_id, 'full_name': employee.full_name,
                'dotted_line_manager': {'from': before.employee_id if before else '', 'to': manager.employee_id},
                'via': 'bulk_assign_manager',
            },
            branch=employee.branch, ip_address=get_client_ip(request),
        )
        return ''
