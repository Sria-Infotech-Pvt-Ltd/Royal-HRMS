"""Payroll reports API (shadow slips): five reports, filterable by period, branch, department, designation and status, exportable to CSV and Excel.
Readable only with payroll.view (not edit, not approve): these are people's pay figures."""
from __future__ import annotations

from django.http import HttpResponse
from django.utils import timezone

from apps.accounts.models import AuditLog
from apps.payroll.services_report_export import CSV_TYPE, XLSX_TYPE, to_csv, to_xlsx
from apps.payroll.services_slip_reports import REPORTS
from apps.payroll.views.setup.entries import EntryView
from core.responses import error, success


class SlipReportView(EntryView):
    read_needs = ('payroll.view',)

    def get(self, request, key):
        report = REPORTS.get(key)
        if report is None:
            return error(f'Unknown report. Use one of: {", ".join(REPORTS)}.', http_status=404)
        params = {name: request.query_params.get(name, '') for name in ('period_start', 'period_end', 'branch', 'department', 'designation', 'status')}
        try:
            data = report(params)
        except ValueError:
            return error('Give dates as YYYY-MM-DD.')
        export = request.query_params.get('export')
        if export in ('csv', 'xlsx'):
            AuditLog.objects.create(user=request.user, action='payroll_report_exported', module='payroll', object_id=key,
                                    changes={'report': key, 'format': export, 'rows': len(data['rows'])})
            body, content_type = (to_csv(data), CSV_TYPE) if export == 'csv' else (to_xlsx(data), XLSX_TYPE)
            response = HttpResponse(body, content_type=content_type)
            response['Content-Disposition'] = f'attachment; filename="{key}-{timezone.localdate()}.{export}"'
            return response
        return success('Report retrieved.', data=data)
