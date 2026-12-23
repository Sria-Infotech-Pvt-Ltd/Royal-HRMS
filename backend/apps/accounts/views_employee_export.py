"""Employee Directory > Export Excel.

GET  /employees/export/fields/   the fields to choose from, by category, and how many employees the current filters export
POST /employees/export/          {fields: [key, ...]}: the .xlsx file, one row per employee and one column per field

Both take the directory's own filters as query parameters (search, department, branch, status ...) and need employees.view and
employees.export. A locked field (see services_employee_export_fields) is refused, never silently dropped. Every download is
audit-logged with the fields it contained.
"""
from __future__ import annotations

import logging

from django.http import HttpResponse
from django.utils import timezone
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from apps.accounts.models import AuditLog
from apps.accounts.services_employee_export import EXPORT_MAX_ROWS, XLSX_TYPE, build_workbook, exportable
from apps.accounts.services_employee_export_fields import ExportField, catalogue_for, export_fields
from apps.accounts.views.employees_list import audited_filters, directory_queryset
from core.permissions import has_perm
from core.responses import error, get_client_ip, success

logger = logging.getLogger(__name__)


def _export_refusal(user):
    if has_perm(user, 'employees.view') and has_perm(user, 'employees.export'):
        return None
    return error('You do not have permission to export employees.', http_status=403)


def _chosen_fields(user, requested) -> tuple[list[ExportField], object]:
    """The requested fields in column order, or an error response."""
    if not isinstance(requested, list) or not requested or not all(isinstance(key, str) for key in requested):
        return [], error('Choose at least one field.', data={'fields': ['Choose at least one field.']})
    available = export_fields()
    unknown = set(requested) - {item.key for item in available}
    if unknown:
        return [], error('Some of the chosen fields no longer exist. Reopen the export and choose again.')
    chosen = [item for item in available if item.key in set(requested)]
    locked = [item.label for item in chosen if item.permission and not has_perm(user, item.permission)]
    if locked:
        return [], error('You do not have permission to export: ' + ', '.join(locked) + '.', http_status=403)
    return chosen, None


class EmployeeExportFieldsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        refusal = _export_refusal(request.user)
        if refusal is not None:
            return refusal
        directory = directory_queryset(request)
        if isinstance(directory, str):
            return error(directory)
        return success('Export fields retrieved.', data={
            'categories': catalogue_for(request.user), 'employee_count': exportable(directory, request.user).count(),
        })


class EmployeeExportView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        refusal = _export_refusal(request.user)
        if refusal is not None:
            return refusal
        fields, problem = _chosen_fields(request.user, request.data.get('fields'))
        if problem is not None:
            return problem
        directory = directory_queryset(request)
        if isinstance(directory, str):
            return error(directory)
        employees = exportable(directory, request.user)
        total = employees.count()
        if total == 0:
            return error('No employees to export. Change the directory filters and try again.')
        if total > EXPORT_MAX_ROWS:
            return error(f'This export has {total} employees; the limit is {EXPORT_MAX_ROWS}. Narrow the directory filters and try again.')

        content, exported_ids = build_workbook(employees, fields)
        changes = {'rows': len(exported_ids), 'format': 'xlsx', 'fields': [item.key for item in fields], 'filters': audited_filters(request)}
        changes['employee_ids'] = exported_ids   # whose data left, should a file ever leak
        AuditLog.objects.create(
            user=request.user, action='employees_exported', module='employees', object_id='',
            changes=changes, branch=request.user.branch or '', ip_address=get_client_ip(request),
        )
        logger.info('Employee directory exported by %s: %s rows, %s fields', request.user.pk, len(exported_ids), len(fields))
        response = HttpResponse(content, content_type=XLSX_TYPE)
        response['Content-Disposition'] = f'attachment; filename="employee-directory-{timezone.localdate().isoformat()}.xlsx"'
        response['Cache-Control'] = 'no-store'
        return response
