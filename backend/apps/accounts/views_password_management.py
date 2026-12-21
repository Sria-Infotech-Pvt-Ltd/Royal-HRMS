"""
Organization > Admin Changed Employee Passwords: only the employees whose password an administrator has changed, each with the
latest change (read only; the change itself is Change Password, views_admin_change_password).

GET /password-management/                          one row per employee, latest change first, paginated (20 a page). Filters,
                                                   combined: ?search= (name or employee ID), ?branch=, ?department= and
                                                   ?employee_type=. Also the choices for the last three.
GET /password-management/employees/<uuid>/history/ every change of one employee's password, paginated

The same people may open both as may use Change Password: Employees "reset password" AND "edit"
(services_account_access.can_manage_accounts; one permission is reused on purpose, because each new permission codename
grows the sign-in cookie, already close to the browser's 4 KB limit). Rows are limited to the employees the viewer may act on
(services_password_history.manageable_employees). No response here ever carries a password.
"""
from __future__ import annotations

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from core.pagination import paginate, paginated_data
from core.responses import error, success

from apps.accounts.employment_types import VALID_EMPLOYMENT_TYPES
from apps.accounts.serializers_password_history import EmployeePasswordRowSerializer, PasswordHistoryRowSerializer
from apps.accounts.services_account_access import can_manage_accounts
from apps.accounts.services_password_history import (
    changed_by_admin, changes_of, department_names, manageable_employees, search_employees, with_current_department,
    with_latest_change,
)
from apps.accounts.views.employees_list import _apply_employee_type_filter, _branch_filter_q, _directory_branch_names

NO_ACCESS = 'You do not have permission to view employee passwords.'


def _refusal(request: Request) -> Response | None:
    if can_manage_accounts(request.user):
        return None
    return error(NO_ACCESS, http_status=status.HTTP_403_FORBIDDEN)


class EmployeePasswordListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request: Request) -> Response:
        refusal = _refusal(request)
        if refusal is not None:
            return refusal
        manageable = with_current_department(manageable_employees(request.user))
        employees = _apply_employee_type_filter(request, changed_by_admin(manageable))
        if isinstance(employees, str):
            return error(employees)
        employees = search_employees(employees, request.query_params.get('search', ''))
        branch = request.query_params.get('branch', '').strip()
        if branch:
            employees = employees.filter(_branch_filter_q(branch))
        department = request.query_params.get('department', '').strip()
        if department:
            employees = employees.filter(current_department=department)
        page_obj, paginator = paginate(with_latest_change(employees), request)
        rows = EmployeePasswordRowSerializer(page_obj.object_list, many=True, context={'request': request}).data
        data = paginated_data(paginator, page_obj, rows)
        # The choices are the company codes and departments in use and the configured employment types, as in the Employee
        # Directory, so they stay the same whichever filters are on.
        data['branches'] = _directory_branch_names(manageable, include_all_active=False)
        data['departments'] = department_names(manageable)
        data['employee_types'] = VALID_EMPLOYMENT_TYPES
        return success('Employee passwords retrieved.', data=data)


class EmployeePasswordHistoryView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request: Request, pk) -> Response:
        refusal = _refusal(request)
        if refusal is not None:
            return refusal
        employee = changed_by_admin(manageable_employees(request.user)).filter(pk=pk).first()
        if employee is None:
            return error('Employee not found.', http_status=status.HTTP_404_NOT_FOUND)
        changes = changes_of(employee)
        page_obj, paginator = paginate(changes, request)
        context = {'latest_id': changes.values_list('pk', flat=True).first()}
        rows = PasswordHistoryRowSerializer(page_obj.object_list, many=True, context=context).data
        return success('Password change history retrieved.', data=paginated_data(paginator, page_obj, rows))
