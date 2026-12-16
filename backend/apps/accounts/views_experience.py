"""Previous-experience records API (EmployeeExperience).

GET/PUT /api/onboarding/experiences/              — the candidate's own records
                                                    while onboarding is open.
GET     /api/employees/me/experiences/             — the signed-in employee's own.
GET/PUT /api/employees/<employee_id>/experiences/  — HR: GET needs employees.view,
                                                    PUT needs employees.edit; both
                                                    within the same employee scope as
                                                    Employee Details.
PUT bodies are {"experiences": [{employer, designation, from_date, to_date,
leaving_reason}, ...]} and replace the whole list (order = list order).
"""
from __future__ import annotations

import logging

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from apps.accounts import experience
from apps.accounts.models import AuditLog, User
from core.permissions import has_perm
from core.responses import error, get_client_ip, success

logger = logging.getLogger(__name__)

_DENIED = 'You do not have permission to perform this action.'


def _parse_body(request):
    body = request.data
    if not isinstance(body, dict) or set(body) - {'experiences'} or 'experiences' not in body:
        return None, 'Send {"experiences": [...]}.'
    clean, errors = experience.validate(body['experiences'])
    if errors:
        return None, ' '.join(errors)
    return clean, ''


class OnboardingExperienceView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return success('Experience records retrieved.', data={'experiences': experience.list_records(request.user)})

    def put(self, request):
        from apps.accounts.views import _onboarding_locked_error
        if request.user.onboarding_status == User.ONBOARDING_COMPLETE:
            return error('Onboarding is already complete and cannot be modified.',
                         http_status=status.HTTP_403_FORBIDDEN)
        locked = _onboarding_locked_error(request.user)
        if locked:
            return locked
        clean, problem = _parse_body(request)
        if problem:
            return error(problem, http_status=status.HTTP_422_UNPROCESSABLE_ENTITY)
        records = experience.replace_records(request.user, clean)
        if request.user.onboarding_status == User.ONBOARDING_PENDING:
            User.objects.filter(pk=request.user.pk).update(onboarding_status=User.ONBOARDING_DRAFT)
        return success('Experience saved.', data={'experiences': records})


class MyExperienceView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return success('Experience records retrieved.', data={'experiences': experience.list_records(request.user)})


class EmployeeExperienceView(APIView):
    permission_classes = [IsAuthenticated]

    @staticmethod
    def _employee(request, employee_id):
        from apps.accounts.views import _employee_out_of_branch_scope, _get_employee
        employee = _get_employee(employee_id)
        if employee is None or _employee_out_of_branch_scope(request.user, employee):
            return None
        return employee

    def get(self, request, employee_id: str):
        if not has_perm(request.user, 'employees.view'):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        employee = self._employee(request, employee_id)
        if employee is None:
            return error('Employee not found.', http_status=status.HTTP_404_NOT_FOUND)
        return success('Experience records retrieved.', data={'experiences': experience.list_records(employee)})

    def put(self, request, employee_id: str):
        if not has_perm(request.user, 'employees.edit'):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        employee = self._employee(request, employee_id)
        if employee is None:
            return error('Employee not found.', http_status=status.HTTP_404_NOT_FOUND)
        clean, problem = _parse_body(request)
        if problem:
            return error(problem, http_status=status.HTTP_422_UNPROCESSABLE_ENTITY)
        before = len(experience.list_records(employee))
        records = experience.replace_records(employee, clean)
        AuditLog.objects.create(
            user=request.user, action='employee_experience_updated', module='employees',
            object_id=str(employee.pk),
            changes={'records_before': before, 'records_after': len(records)},
            ip_address=get_client_ip(request) or None, branch=employee.branch or '',
        )
        return success('Experience saved.', data={'experiences': records})
