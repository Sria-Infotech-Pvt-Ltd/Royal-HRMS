"""Primary and secondary skills on an employee record (Employment & Assignment → Skills & Expertise).

GET /employees/<uuid:pk>/skills/   the employee themself, or employees.view inside the viewer's scope; with `role`, what the position
                                   they hold needs, which of it is missing and what to learn next (services_position_skills)
PUT /employees/<uuid:pk>/skills/   {primary_skills: [...], secondary_skills: [...]}: the employee themself (no approval), or
                                   employees.edit inside scope; replaces both lists (services_employee_skills), audit-logged
                                   with before and after
GET /skills/suggestions/?q=        names to offer, also with nothing typed yet (services_skill_suggestions): built-in names and the
                                   skill master for everyone, plus names already in use on employee records for people who may
                                   create or edit those records. `role` (a job title) and `having` (repeated: the skills already
                                   chosen) put the fitting ones first; both are only compared with the built-in list
"""
from __future__ import annotations

from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from core.permissions import has_perm
from core.responses import error, get_client_ip, success

from apps.accounts.models import User
from apps.accounts.services_employee_skills import SkillValidationError, replace_skills, skill_lists
from apps.accounts.services_position_skills import skill_needs
from apps.accounts.services_skill_suggestions import suggestions
from apps.accounts.views.shared import _employee_out_of_branch_scope


class EmployeeSkillsView(APIView):
    permission_classes = [IsAuthenticated]

    def _employee(self, request, pk, *, for_edit: bool):
        is_self = str(request.user.pk) == str(pk)
        if for_edit:
            if not is_self and not has_perm(request.user, 'employees.edit'):
                return None, error('You do not have permission to edit employee skills.', http_status=403)
        elif not is_self and not has_perm(request.user, 'employees.view'):
            return None, error('You do not have permission to perform this action.', http_status=403)
        employee = User.objects.filter(pk=pk).first()
        if employee is None or (not is_self and _employee_out_of_branch_scope(request.user, employee)):
            return None, error('Employee not found.', http_status=404)
        return employee, None

    def get(self, request, pk):
        employee, refusal = self._employee(request, pk, for_edit=False)
        if refusal is not None:
            return refusal
        data = skill_lists(employee)
        data['can_edit'] = employee.pk == request.user.pk or (
            has_perm(request.user, 'employees.edit') and not _employee_out_of_branch_scope(request.user, employee)
        )
        data['role'] = skill_needs(employee, data['primary_skills'], data['secondary_skills'])
        return success('Skills retrieved.', data=data)

    def put(self, request, pk):
        employee, refusal = self._employee(request, pk, for_edit=True)
        if refusal is not None:
            return refusal
        try:
            saved = replace_skills(
                employee, request.data.get('primary_skills'), request.data.get('secondary_skills'),
                actor=request.user, ip_address=get_client_ip(request),
            )
        except SkillValidationError as exc:
            return error(exc.message, data={exc.field: [exc.message]})
        return success('Skills saved.', data=saved)


class SkillSuggestionsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        can_see_used_names = has_perm(request.user, 'employees.edit') or has_perm(request.user, 'employees.create')
        params = request.query_params
        names = suggestions(params.get('q', ''), is_including_used=can_see_used_names, role=params.get('role', ''), having=params.getlist('having'))
        return success('Skill suggestions retrieved.', data={'results': names})
