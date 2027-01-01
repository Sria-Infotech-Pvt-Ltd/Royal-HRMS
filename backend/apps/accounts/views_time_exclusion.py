"""
Whether one employee is excluded from Time Management.

GET  /employees/<id>/time-exclusion/    the setting, for whoever may see the employee
PUT  /employees/<id>/time-exclusion/    {is_excluded, reason}
"""
from __future__ import annotations

from rest_framework import serializers, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from apps.accounts.models import TimeManagementExclusion, User
from apps.accounts.services_time_exclusion import ExclusionRefused, may_change, open_period, set_exclusion
from apps.accounts.throttles import EmploymentChangeRateThrottle
from apps.accounts.views.shared import _employee_out_of_scope_strict, _get_employee
from core.optional_tables import WAITING_FOR_DATABASE, has_table
from core.permissions import has_perm
from core.responses import error, first_error, get_client_ip, success

_DENIED = 'You do not have permission to perform this action.'


class _SettingSerializer(serializers.Serializer):
    is_excluded = serializers.BooleanField()
    reason = serializers.CharField(max_length=TimeManagementExclusion.MAX_REASON_LENGTH)


def _setting(actor: User, employee: User) -> dict:
    period, is_ready = open_period(employee), has_table(TimeManagementExclusion)
    return {
        'is_excluded': period is not None,
        'since': period.starts_on.isoformat() if period else None,
        'reason': period.reason if period else '',
        'changed_by': period.started_by.full_name if period and period.started_by else '',
        'can_change': is_ready and may_change(actor, employee),
        'is_ready': is_ready, 'waiting_message': '' if is_ready else WAITING_FOR_DATABASE,
    }


class TimeExclusionView(APIView):
    permission_classes = [IsAuthenticated]

    def get_throttles(self):
        return [EmploymentChangeRateThrottle()] if self.request.method == 'PUT' else super().get_throttles()

    def _employee(self, request, employee_id: str) -> User | None:
        employee = _get_employee(employee_id)
        return None if employee is None or _employee_out_of_scope_strict(request.user, employee) else employee

    def get(self, request, employee_id: str):
        if not has_perm(request.user, 'employees.view') and not has_perm(request.user, 'settings.edit'):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        employee = self._employee(request, employee_id)
        if employee is None:
            return error('Employee not found.', http_status=status.HTTP_404_NOT_FOUND)
        return success('Time Management setting retrieved.', data=_setting(request.user, employee))

    def put(self, request, employee_id: str):
        if not has_perm(request.user, 'employees.edit') and not has_perm(request.user, 'settings.edit'):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        employee = self._employee(request, employee_id)
        if employee is None:
            return error('Employee not found.', http_status=status.HTTP_404_NOT_FOUND)
        if not may_change(request.user, employee):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        if not has_table(TimeManagementExclusion):
            return error(WAITING_FOR_DATABASE, http_status=status.HTTP_409_CONFLICT)
        serializer = _SettingSerializer(data=request.data)
        if not serializer.is_valid():
            return error(first_error(serializer.errors), data=serializer.errors)
        try:
            set_exclusion(request.user, employee, serializer.validated_data['is_excluded'], serializer.validated_data['reason'], get_client_ip(request))
        except ExclusionRefused as exc:
            return error(str(exc), data={'reason': str(exc)})
        return success('Time Management setting saved.', data=_setting(request.user, employee))
