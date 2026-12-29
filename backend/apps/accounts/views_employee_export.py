"""Employee Directory > Export Excel.

POST /employees/export/fields/   the fields to choose from, by category, and how many employees the filters export (GET works too)
POST /employees/export/          {fields: [key, ...]}: the .xlsx file, one row per employee, the columns in the order given

Both take what the table is showing in the body: {toolbar, filters, sort} (see views_employee_directory); without `toolbar` the
directory's own filters are read from the query parameters. Both need employees.view and employees.export. A locked field (see
services_employee_export_fields) is refused, never silently dropped, as a column, a filter or a sort. Every download is
audit-logged with the fields it contained.
"""
from __future__ import annotations

import logging

from django.http import HttpResponse
from django.utils import timezone
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from apps.accounts.models import AuditLog
from apps.accounts.services_directory import DirectoryRequest, employees_for, parse_toolbar
from apps.accounts.services_directory_base import DirectoryField
from apps.accounts.services_directory_filters import DirectoryQueryError
from apps.accounts.services_employee_export import EXPORT_MAX_ROWS, XLSX_TYPE, build_workbook, exportable
from apps.accounts.services_employee_export_fields import catalogue_for, directory_fields, permitted_fields
from apps.accounts.throttles import EmployeeExportRateThrottle
from apps.accounts.views.employees_list import audited_filters
from core.permissions import has_perm
from core.responses import error, get_client_ip, success

logger = logging.getLogger(__name__)


def _export_refusal(user):
    if has_perm(user, 'employees.view') and has_perm(user, 'employees.export'):
        return None
    return error('You do not have permission to export employees.', http_status=403)


def _chosen_fields(user, requested) -> tuple[list[DirectoryField], object]:
    """The requested fields in the order asked for, or an error response."""
    if not isinstance(requested, list) or not requested or not all(isinstance(key, str) for key in requested):
        return [], error('Choose at least one field.', data={'fields': ['Choose at least one field.']})
    available = {item.key: item for item in directory_fields()}
    wanted = list(dict.fromkeys(requested))
    if not set(wanted) <= set(available):
        return [], error('Some of the chosen fields no longer exist. Reopen the export and choose again.')
    chosen = [available[key] for key in wanted]
    locked = [item.label for item in chosen if item.permission and not has_perm(user, item.permission)]
    if locked:
        return [], error('You do not have permission to export: ' + ', '.join(locked) + '.', http_status=403)
    return chosen, None


def _toolbar(request) -> dict:
    data = request.data if isinstance(request.data, dict) else {}
    return parse_toolbar(data['toolbar']) if 'toolbar' in data else request.query_params


def _employees(request):
    """The employees the table lists, as far as this person may export them."""
    data = request.data if isinstance(request.data, dict) else {}
    return exportable(employees_for(request.user, permitted_fields(request.user), data, _toolbar(request)), request.user)


def _audited_changes(request, fields: list[DirectoryField], employee_ids: list[str]) -> dict:
    changes = {
        'rows': len(employee_ids), 'format': 'xlsx', 'fields': [item.key for item in fields],
        'filters': audited_filters(DirectoryRequest(request.user, _toolbar(request))),
        'employee_ids': employee_ids,   # whose data left, should a file ever leak
    }
    if protected := [item.key for item in fields if item.permission]:
        changes['protected_fields'] = protected
    # Which fields were filtered and how, never the value: it can be a name, an email or a date of birth.
    if added := request.data.get('filters'):
        changes['added_filters'] = [{'field': entry['field'], 'op': entry['op']} for entry in added]
    return changes


class EmployeeExportFieldsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        refusal = _export_refusal(request.user)
        if refusal is not None:
            return refusal
        try:
            count = _employees(request).count()
        except DirectoryQueryError as problem:
            return error(str(problem))
        return success('Export fields retrieved.', data={'categories': catalogue_for(request.user), 'employee_count': count})

    def post(self, request):
        return self.get(request)


class EmployeeExportView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [EmployeeExportRateThrottle]

    def post(self, request):
        refusal = _export_refusal(request.user)
        if refusal is not None:
            return refusal
        fields, problem = _chosen_fields(request.user, request.data.get('fields') if isinstance(request.data, dict) else None)
        if problem is not None:
            return problem
        try:
            employees = _employees(request)
        except DirectoryQueryError as refused:
            return error(str(refused))
        total = employees.count()
        if total == 0:
            return error('No employees to export. Change the directory filters and try again.')
        if total > EXPORT_MAX_ROWS:
            return error(f'This export has {total} employees; the limit is {EXPORT_MAX_ROWS}. Narrow the directory filters and try again.')

        content, exported_ids = build_workbook(employees, fields)
        AuditLog.objects.create(
            user=request.user, action='employees_exported', module='employees', object_id='',
            changes=_audited_changes(request, fields, exported_ids), branch=request.user.branch or '', ip_address=get_client_ip(request),
        )
        logger.info('Employee directory exported by %s: %s rows, %s fields', request.user.pk, len(exported_ids), len(fields))
        response = HttpResponse(content, content_type=XLSX_TYPE)
        response['Content-Disposition'] = f'attachment; filename="employee-directory-{timezone.localdate().isoformat()}.xlsx"'
        response['Cache-Control'] = 'no-store'
        return response
