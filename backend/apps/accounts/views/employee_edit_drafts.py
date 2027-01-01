from __future__ import annotations

from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from apps.accounts.models import AuditLog, EmployeeEditDraft
from apps.accounts.services_draft_secrets import SECRET_FIELDS, open_draft, seal_draft
from core.permissions import has_perm as _has_perm
from core.responses import error, get_client_ip, success

from .shared import _employee_out_of_branch_scope, _get_employee


def _employee_to_edit(request, employee_id: str):
    """(employee, None), or (None, refusal) when the signed-in person may not edit this employee."""
    if not _has_perm(request.user, 'employees.edit'):
        return None, error('You do not have permission to perform this action.', http_status=403)
    employee = _get_employee(employee_id)
    if employee is None or _employee_out_of_branch_scope(request.user, employee):
        return None, error('Employee not found.', http_status=404)
    return employee, None


def _with_numbers(data: dict, change) -> dict:
    """The form's data with `change` applied to its statutory section, the only one that holds identity and account numbers."""
    statutory = data.get('statutory')
    return {**data, 'statutory': change(statutory)} if isinstance(statutory, dict) else data


def _without_numbers(statutory: dict) -> dict:
    return {field: '' if field in SECRET_FIELDS else value for field, value in statutory.items()}


def _draft_dict(draft: EmployeeEditDraft, *, is_resumed: bool = False) -> dict:
    """The numbers typed in a draft are stored encrypted and returned only when its owner resumes it."""
    return {
        'id': str(draft.id),
        'data': _with_numbers(draft.data, open_draft if is_resumed else _without_numbers),
        'last_step': draft.last_step,
        'updated_at': draft.updated_at.isoformat(),
    }


class EmployeeEditDraftView(APIView):
    """
    GET    /employees/<employee_id>/edit-draft/          — check for a draft (no audit entry; the panel calls this on every open)
    POST   /employees/<employee_id>/edit-draft/           — save/update the draft's content (create vs update both audited)
    DELETE /employees/<employee_id>/edit-draft/           — discard the draft

    A draft is private to the admin who saved it — always looked up by
    (employee, created_by=request.user), never by employee alone.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request, employee_id: str):
        employee, err = _employee_to_edit(request, employee_id)
        if err:
            return err
        draft = EmployeeEditDraft.objects.filter(employee=employee, created_by=request.user).first()
        return success('Draft retrieved.', data={'draft': _draft_dict(draft) if draft else None})

    def post(self, request, employee_id: str):
        employee, err = _employee_to_edit(request, employee_id)
        if err:
            return err
        data = request.data.get('data')
        if not isinstance(data, dict):
            return error('data must be an object.')
        last_step = request.data.get('last_step') or 0
        try:
            last_step = int(last_step)
        except (TypeError, ValueError):
            return error('last_step must be a number.')

        draft, created = EmployeeEditDraft.objects.update_or_create(
            employee=employee, created_by=request.user,
            defaults={'data': _with_numbers(data, seal_draft), 'last_step': last_step},
        )
        AuditLog.objects.create(
            user=request.user,
            action='employee_edit_draft_created' if created else 'employee_edit_draft_updated',
            module='employees',
            object_id=str(employee.id),
            changes={'employee_id': employee.employee_id, 'full_name': employee.full_name},
            branch=employee.branch,
            ip_address=get_client_ip(request),
        )
        return success('Draft saved.', data={'draft': _draft_dict(draft)})

    def delete(self, request, employee_id: str):
        employee, err = _employee_to_edit(request, employee_id)
        if err:
            return err
        deleted, _ = EmployeeEditDraft.objects.filter(employee=employee, created_by=request.user).delete()
        if deleted:
            AuditLog.objects.create(
                user=request.user, action='employee_edit_draft_discarded', module='employees',
                object_id=str(employee.id),
                changes={'employee_id': employee.employee_id, 'full_name': employee.full_name},
                branch=employee.branch, ip_address=get_client_ip(request),
            )
        return success('Draft discarded.')


class EmployeeEditDraftResumeView(APIView):
    """POST /employees/<employee_id>/edit-draft/resume/ — explicit "Resume Draft" click; audited separately from the passive GET above."""
    permission_classes = [IsAuthenticated]

    def post(self, request, employee_id: str):
        employee, err = _employee_to_edit(request, employee_id)
        if err:
            return err
        draft = EmployeeEditDraft.objects.filter(employee=employee, created_by=request.user).first()
        if draft is None:
            return error('No draft to resume.', http_status=404)
        AuditLog.objects.create(
            user=request.user, action='employee_edit_draft_resumed', module='employees',
            object_id=str(employee.id),
            changes={'employee_id': employee.employee_id, 'full_name': employee.full_name},
            branch=employee.branch, ip_address=get_client_ip(request),
        )
        return success('Draft resumed.', data={'draft': _draft_dict(draft, is_resumed=True)})
