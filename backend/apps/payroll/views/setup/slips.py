"""New-engine salary slips (shadow): list, create or recalculate for one employee and period, read, submit, cancel, PDF."""
from __future__ import annotations

from django.http import HttpResponse
from django.shortcuts import get_object_or_404

from apps.accounts.models import User
from apps.payroll.models_salary_slip import SalarySlip
from apps.payroll.serializers_slips import SalarySlipSerializer, SlipRequestSerializer
from apps.payroll.services_salary_masters import MastersError
from apps.payroll.services_salary_slip import cancel_slip, create_slip, recalculate_slip, submit_slip
from apps.payroll.services_salary_slip_pdf import render_salary_slip_pdf
from apps.payroll.views.setup.shared import SetupView, invalid, page_of, refused
from core.employee_order import employee_id_order
from core.responses import error, success


def _slips():
    return SalarySlip.objects.select_related('employee', 'structure').prefetch_related('lines')


class SlipListView(SetupView):
    def get(self, request):
        slips = _slips()
        params = request.query_params
        if params.get('employee'):
            slips = slips.filter(employee__employee_id=params['employee'])
        if params.get('status'):
            slips = slips.filter(status=params['status'])
        if params.get('period_start'):
            slips = slips.filter(period_start=params['period_start'])
        return page_of(request, slips.order_by('-period_start', *employee_id_order('employee')), SalarySlipSerializer, 'Salary slips retrieved.')

    def post(self, request):
        serializer = SlipRequestSerializer(data=request.data)
        if not serializer.is_valid():
            return invalid(serializer)
        data = serializer.validated_data
        employee = User.objects.filter(pk=data['employee']).first()
        if employee is None:
            return error('Employee not found.', data={'employee': 'Not found.'})
        try:
            slip = create_slip(employee, data['period_start'], data['period_end'], request.user, data.get('posting_date'))
        except MastersError as exc:
            return refused(exc)
        return success('Draft salary slip calculated.', data=SalarySlipSerializer(_slips().get(pk=slip.pk)).data, http_status=201)


class SlipDetailView(SetupView):
    def get(self, request, pk):
        return success('Salary slip retrieved.', data=SalarySlipSerializer(get_object_or_404(_slips(), pk=pk)).data)


class SlipActionView(SetupView):
    """POST .../recalculate/, .../submit/ or .../cancel/ (the URL picks the action)."""

    slip_action = ''
    ACTIONS = {'recalculate': recalculate_slip, 'submit': submit_slip, 'cancel': cancel_slip}
    MESSAGES = {'recalculate': 'Salary slip recalculated.', 'submit': 'Salary slip submitted.', 'cancel': 'Salary slip cancelled.'}

    def post(self, request, pk):
        slip = get_object_or_404(_slips(), pk=pk)
        if self.slip_action == 'submit' and slip.entry_rows.exclude(entry__status='cancelled').exists():
            return error('This slip belongs to a payroll entry. Submit the entry instead (maker-checker).', http_status=400)
        try:
            slip = self.ACTIONS[self.slip_action](slip, request.user)
        except MastersError as exc:
            return refused(exc)
        return success(self.MESSAGES[self.slip_action], data=SalarySlipSerializer(_slips().get(pk=slip.pk)).data)


class SlipPdfView(SetupView):
    def get(self, request, pk):
        slip = get_object_or_404(_slips(), pk=pk)
        response = HttpResponse(render_salary_slip_pdf(slip), content_type='application/pdf')
        response['Content-Disposition'] = f'attachment; filename="salary-slip-{slip.employee.employee_id}-{slip.period_start:%Y-%m}.pdf"'
        return response
