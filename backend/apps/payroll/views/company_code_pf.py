"""Company code PF override (Settings > Payroll Configuration > Company Code Config) and employee PF settings."""
import json
import logging

from django.core.serializers.json import DjangoJSONEncoder
from django.shortcuts import get_object_or_404
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from apps.accounts.models import AuditLog, User
from apps.branch.models import Branch
from apps.payroll.models import EmployeePFSettings
from apps.payroll.serializers_pf import EmployeePFSettingsSerializer
from apps.payroll.services_company_code_pf import (
    OverrideRefused, effective_configuration, reset_override, save_override,
)
from apps.payroll.views.shared import _is_admin
from core.permissions import has_perm as _has_perm
from core.responses import error, first_error, get_client_ip, success

logger = logging.getLogger(__name__)


def _branch_in_scope(request, branch_pk):
    """The company code, or None when the user may not see it (same rule as payroll cycles: admin or own company code)."""
    branch = get_object_or_404(Branch.objects.select_related('state'), pk=branch_pk)
    if _is_admin(request.user) or request.user.branch == branch.branch_name:
        return branch
    return None


def _plain(data) -> dict:
    """Serializer output as JSON-safe values (UUIDs, decimals and dates as text) for the audit log's JSON column."""
    return json.loads(json.dumps(dict(data), cls=DjangoJSONEncoder))


def _employee_in_scope(request, employee_pk):
    employee = get_object_or_404(User, pk=employee_pk)
    if _is_admin(request.user) or request.user.branch == employee.branch:
        return employee
    return None


def _refused(exc: OverrideRefused):
    return error(str(exc), data={'errors': exc.errors}, http_status=exc.http_status)


class CompanyCodePfConfigView(APIView):
    """GET the PF configuration in effect for a company code (each value with its source); PUT a dated override."""

    permission_classes = [IsAuthenticated]

    def get(self, request, branch_pk):
        if not _has_perm(request.user, 'payroll.view'):
            return error('You do not have permission to view payroll configuration.', http_status=403)
        branch = _branch_in_scope(request, branch_pk)
        if branch is None:
            return error('Company code not found.', http_status=404)
        return success('PF configuration retrieved.', effective_configuration(branch))

    def put(self, request, branch_pk):
        if not _has_perm(request.user, 'payroll.edit'):
            return error('Only payroll administrators can change the PF configuration.', http_status=403)
        branch = _branch_in_scope(request, branch_pk)
        if branch is None:
            return error('Company code not found.', http_status=404)
        try:
            save_override(
                branch, request.data, user=request.user, ip_address=get_client_ip(request),
                can_approve_exceptions=_has_perm(request.user, 'settings.edit'),
            )
        except OverrideRefused as exc:
            return _refused(exc)
        logger.info('Company code %s PF override saved by user %s', branch.pk, request.user.pk)
        return success('PF configuration saved.', effective_configuration(branch))


class CompanyCodePfResetView(APIView):
    """POST: every PF value back to the system default from a date (recorded as a new dated revision)."""

    permission_classes = [IsAuthenticated]

    def post(self, request, branch_pk):
        if not _has_perm(request.user, 'payroll.edit'):
            return error('Only payroll administrators can change the PF configuration.', http_status=403)
        branch = _branch_in_scope(request, branch_pk)
        if branch is None:
            return error('Company code not found.', http_status=404)
        try:
            reset_override(branch, request.data, user=request.user, ip_address=get_client_ip(request))
        except OverrideRefused as exc:
            return _refused(exc)
        return success('PF configuration reset to the system defaults.', effective_configuration(branch))


class EmployeePFSettingsView(APIView):
    """GET / PUT an employee's PF membership, EPS eligibility, approved higher wages and VPF."""

    permission_classes = [IsAuthenticated]

    def get(self, request, employee_pk):
        if not _has_perm(request.user, 'payroll.view'):
            return error('You do not have permission to view payroll settings.', http_status=403)
        employee = _employee_in_scope(request, employee_pk)
        if employee is None:
            return error('Employee not found.', http_status=404)
        row = EmployeePFSettings.objects.filter(employee=employee).first()
        data = EmployeePFSettingsSerializer(row).data if row else EmployeePFSettingsSerializer.defaults(employee.pk)
        return success('PF settings retrieved.', data)

    def put(self, request, employee_pk):
        if not _has_perm(request.user, 'payroll.edit'):
            return error('Only payroll administrators can change PF settings.', http_status=403)
        employee = _employee_in_scope(request, employee_pk)
        if employee is None:
            return error('Employee not found.', http_status=404)
        row = EmployeePFSettings.objects.filter(employee=employee).first()
        before = _plain(EmployeePFSettingsSerializer(row).data if row else EmployeePFSettingsSerializer.defaults(employee.pk))
        serializer = EmployeePFSettingsSerializer(row, data=request.data, partial=row is not None)
        if not serializer.is_valid():
            return error(first_error(serializer.errors), data={'errors': serializer.errors})
        saved = serializer.save(employee=employee, updated_by=request.user)
        after = _plain(EmployeePFSettingsSerializer(saved).data)
        AuditLog.objects.create(
            user=request.user, action='employee_pf_settings_saved', module='payroll', object_id=str(employee.pk),
            changes={'from': before, 'to': after}, ip_address=get_client_ip(request) or None, branch=employee.branch,
        )
        return success('PF settings saved.', after)
