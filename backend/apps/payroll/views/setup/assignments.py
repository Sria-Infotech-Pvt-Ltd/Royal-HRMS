"""Salary structure assignments: list (by employee / status), create as draft, change while draft, submit, cancel, and
"which assignment applies on a date". A change in salary is a NEW assignment from a later date; history is kept."""
from __future__ import annotations

from django.shortcuts import get_object_or_404
from django.utils.dateparse import parse_date

from apps.accounts.models import User
from apps.payroll.models_compensation import EmployeeCompensation
from apps.payroll.serializers_masters import AssignmentSerializer
from apps.payroll.services_salary_masters import MastersError, active_assignment, audit, cancel_assignment, submit_assignment
from apps.payroll.views.setup.shared import SetupView, invalid, page_of, refused
from core.responses import error, success


def _assignments():
    return EmployeeCompensation.objects.select_related('employee', 'pay_structure').order_by('-effective_from', '-created_at')


def _employee(reference: str):
    reference = (reference or '').strip()
    if not reference:
        return None
    return User.objects.filter(employee_id=reference).first() or (User.objects.filter(pk=reference).first() if len(reference) >= 32 else None)


class AssignmentListView(SetupView):
    def get(self, request):
        assignments = _assignments()
        if request.query_params.get('employee'):
            employee = _employee(request.query_params['employee'])
            assignments = assignments.filter(employee=employee) if employee else assignments.none()
        if request.query_params.get('status'):
            assignments = assignments.filter(status=request.query_params['status'])
        return page_of(request, assignments, AssignmentSerializer, 'Salary structure assignments retrieved.')

    def post(self, request):
        serializer = AssignmentSerializer(data=request.data)
        if not serializer.is_valid():
            return invalid(serializer)
        data = serializer.validated_data
        annual_ctc = data.pop('annual_ctc', None)
        if annual_ctc is None:
            annual_ctc = (data.get('base', 0) + data.get('variable', 0)) * 12
        assignment = serializer.save(status=EmployeeCompensation.STATUS_DRAFT, annual_ctc=annual_ctc)
        audit(request.user, 'salary_assignment_created', assignment, {'employee_id': assignment.employee.employee_id})
        return success('Assignment created as a draft.', data=AssignmentSerializer(assignment).data, http_status=201)


class AssignmentDetailView(SetupView):
    def get(self, request, pk):
        return success('Assignment retrieved.', data=AssignmentSerializer(get_object_or_404(_assignments(), pk=pk)).data)

    def patch(self, request, pk):
        assignment = get_object_or_404(_assignments(), pk=pk)
        if assignment.status != EmployeeCompensation.STATUS_DRAFT:
            return error('A submitted or cancelled assignment cannot be changed. Create a new one from a later date.')
        serializer = AssignmentSerializer(assignment, data=request.data, partial=True)
        if not serializer.is_valid():
            return invalid(serializer)
        return success('Assignment saved.', data=AssignmentSerializer(serializer.save()).data)


class AssignmentSubmitView(SetupView):
    def post(self, request, pk):
        try:
            assignment = submit_assignment(get_object_or_404(_assignments(), pk=pk), request.user)
        except MastersError as exc:
            return refused(exc)
        return success('Assignment submitted.', data=AssignmentSerializer(assignment).data)


class AssignmentCancelView(SetupView):
    def post(self, request, pk):
        try:
            assignment = cancel_assignment(get_object_or_404(_assignments(), pk=pk), request.user)
        except MastersError as exc:
            return refused(exc)
        return success('Assignment cancelled.', data=AssignmentSerializer(assignment).data)


class ActiveAssignmentView(SetupView):
    """GET ?employee=<code or id>&date=YYYY-MM-DD -> {"assignment": the one in force on that date, or null}."""

    def get(self, request):
        employee = _employee(request.query_params.get('employee', ''))
        on_date = parse_date(request.query_params.get('date', '') or '')
        if employee is None or on_date is None:
            return error('Give an employee and a date (YYYY-MM-DD).')
        assignment = active_assignment(employee, on_date)
        return success('Assignment in force.', data={'assignment': AssignmentSerializer(assignment).data if assignment else None})
