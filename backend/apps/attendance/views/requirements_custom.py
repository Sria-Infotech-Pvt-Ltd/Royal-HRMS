"""
Requirements HR creates (the employee confirms a statement). All under /api/attendance/.

POST   requirements/custom/                create (attendance_requirement.manage or settings.edit); starts OFF: set its mode on the settings screen
GET    requirements/custom/options/        the branches, org units and designations HR can narrow by
GET    requirements/custom/employees/      ?search= the people HR can name (within their own scope)
PATCH  requirements/custom/<uuid>/         edit name, statement and who it applies to (a new statement clears the confirmations)
DELETE requirements/custom/<uuid>/         archive (switches it off, keeps the history)
POST   requirements/<key>/confirm/         any signed-in person: confirm a custom requirement on their own checklist
"""
from __future__ import annotations

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from core.responses import error, first_error, success

from apps.attendance import services_requirements_admin as admin_service
from apps.attendance import services_requirements_custom as custom_service
from apps.attendance.models import AttendanceCustomRequirement
from apps.attendance.serializers_requirements import CustomRequirementSerializer
from apps.attendance.views.requirements_permissions import CanManageRequirements


def _saved(row) -> dict:
    return {'key': row.key, 'id': str(row.pk), 'label': row.label, **custom_service.details(row)}


class CustomRequirementListCreateView(APIView):
    permission_classes = [CanManageRequirements]

    def post(self, request):
        serializer = CustomRequirementSerializer(data=request.data)
        if not serializer.is_valid():
            return error(first_error(serializer.errors), http_status=status.HTTP_400_BAD_REQUEST)
        data = serializer.validated_data
        try:
            row = custom_service.create_custom(request, data['label'], data['statement'], data['scope'])
        except custom_service.CustomRequirementError as exc:
            return error(str(exc), http_status=status.HTTP_400_BAD_REQUEST)
        return success('Requirement created. It is switched off until you choose Warn or Block.', _saved(row), http_status=status.HTTP_201_CREATED)


class CustomRequirementOptionsView(APIView):
    permission_classes = [CanManageRequirements]

    def get(self, request):
        return success('Options.', custom_service.options())


class CustomRequirementEmployeesView(APIView):
    """GET requirements/custom/employees/?search=  the people HR may pick, limited to the caller's own scope (name, code only)."""
    permission_classes = [CanManageRequirements]

    def get(self, request):
        people = custom_service.search_employees(admin_service.scoped_employees(request.user), request.query_params.get('search', ''))
        return success('Employees.', people)


class CustomRequirementDetailView(APIView):
    permission_classes = [CanManageRequirements]

    def _row(self, pk):
        return AttendanceCustomRequirement.objects.filter(pk=pk, is_archived=False).first()

    def patch(self, request, pk):
        row = self._row(pk)
        if row is None:
            return error('Requirement not found.', http_status=status.HTTP_404_NOT_FOUND)
        serializer = CustomRequirementSerializer(data=request.data)
        if not serializer.is_valid():
            return error(first_error(serializer.errors), http_status=status.HTTP_400_BAD_REQUEST)
        data = serializer.validated_data
        try:
            row = custom_service.update_custom(request, row, data['label'], data['statement'], data['scope'])
        except custom_service.CustomRequirementError as exc:
            return error(str(exc), http_status=status.HTTP_400_BAD_REQUEST)
        return success('Requirement saved.', _saved(row))

    def delete(self, request, pk):
        row = self._row(pk)
        if row is None:
            return error('Requirement not found.', http_status=status.HTTP_404_NOT_FOUND)
        try:
            custom_service.archive_custom(request, row)
        except custom_service.CustomRequirementError as exc:
            return error(str(exc), http_status=status.HTTP_400_BAD_REQUEST)
        return success('Requirement archived.', admin_service.settings_view(request.user))


class RequirementConfirmView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, key):
        try:
            custom_service.confirm(request, key)
        except custom_service.CustomRequirementError as exc:
            return error(str(exc), http_status=status.HTTP_400_BAD_REQUEST)
        return success('Thank you, your confirmation is recorded.', {})
