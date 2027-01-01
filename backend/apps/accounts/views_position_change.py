"""
Position Change Request & Approval API. The only way to change a position somebody already holds.

GET    /employees/<code>/position-change/            may I raise one for this employee, and is one already open
GET    /employees/<code>/position-change/form/       the automatically filled part of the form, my draft, the date limits
GET    /employees/<code>/position-change/options/    positions vacant on ?effective_date=, their departments, possible managers
GET    /employees/<code>/position-history/           Position Change History of the profile (paginated)
GET    /position-changes/?scope=approvals|mine       list, with search, filters, sorting and pages
GET    /position-changes/team/?search=               the people I may raise a change for (paginated)
POST   /position-changes/                            save a draft for {employee: <code>}
GET    /position-changes/<id>/                       one request
PATCH  /position-changes/<id>/                       edit my draft
DELETE /position-changes/<id>/                       discard my draft
POST   /position-changes/<id>/submit|approve|reject|cancel/

Who may do what: services_position_change_access.py. The steps themselves: services_position_change.py.
"""
from __future__ import annotations

import logging

from django.utils import timezone
from django.utils.dateparse import parse_date
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from apps.accounts import services_position_change as workflow
from apps.accounts.models import PositionChangeHistory, PositionChangeRequest
from apps.accounts.serializers_position_change import PositionChangeHistorySerializer, PositionChangeWriteSerializer
from apps.accounts.services_position_change_access import can_see_all_outcomes, raise_access, visible_requests
from apps.accounts.services_position_change_errors import PositionChangeError
from apps.accounts.services_position_change_queries import filtered_requests, list_departments, status_counts
from apps.accounts.services_position_change_team import raisable_people, team_rows
from apps.accounts.services_position_change_view_data import change_state, form_data, form_options, request_detail, request_row
from apps.accounts.views.shared import _employee_out_of_branch_scope, _get_employee
from core.pagination import paginate, paginated_data
from core.permissions import has_perm
from core.responses import error, first_error, get_client_ip, success

logger = logging.getLogger(__name__)

EMPLOYEE_NOT_FOUND = 'Employee not found.'
REQUEST_NOT_FOUND = 'Request not found.'


def refused(exc: PositionChangeError):
    return error(exc.message, data=exc.fields, http_status=exc.http_status)


def _may_know_employee(user, employee) -> bool:
    if user.pk == employee.pk:
        return True
    return has_perm(user, 'employees.view') and not _employee_out_of_branch_scope(user, employee)


def _raisable_employee(request, employee_id: str):
    """(employee, None) when the caller may raise a change for them, else (None, response)."""
    employee = _get_employee(employee_id) if employee_id.strip() else None
    if employee is None:
        return None, error(EMPLOYEE_NOT_FOUND, http_status=status.HTTP_404_NOT_FOUND)
    access = raise_access(request.user, employee)
    if access.is_allowed:
        return employee, None
    if _may_know_employee(request.user, employee):
        return None, error(access.refusal, http_status=status.HTTP_403_FORBIDDEN)
    return None, error(EMPLOYEE_NOT_FOUND, http_status=status.HTTP_404_NOT_FOUND)


class EmployeePositionChangeView(APIView):
    """Asked by the employee record to decide whether to show the Change Position button."""
    permission_classes = [IsAuthenticated]

    def get(self, request, employee_id: str):
        employee = _get_employee(employee_id)
        if employee is None or not (_may_know_employee(request.user, employee) or raise_access(request.user, employee).is_allowed):
            return error(EMPLOYEE_NOT_FOUND, http_status=status.HTTP_404_NOT_FOUND)
        return success('Position change state retrieved.', change_state(request.user, employee))


class PositionChangeFormView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, employee_id: str):
        employee, response = _raisable_employee(request, employee_id)
        return response or success('Position change form retrieved.', form_data(request.user, employee))


class PositionChangeOptionsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, employee_id: str):
        employee, response = _raisable_employee(request, employee_id)
        if response:
            return response
        try:
            as_of = parse_date(request.query_params.get('effective_date') or '') or timezone.localdate()
        except ValueError:
            return error('Enter the effective date as YYYY-MM-DD.')
        return success('Position change options retrieved.', form_options(employee, as_of))


class EmployeePositionHistoryView(APIView):
    """The profile's Position Change History. The employee sees the changes that were approved for them; rejected and cancelled
    proposals are shown only to the people who run the workflow."""
    permission_classes = [IsAuthenticated]

    def get(self, request, employee_id: str):
        employee = _get_employee(employee_id)
        if employee is None:
            return error(EMPLOYEE_NOT_FOUND, http_status=status.HTTP_404_NOT_FOUND)
        sees_everything = can_see_all_outcomes(request.user, employee)
        if not (sees_everything or _may_know_employee(request.user, employee)):
            return error(EMPLOYEE_NOT_FOUND, http_status=status.HTTP_404_NOT_FOUND)
        rows = PositionChangeHistory.objects.filter(employee=employee).select_related('request')
        if not sees_everything:
            approved = PositionChangeRequest.STATUS_APPROVED
            rows = rows.filter(final_status=approved, request__status=approved)
        page_obj, paginator = paginate(rows, request)
        return success('Position change history retrieved.', paginated_data(
            paginator, page_obj, PositionChangeHistorySerializer(page_obj.object_list, many=True).data))


