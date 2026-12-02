"""
HR view of an employee's extra face references (services_face_templates) - metadata only, never an embedding.

GET  /api/attendance/face-templates/?employee=<uuid>   list one employee's references (active and switched off)
POST /api/attendance/face-templates/<uuid>/deactivate/  switch one off, with a reason

Access: `facial_recognition.approve` AND the employee inside the caller's Face ID review scope
(services_face_approval.scope_q - assigned HR, else same-branch approvers, superuser everything; never your own).
Anything outside that scope answers 404, indistinguishable from a reference that does not exist.
"""
from __future__ import annotations

import uuid

from rest_framework import serializers, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from core.pagination import paginate, paginated_data
from core.permissions import has_perm
from core.responses import error, first_error, success

from apps.attendance.models import FaceTemplate
from apps.attendance.services_face_approval import APPROVE_PERMISSION, scope_q
from apps.attendance.services_face_templates import deactivate_template

_NOT_FOUND = 'Face reference not found.'


class FaceTemplateReadSerializer(serializers.ModelSerializer):
    deactivated_by_name = serializers.SerializerMethodField()

    class Meta:
        model = FaceTemplate
        fields = [
            'id', 'source', 'model_version', 'anchor_distance', 'is_active', 'created_at', 'last_matched_at',
            'deactivated_at', 'deactivated_by_name', 'deactivation_reason',
        ]

    def get_deactivated_by_name(self, obj: FaceTemplate) -> str:
        return (obj.deactivated_by.full_name or '') if obj.deactivated_by_id else ''


class FaceTemplateDeactivateSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=200, min_length=3)


def _visible_templates(user):
    return FaceTemplate.objects.filter(scope_q(user)).select_related('deactivated_by')


class FaceTemplateListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request: Request) -> Response:
        if not has_perm(request.user, APPROVE_PERMISSION):
            return error('You do not have permission to view face references.', http_status=status.HTTP_403_FORBIDDEN)
        try:
            employee_id = uuid.UUID(request.query_params.get('employee', ''))
        except ValueError:
            return error('Choose an employee.', http_status=status.HTTP_400_BAD_REQUEST)
        queryset = _visible_templates(request.user).filter(employee_id=employee_id).order_by('-created_at')
        page_obj, paginator = paginate(queryset, request)
        rows = FaceTemplateReadSerializer(page_obj.object_list, many=True).data
        return success('Face references.', data=paginated_data(paginator, page_obj, rows))


class FaceTemplateDeactivateView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request: Request, pk) -> Response:
        if not has_perm(request.user, APPROVE_PERMISSION):
            return error('You do not have permission to change face references.', http_status=status.HTTP_403_FORBIDDEN)
        serializer = FaceTemplateDeactivateSerializer(data=request.data)
        if not serializer.is_valid():
            return error(first_error(serializer.errors), http_status=status.HTTP_422_UNPROCESSABLE_ENTITY)
        template = _visible_templates(request.user).filter(pk=pk).select_related('employee').first()
        if template is None:
            return error(_NOT_FOUND, http_status=status.HTTP_404_NOT_FOUND)
        if not template.is_active:
            return error('This face reference is already switched off.', http_status=status.HTTP_409_CONFLICT)
        deactivate_template(template, request.user, serializer.validated_data['reason'])
        return success('Face reference switched off.', data=FaceTemplateReadSerializer(template).data)
