"""Additional Salary (one-off amounts), the shadow run and comparison against live payroll, and CTC conversion."""
from __future__ import annotations

from django.http import HttpResponse
from django.shortcuts import get_object_or_404

from apps.payroll.models import PayrollCycle
from apps.payroll.models_pay_structure import PayStructure
from apps.payroll.models_salary_slip import AdditionalSalary
from apps.payroll.serializers_masters import plain_number
from apps.payroll.serializers_slips import AdditionalSalarySerializer
from apps.payroll.services_ctc_conversion import convert_ctc_configs
from apps.payroll.services_salary_masters import MastersError, audit
from apps.payroll.services_shadow_compare import compare_cycle, report_csv, shadow_run_cycle
from apps.payroll.views.setup.shared import SetupView, invalid, page_of, refused
from core.responses import error, success


def _additional():
    return AdditionalSalary.objects.select_related('employee', 'component')


class AdditionalSalaryListView(SetupView):
    def get(self, request):
        items = _additional()
        if request.query_params.get('employee'):
            items = items.filter(employee__employee_id=request.query_params['employee'])
        if request.query_params.get('status'):
            items = items.filter(status=request.query_params['status'])
        return page_of(request, items, AdditionalSalarySerializer, 'Additional salary retrieved.')

    def post(self, request):
        serializer = AdditionalSalarySerializer(data=request.data)
        if not serializer.is_valid():
            return invalid(serializer)
        item = serializer.save(created_by=request.user, status=AdditionalSalary.STATUS_DRAFT)
        audit(request.user, 'additional_salary_created', item, {'employee_id': item.employee.employee_id, 'component': item.component.code})
        return success('Additional salary saved as a draft.', data=AdditionalSalarySerializer(item).data, http_status=201)


class AdditionalSalaryActionView(SetupView):
    """POST .../submit/ (draft -> submitted, then pulled into slips) or .../cancel/ (submitted -> cancelled)."""

    move = ''
    RULES = {'submit': (AdditionalSalary.STATUS_DRAFT, AdditionalSalary.STATUS_SUBMITTED),
             'cancel': (AdditionalSalary.STATUS_SUBMITTED, AdditionalSalary.STATUS_CANCELLED)}

    def post(self, request, pk):
        item = get_object_or_404(_additional(), pk=pk)
        before, after = self.RULES[self.move]
        if item.status != before:
            return error(f'Only a {before} entry can be {"submitted" if self.move == "submit" else "cancelled"}.')
        item.status = after
        item.save(update_fields=['status', 'updated_at'])
        audit(request.user, f'additional_salary_{after}', item, {'employee_id': item.employee.employee_id})
        return success('Saved.', data=AdditionalSalarySerializer(item).data)


def _report_json(report: dict) -> dict:
    rows = [{**row, 'live': plain_number(row['live']), 'new': plain_number(row['new']), 'difference': plain_number(row['difference'])}
            for row in report['rows']]
    return {**report, 'tolerance': plain_number(report['tolerance']), 'rows': rows}


class ShadowRunView(SetupView):
    """POST {"cycle": <live payroll cycle id>}: make or recalculate a new-engine draft slip for everyone on that cycle."""

    def post(self, request):
        cycle = PayrollCycle.objects.filter(pk=request.data.get('cycle')).first()
        if cycle is None:
            return error('Choose a payroll cycle.', data={'cycle': 'Not found.'})
        outcome = shadow_run_cycle(cycle, request.user)
        return success(f'{outcome["created"]} shadow slip(s) made.', data=outcome)


class ShadowCompareView(SetupView):
    """GET ?cycle=<id>[&export=csv]: new engine vs live payroll, per employee per component, flagged above the tolerance."""

    def get(self, request):
        cycle = get_object_or_404(PayrollCycle, pk=request.query_params.get('cycle'))
        report = compare_cycle(cycle)
        if request.query_params.get('export') == 'csv':
            response = HttpResponse(report_csv(report), content_type='text/csv')
            response['Content-Disposition'] = f'attachment; filename="shadow-comparison-{cycle.cycle_start:%Y-%m}.csv"'
            return response
        return success('Comparison ready.', data=_report_json(report))


class CtcConversionView(SetupView):
    """POST {"structure": <submitted structure id>}: draft assignments from current CTC configs, with a review report."""

    def post(self, request):
        structure = PayStructure.objects.filter(pk=request.data.get('structure')).first()
        if structure is None:
            return error('Choose a submitted salary structure.', data={'structure': 'Not found.'})
        try:
            report = convert_ctc_configs(structure, request.user)
        except MastersError as exc:
            return refused(exc)
        for entry in report['employees']:
            entry['rows'] = _report_json({'rows': entry['rows'], 'tolerance': 0})['rows']
            entry['annual_ctc'], entry['base'] = plain_number(entry['annual_ctc']), plain_number(entry['base'])
        report['tolerance'] = plain_number(report['tolerance'])
        return success(f'{len(report["employees"])} draft assignment(s) made for review.', data=report)
