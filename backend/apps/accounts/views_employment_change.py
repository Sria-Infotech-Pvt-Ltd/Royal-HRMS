"""
Authorised changes of an employee's protected details, after onboarding.

POST  /employees/<id>/name-correction/                      {first_name, middle_name, last_name, reason}
POST  /employees/<id>/employment-changes/                   {change: employment_type | org_assignment, employee_type | branch, work_location,
                                                            reason, reason_note, effective_date}
POST  /employees/<id>/employment-changes/<uuid>/cancel/     a change that has not taken effect yet
GET / PUT  /employees/notice-rule/                          the company's notice period, during probation and after confirmation
"""
from __future__ import annotations

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from apps.accounts.models import EmploymentAction, EmploymentTermsSettings, User
from apps.accounts.services_employment_change import ChangeRefused, cancel_change, make_change
from apps.accounts.services_name_correction import NameCorrectionRefused, correct_name, may_correct_name
from apps.accounts.services_notice_period import NoticeRule, company_rule, rule_problems, save_company_rule
from apps.accounts.throttles import EmploymentChangeRateThrottle
from apps.accounts.views.shared import _employee_dict, _employee_out_of_scope_strict, _get_employee
from core.optional_tables import WAITING_FOR_DATABASE, has_table
from core.permissions import has_perm
from core.responses import error, get_client_ip, success

_DENIED = 'You do not have permission to perform this action.'


def _employee_for(request, employee_id: str) -> User | None:
    """The employee, when this person may edit records and the employee is in their scope."""
    employee = _get_employee(employee_id)
    return None if employee is None or _employee_out_of_scope_strict(request.user, employee) else employee


class _ProtectedDetailView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [EmploymentChangeRateThrottle]

    def post(self, request, employee_id: str, **kwargs):
        if not has_perm(request.user, 'employees.edit') and not has_perm(request.user, 'settings.edit'):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        employee = _employee_for(request, employee_id)
        if employee is None:
            return error('Employee not found.', http_status=status.HTTP_404_NOT_FOUND)
        return self.change(request, employee, **kwargs)


class EmployeeNameCorrectionView(_ProtectedDetailView):
    def change(self, request, employee: User):
        if not may_correct_name(request.user, employee):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        try:
            correct_name(request.user, employee, request.data, get_client_ip(request))
        except NameCorrectionRefused as exc:
            return error(exc.message, data=exc.errors)
        return success('Name corrected.', data=_employee_dict(_get_employee(employee.employee_id)))


class EmploymentChangeView(_ProtectedDetailView):
    def change(self, request, employee: User):
        try:
            action = make_change(request.user, employee, str(request.data.get('change') or ''), request.data)
        except ChangeRefused as exc:
            return error(exc.message, data={exc.field: exc.message} if exc.field else None, http_status=exc.http_status)
        is_applied = action.status == EmploymentAction.STATUS_APPLIED
        message = 'Change applied.' if is_applied else f'Scheduled. The change takes effect on {action.effective_date:%d %b %Y}.'
        return success(message, data={'is_applied': is_applied, 'effective_date': action.effective_date.isoformat()}, http_status=status.HTTP_201_CREATED)


class EmploymentChangeCancelView(_ProtectedDetailView):
    def change(self, request, employee: User, change_id):
        try:
            cancel_change(request.user, employee, change_id)
        except ChangeRefused as exc:
            return error(exc.message, http_status=exc.http_status)
        return success('Scheduled change cancelled.')


def _rule_data(rule: NoticeRule) -> dict:
    is_ready = has_table(EmploymentTermsSettings)
    return {
        'probation_notice_days': rule.probation_days, 'confirmed_notice_days': rule.confirmed_days,
        'is_ready': is_ready, 'waiting_message': '' if is_ready else WAITING_FOR_DATABASE,
    }


class NoticeRuleView(APIView):
    """Read by everybody who hires or edits employees, changed by an administrator."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not any(has_perm(request.user, codename) for codename in ('settings.edit', 'settings.view', 'employees.view', 'employees.create')):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        return success('Notice rule retrieved.', data=_rule_data(company_rule()))

    def put(self, request):
        if not has_perm(request.user, 'settings.edit'):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        if not has_table(EmploymentTermsSettings):
            return error(WAITING_FOR_DATABASE, http_status=status.HTTP_409_CONFLICT)
        problems = rule_problems(request.data)
        if problems:
            return error(next(iter(problems.values())), data=problems)
        return success('Notice rule saved.', data=_rule_data(save_company_rule(request.user, request.data, get_client_ip(request))))