class PositionChangeTeamView(APIView):
    """The people the caller may raise a change for: exactly those whose record offers them the Change Position button."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        page_obj, paginator = paginate(raisable_people(request.user, request.query_params.get('search', '')), request)
        return success('Your team retrieved.', paginated_data(paginator, page_obj, team_rows(request.user, list(page_obj.object_list))))


class PositionChangeListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        scope = request.query_params.get('scope', 'approvals')
        try:
            rows = filtered_requests(request.user, scope, request.query_params)
        except PositionChangeError as exc:
            return refused(exc)
        page_obj, paginator = paginate(rows, request)
        return success('Position change requests retrieved.', {
            **paginated_data(paginator, page_obj, [request_row(change) for change in page_obj.object_list]),
            'status_counts': status_counts(request.user, scope),
            'departments': list_departments(request.user, scope),
        })

    def post(self, request):
        employee, response = _raisable_employee(request, str(request.data.get('employee') or ''))
        if response:
            return response
        serializer = PositionChangeWriteSerializer(data=request.data)
        if not serializer.is_valid():
            return error(first_error(serializer.errors), data=serializer.errors)
        try:
            change = workflow.save_draft(request.user, employee, serializer.validated_data)
        except PositionChangeError as exc:
            return refused(exc)
        logger.info('Position change draft %s saved by %s', change.pk, request.user.pk)
        return success('Draft saved.', request_detail(change, request.user), http_status=status.HTTP_201_CREATED)


class PositionChangeDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        change = visible_requests(request.user).select_related('employee', 'requested_by', 'decided_by', 'new_position', 'new_reporting_manager').filter(pk=pk).first()
        if change is None:
            return error(REQUEST_NOT_FOUND, http_status=status.HTTP_404_NOT_FOUND)
        return success('Position change request retrieved.', request_detail(change, request.user))

    def patch(self, request, pk):
        serializer = PositionChangeWriteSerializer(data=request.data)
        if not serializer.is_valid():
            return error(first_error(serializer.errors), data=serializer.errors)
        try:
            change = workflow.update_draft(request.user, pk, serializer.validated_data)
        except PositionChangeError as exc:
            return refused(exc)
        return success('Draft saved.', request_detail(change, request.user))

    def delete(self, request, pk):
        try:
            workflow.discard_draft(request.user, pk)
        except PositionChangeError as exc:
            return refused(exc)
        return success('Draft discarded.')


class PositionChangeStepView(APIView):
    """One step of the workflow. A caller who may not even see the request is told that it does not exist."""
    permission_classes = [IsAuthenticated]
    message = ''

    def step(self, request, pk) -> PositionChangeRequest:
        raise NotImplementedError

    def post(self, request, pk):
        if not visible_requests(request.user).filter(pk=pk).exists():
            return error(REQUEST_NOT_FOUND, http_status=status.HTTP_404_NOT_FOUND)
        try:
            change = self.step(request, pk)
        except PositionChangeError as exc:
            return refused(exc)
        logger.info('Position change %s: %s by %s', pk, change.status, request.user.pk)
        change = PositionChangeRequest.objects.get(pk=change.pk)
        return success(self.message, request_detail(change, request.user))


class PositionChangeSubmitView(PositionChangeStepView):
    """Sends the request to HR. A superuser's request is approved by this step, so the position changes on its effective date."""
    message = 'Request submitted. HR has been notified.'

    def step(self, request, pk):
        change = workflow.submit(request.user, pk, get_client_ip(request))
        if change.status == PositionChangeRequest.STATUS_APPROVED:
            self.message = 'The position change is scheduled.' if change.is_scheduled else 'The position was changed.'
        return change


class PositionChangeApproveView(PositionChangeStepView):
    message = 'Request approved.'

    def step(self, request, pk):
        return workflow.approve(request.user, pk, str(request.data.get('note') or ''), get_client_ip(request))


class PositionChangeRejectView(PositionChangeStepView):
    message = 'Request rejected.'

    def step(self, request, pk):
        return workflow.reject(request.user, pk, str(request.data.get('reason') or ''), get_client_ip(request))


class PositionChangeCancelView(PositionChangeStepView):
    message = 'Request cancelled.'

    def step(self, request, pk):
        return workflow.cancel(request.user, pk, str(request.data.get('reason') or ''), get_client_ip(request))
