"""
The skills a position needs (organisation chart).

GET /org-structure/positions/<uuid>/skills/   org_chart.view
PUT /org-structure/positions/<uuid>/skills/   {skills: [{skill_name, importance, responsibility}]}: org_structure.edit; replaces the list
"""
from __future__ import annotations

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from apps.accounts.models import Position
from apps.accounts.serializers_position_skills import PositionSkillListSerializer
from apps.accounts.services_position_skills import needed_skills, readiness, replace_needed_skills
from core.permissions import has_perm
from core.responses import error, first_error, get_client_ip, success


class PositionSkillsView(APIView):
    permission_classes = [IsAuthenticated]

    def _position(self, request, pk, permission: str):
        if not has_perm(request.user, permission):
            return None, error('You do not have permission to perform this action.', http_status=status.HTTP_403_FORBIDDEN)
        position = Position.objects.filter(pk=pk).first()
        if position is None:
            return None, error('Position not found.', http_status=status.HTTP_404_NOT_FOUND)
        return position, None

    def get(self, request, pk):
        position, refusal = self._position(request, pk, 'org_chart.view')
        if refusal is not None:
            return refusal
        return success('Skills of the position retrieved.', {**readiness(), 'skills': needed_skills(position)})

    def put(self, request, pk):
        position, refusal = self._position(request, pk, 'org_structure.edit')
        if refusal is not None:
            return refusal
        state = readiness()
        if not state['is_ready']:
            return error(state['waiting_message'], http_status=status.HTTP_409_CONFLICT)
        serializer = PositionSkillListSerializer(data=request.data)
        if not serializer.is_valid():
            return error(first_error(serializer.errors), data=serializer.errors)
        saved = replace_needed_skills(position, serializer.validated_data['skills'], request.user, get_client_ip(request))
        return success('Skills of the position saved.', {**state, 'skills': saved})
