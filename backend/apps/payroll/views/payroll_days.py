"""
Payroll Days API (services_payroll_days): HR's manual payroll LOP / pay days.

GET    /payroll/cycles/<pk>/payroll-days/                         per-employee days + override
PUT    /payroll/cycles/<pk>/payroll-days/<employee>/              {lop_days | pay_days, reason}
DELETE /payroll/cycles/<pk>/payroll-days/<employee>/              {reason} — reset to attendance
POST   /payroll/cycles/<pk>/payroll-days/import/                  file, reason, dry_run
GET    /payroll/cycles/<pk>/payroll-days/import/template/         xlsx pre-filled with the run's employees
"""
import io
import logging

from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from apps.accounts.models import User
from apps.payroll import services_payroll_days as days
from apps.payroll.models import PayrollCycle, PayrollDaysOverride
from apps.payroll.services_payroll_approval import cycle_in_scope
from apps.payroll.services_structure_import import read_rows
from core.permissions import has_perm
from core.responses import error, success

logger = logging.getLogger(__name__)


def _cycle(request, pk, perm):
    if not has_perm(request.user, perm):
        return None, error('Only HR / payroll users can manage payroll days.', http_status=403)
    cycle = get_object_or_404(PayrollCycle.objects.select_related('branch'), pk=pk)
    if not cycle_in_scope(request.user, cycle):
        return None, error('Payroll cycle not found.', http_status=404)
    return cycle, None


def _fail(exc: days.PayrollDaysError):
    return error(exc.message, http_status=exc.status)


class PayrollDaysListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        cycle, problem = _cycle(request, pk, 'payroll.view')
        if problem:
            return problem
        locked = days.lock_reason(cycle)
        return success('Payroll days retrieved.', {
            'results': days.rows(cycle, request.user),
            'editable': locked is None and has_perm(request.user, 'payroll.edit'),
            'lock_reason': locked,
            'cycle_start': cycle.cycle_start.isoformat(), 'cycle_end': cycle.cycle_end.isoformat(),
        })


class PayrollDaysDetailView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [JSONParser, FormParser]

    def put(self, request, pk, employee_pk):
        cycle, problem = _cycle(request, pk, 'payroll.edit')
        if problem:
            return problem
        employee = get_object_or_404(User, pk=employee_pk)
        has_lop, has_pay = request.data.get('lop_days') not in (None, ''), request.data.get('pay_days') not in (None, '')
        if has_lop == has_pay:
            return error('Enter either LOP days or pay days (one of them).')
        entered_as = PayrollDaysOverride.ENTERED_LOP if has_lop else PayrollDaysOverride.ENTERED_PAY_DAYS
        try:
            result = days.set_override(cycle, employee, entered_as=entered_as,
                                       value=request.data.get('lop_days' if has_lop else 'pay_days'),
                                       reason=request.data.get('reason'), request=request)
        except days.PayrollDaysError as exc:
            return _fail(exc)
        message = 'Payroll days saved.' if result['changed'] else 'No change — same as saved.'
        if result['approvals_reset']:
            message += ' Attendance approvals were reset: get them approved again, then Recompute.'
        elif result['changed']:
            message += ' Recompute the payroll run to apply them.'
        return success(message, result)

    def delete(self, request, pk, employee_pk):
        cycle, problem = _cycle(request, pk, 'payroll.edit')
        if problem:
            return problem
        employee = get_object_or_404(User, pk=employee_pk)
        try:
            result = days.reset_override(cycle, employee, reason=request.data.get('reason'), request=request)
        except days.PayrollDaysError as exc:
            return _fail(exc)
        message = 'Reset to the attendance calculation.' if result['changed'] else 'Nothing to reset.'
        if result['approvals_reset']:
            message += ' Attendance approvals were reset: get them approved again, then Recompute.'
        return success(message, result)


class PayrollDaysImportView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request, pk):
        cycle, problem = _cycle(request, pk, 'payroll.edit')
        if problem:
            return problem
        locked = days.lock_reason(cycle)
        if locked:
            return error(locked, http_status=409)
        uploaded = request.FILES.get('file')
        if not uploaded:
            return error('Attach a CSV or Excel (.xlsx) file.')
        parsed, problem = read_rows(uploaded, days.COLUMNS, days.REQUIRED)
        if problem:
            return error(problem)
        plan = days.plan_import(cycle, request.user, parsed)
        summary = days.summarise(plan)
        data = {'summary': summary, 'rows': plan}
        if str(request.data.get('dry_run', '')).lower() in ('1', 'true', 'yes'):
            return success('Preview ready. Nothing has been saved yet.', data)
        if summary[days.ERROR]:
            return error(f'{summary[days.ERROR]} of {len(plan)} row(s) have errors. Nothing was imported — fix them '
                         'and upload the file again.', data=data)
        try:
            result = days.apply_import(cycle, plan, batch_reason=request.data.get('reason'), request=request)
        except days.PayrollDaysError as exc:
            return _fail(exc)
        message = f"{result['imported']} employee(s) updated."
        if result['approvals_reset']:
            message += ' Attendance approvals were reset: get them approved again, then Recompute.'
        return success(message, {**data, **result}, http_status=201)


class PayrollDaysTemplateView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        cycle, problem = _cycle(request, pk, 'payroll.edit')
        if problem:
            return problem
        import openpyxl
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = 'Payroll Days'
        ws.append(days.HEADERS)
        for row in days.template_rows(cycle, request.user):
            ws.append(row)
        buf = io.BytesIO()
        wb.save(buf)
        resp = HttpResponse(buf.getvalue(),
                            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        resp['Content-Disposition'] = (f'attachment; filename="Payroll_Days_{cycle.cycle_start:%d%b%Y}_to_'
                                       f'{cycle.cycle_end:%d%b%Y}.xlsx"')
        return resp
