"""
Settings of the position change workflow, for HR Admin (settings.edit).

GET/PUT /position-changes/settings/                  the rules, the named approvers and who could be named
POST    /position-changes/settings/approvers/        name an approver: {user, branch} (branch blank = every branch)
DELETE  /position-changes/settings/approvers/<id>/   remove one
"""
from __future__ import annotations

from django.db import transaction
from django.db.models import Q
from rest_framework import status
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.views import APIView

from apps.accounts.models import AuditLog, PositionChangeApprover, User
from apps.accounts.serializers_position_change import PositionChangeApproverSerializer, PositionChangeSettingsSerializer
from apps.accounts.services_position_change_access import APPROVER_PERMISSIONS, holds_approver_permissions, is_workflow_admin, workflow_settings
from apps.accounts.services_position_change_view_data import person_ref
from apps.branch.models import Branch
from core.access import users_with_permission
from core.responses import error, first_error, get_client_ip, success


class IsWorkflowAdmin(BasePermission):
    message = 'You do not have permission to manage position change settings.'

    def has_permission(self, request, view) -> bool:
        return is_workflow_admin(request.user)


def _audit(request, action: str, object_id, changes: dict) -> None:
    AuditLog.objects.create(
        user=request.user, action=action, module='position_change', object_id=str(object_id), changes=changes,
        branch=request.user.branch or '', ip_address=get_client_ip(request),
    )


def _eligible_people(viewer: User) -> list[dict]:
    pool = User.objects.filter(is_active=True, login_disabled=False).exclude(pk=viewer.pk)
    for codename in APPROVER_PERMISSIONS:
        pool = pool.filter(Q(is_superuser=True) | users_with_permission(codename))
    return [person_ref(user) for user in pool.distinct().order_by('full_name')]


def _settings_data(viewer: User) -> dict:
    rows = PositionChangeApprover.objects.select_related('user', 'branch')
    return {
        **PositionChangeSettingsSerializer(workflow_settings()).data,
        'approvers': PositionChangeApproverSerializer(rows, many=True).data,
        'eligible_approvers': _eligible_people(viewer),
        'branches': [{'id': str(branch.pk), 'name': branch.branch_name} for branch in Branch.objects.order_by('branch_name')],
    }


class PositionChangeSettingsView(APIView):
    permission_classes = [IsAuthenticated, IsWorkflowAdmin]

    def get(self, request):
        return success('Position change settings retrieved.', _settings_data(request.user))

    def put(self, request):
        current = workflow_settings()
        before = {'max_backdate_days': current.max_backdate_days, 'can_admin_raise': current.can_admin_raise}
        serializer = PositionChangeSettingsSerializer(current, data=request.data, partial=True)
        if not serializer.is_valid():
            return error(first_error(serializer.errors), data=serializer.errors)
        with transaction.atomic():
            saved = serializer.save(updated_by=request.user)
            changes = {name: {'from': before[name], 'to': getattr(saved, name)} for name in before if before[name] != getattr(saved, name)}
            if changes:
                _audit(request, 'position_change_settings_updated', saved.pk, changes)
        return success('Settings saved.', _settings_data(request.user))


class PositionChangeApproverListView(APIView):
    permission_classes = [IsAuthenticated, IsWorkflowAdmin]

    def post(self, request):
        serializer = PositionChangeApproverSerializer(data=request.data)
        if not serializer.is_valid():
            return error(first_error(serializer.errors), data=serializer.errors)
        user, branch = serializer.validated_data['user'], serializer.validated_data.get('branch')
        if user.pk == request.user.pk:
            return error('You cannot name yourself as an approver. Ask another administrator.', http_status=status.HTTP_403_FORBIDDEN)
        if not holds_approver_permissions(user):
            return error(f'{user.full_name} does not have the HR approval permissions, so cannot approve position changes.', data={'user': 'Missing permissions.'})
        if PositionChangeApprover.objects.filter(user=user, branch=branch).exists():
            return error(f'{user.full_name} is already an approver for {branch.branch_name if branch else "all branches"}.', http_status=status.HTTP_409_CONFLICT)
        details = {'approver': user.full_name, 'employee_id': user.employee_id, 'branch': branch.branch_name if branch else 'All branches'}
        with transaction.atomic():
            row = serializer.save(assigned_by=request.user)
            _audit(request, 'position_change_approver_added', row.pk, details)
        return success('Approver added.', _settings_data(request.user), http_status=status.HTTP_201_CREATED)


class PositionChangeApproverDetailView(APIView):
    permission_classes = [IsAuthenticated, IsWorkflowAdmin]

    def delete(self, request, pk):
        row = PositionChangeApprover.objects.select_related('user', 'branch').filter(pk=pk).first()
        if row is None:
            return error('Approver not found.', http_status=status.HTTP_404_NOT_FOUND)
        details = {'approver': row.user.full_name, 'employee_id': row.user.employee_id, 'branch': row.branch.branch_name if row.branch_id else 'All branches'}
        with transaction.atomic():
            row.delete()
            _audit(request, 'position_change_approver_removed', pk, details)
        return success('Approver removed.', _settings_data(request.user))
