"""
Who may change positions directly (HR Admin, settings.edit).

GET     /position-changes/settings/editors/        the people with this right and who could be given it (?q= searches them)
POST    /position-changes/settings/editors/        give it: {user, branch} (branch blank = every branch)
DELETE  /position-changes/settings/editors/<id>/   take it back
"""
from __future__ import annotations

from django.db import transaction
from django.db.models import Q
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from apps.accounts.models import AuditLog, PositionDirectEditor
from apps.accounts.serializers_position_change import PositionDirectEditorSerializer
from apps.accounts.services_position_change_view_data import person_ref
from apps.accounts.services_position_editors import eligible_editors
from apps.accounts.views_position_change_settings import IsWorkflowAdmin
from core.optional_tables import WAITING_FOR_DATABASE, has_table
from core.responses import error, first_error, get_client_ip, success

_OPTION_LIMIT = 500
_ALL_BRANCHES = 'All branches'


def _editors_data(viewer, search: str = '') -> dict:
    people = eligible_editors(viewer)
    if search.strip():
        people = people.filter(Q(full_name__icontains=search.strip()) | Q(employee_id__icontains=search.strip()))
    is_ready = has_table(PositionDirectEditor)
    rows = PositionDirectEditor.objects.select_related('user', 'branch', 'granted_by') if is_ready else []
    return {
        'is_ready': is_ready, 'waiting_message': '' if is_ready else WAITING_FOR_DATABASE,
        'editors': PositionDirectEditorSerializer(rows, many=True).data,
        'eligible': [{**(person_ref(person) or {}), 'branch': person.branch, 'role': person.designation or ''} for person in people[:_OPTION_LIMIT]],
    }


def _audit(request, action: str, row: PositionDirectEditor, object_id) -> None:
    AuditLog.objects.create(
        user=request.user, action=action, module='position_change', object_id=str(object_id), branch=request.user.branch or '',
        ip_address=get_client_ip(request),
        changes={'person': row.user.full_name, 'employee_id': row.user.employee_id, 'branch': row.branch.branch_name if row.branch_id else _ALL_BRANCHES},
    )


class PositionDirectEditorListView(APIView):
    permission_classes = [IsAuthenticated, IsWorkflowAdmin]

    def get(self, request):
        return success('Position editors retrieved.', _editors_data(request.user, request.query_params.get('q', '')))

    def post(self, request):
        if not has_table(PositionDirectEditor):
            return error(WAITING_FOR_DATABASE, http_status=status.HTTP_409_CONFLICT)
        serializer = PositionDirectEditorSerializer(data=request.data)
        if not serializer.is_valid():
            return error(first_error(serializer.errors), data=serializer.errors)
        user, branch = serializer.validated_data['user'], serializer.validated_data.get('branch')
        if user.pk == request.user.pk:
            return error('You cannot give yourself this right. Ask another administrator.', http_status=status.HTTP_403_FORBIDDEN)
        if not eligible_editors(request.user).filter(pk=user.pk).exists():
            message = f'{user.full_name} may not edit employee records, so cannot change positions.'
            return error(message, data={'user': message})
        if PositionDirectEditor.objects.filter(user=user).filter(Q(branch=branch) | Q(branch__isnull=True)).exists():
            return error(f'{user.full_name} already has this right for {branch.branch_name if branch else "all branches"}.', http_status=status.HTTP_409_CONFLICT)
        with transaction.atomic():
            row = serializer.save(granted_by=request.user)
            _audit(request, 'position_editor_added', row, row.pk)
        return success(f'{user.full_name} may now change positions directly.', _editors_data(request.user), http_status=status.HTTP_201_CREATED)


class PositionDirectEditorDetailView(APIView):
    permission_classes = [IsAuthenticated, IsWorkflowAdmin]

    def delete(self, request, pk):
        row = PositionDirectEditor.objects.select_related('user', 'branch').filter(pk=pk).first() if has_table(PositionDirectEditor) else None
        if row is None:
            return error('This person was not found in the list.', http_status=status.HTTP_404_NOT_FOUND)
        with transaction.atomic():
            row.delete()
            _audit(request, 'position_editor_removed', row, pk)
        return success(f'{row.user.full_name} may no longer change positions directly.', _editors_data(request.user))
