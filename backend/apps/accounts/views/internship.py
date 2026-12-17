"""Internships: set the period, convert an intern to an employee, end an internship, and the list of interns HR must decide on.

Same permission and branch scope as the Confirmation action (employees.confirm). Nothing here runs by itself: the list is only a warning.
"""
from datetime import datetime

from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from apps.accounts.models import AuditLog
from apps.accounts.services_internship import (
    InternshipError, LetterResult, convert_to_employee, end_internship, internship_end_date, internship_status,
    interns_needing_attention, set_internship_period,
)
from apps.accounts.views.shared import _employee_dict, _employee_out_of_branch_scope, _get_employee
from core.pagination import paginate, paginated_data
from core.permissions import has_perm
from core.responses import error, get_client_ip, success

PERMISSION = 'employees.confirm'


def _letters(results: list[LetterResult]) -> list[dict]:
    return [{'template': result.template, 'is_sent': result.is_sent, 'error': result.error} for result in results]


def _message(base: str, results: list[LetterResult]) -> str:
    failed = [result.template for result in results if not result.is_sent]
    return base if not failed else f'{base} But some letters could not be sent ({len(failed)}); see Email Logs and try again.'


def _effective_date(request):
    raw = str(request.data.get('effective_date') or '').strip()
    if not raw:
        return timezone.localdate(), None
    try:
        return datetime.strptime(raw, '%Y-%m-%d').date(), None
    except ValueError:
        return None, error('effective_date must be in YYYY-MM-DD format.')


class _InternshipActionView(APIView):
    permission_classes = [IsAuthenticated]
    audit_action = ''

    def _target(self, request, employee_id: str):
        if not has_perm(request.user, PERMISSION):
            return None, error('You do not have permission to perform this action.', http_status=status.HTTP_403_FORBIDDEN)
        employee = _get_employee(employee_id)
        if employee is None or _employee_out_of_branch_scope(request.user, employee):
            return None, error('Employee not found.', http_status=status.HTTP_404_NOT_FOUND)
        return employee, None

    def _audit(self, request, employee, changes: dict) -> None:
        AuditLog.objects.create(
            user=request.user, action=self.audit_action, module='employees', object_id=str(employee.id),
            changes={'employee_id': employee.employee_id, 'full_name': employee.full_name, **changes},
            branch=employee.branch, ip_address=get_client_ip(request),
        )


class InternshipPeriodView(_InternshipActionView):
    """POST /employees/<id>/internship/period/ {months, send_letter?} - HR sets how long this intern's internship runs."""
    audit_action = 'internship_period_set'

    def post(self, request, employee_id: str):
        employee, failure = self._target(request, employee_id)
        if failure:
            return failure
        try:
            months = int(request.data.get('months'))
        except (TypeError, ValueError):
            return error('months must be a whole number.')
        send_letter = request.data.get('send_letter', True) not in (False, 'false', '0', 0)
        try:
            with transaction.atomic():
                results = set_internship_period(employee, months, request.user, send_letter)
                self._audit(request, employee, {'period_months': months})
        except InternshipError as exc:
            return error(str(exc))
        return success(_message('Internship period saved.', results), data={**_employee_dict(employee), 'letters': _letters(results)})


class InternshipConvertView(_InternshipActionView):
    """POST /employees/<id>/internship/convert/ {effective_date?} - makes the intern an employee; emails the offer and completion letters."""
    audit_action = 'internship_converted'

    def post(self, request, employee_id: str):
        employee, failure = self._target(request, employee_id)
        if failure:
            return failure
        effective_date, bad_date = _effective_date(request)
        if bad_date:
            return bad_date
        try:
            with transaction.atomic():
                results = convert_to_employee(employee, effective_date, request.user)
                self._audit(request, employee, {'effective_date': effective_date.isoformat(), 'letters': _letters(results)})
        except InternshipError as exc:
            return error(str(exc))
        return success(_message('Converted to employee.', results), data={**_employee_dict(employee), 'letters': _letters(results)})


class InternshipEndView(_InternshipActionView):
    """POST /employees/<id>/internship/end/ {effective_date?} - ends the internship; emails the completion and termination letters."""
    audit_action = 'internship_ended'

    def post(self, request, employee_id: str):
        employee, failure = self._target(request, employee_id)
        if failure:
            return failure
        effective_date, bad_date = _effective_date(request)
        if bad_date:
            return bad_date
        try:
            with transaction.atomic():
                results = end_internship(employee, effective_date, request.user)
                self._audit(request, employee, {'effective_date': effective_date.isoformat(), 'letters': _letters(results)})
        except InternshipError as exc:
            return error(str(exc))
        return success(_message('Internship ended.', results), data={**_employee_dict(employee), 'letters': _letters(results)})


class InternshipAttentionListView(APIView):
    """GET /employees/internships/attention/ - interns whose internship is overdue or ending soon with no decision yet (a warning list)."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not has_perm(request.user, PERMISSION):
            return error('You do not have permission to perform this action.', http_status=status.HTTP_403_FORBIDDEN)
        interns = [user for user in interns_needing_attention() if not _employee_out_of_branch_scope(request.user, user)]
        page_obj, paginator = paginate(interns, request)
        rows = [{
            'id': str(user.id), 'employee_id': user.employee_id, 'full_name': user.full_name,
            'status': internship_status(user), 'end_date': internship_end_date(user).isoformat(),
        } for user in page_obj]
        return success('Interns needing a decision.', data=paginated_data(paginator, page_obj, rows))
