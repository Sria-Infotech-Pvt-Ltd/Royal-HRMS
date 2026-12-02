"""
GET /api/attendance/face-anomalies/?days=7

Employees whose recent punches need a look (services_face_anomalies): repeated refusals, lockouts, borderline face
results, a new device, an impossible location jump. Needs `facial_recognition.approve`; scoped like Face ID reviews.
"""
from __future__ import annotations

from django.contrib.auth import get_user_model
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from core.pagination import paginate, paginated_data
from core.permissions import has_perm
from core.responses import error, success

from apps.attendance.services_face_anomalies import face_anomalies
from apps.attendance.services_face_approval import APPROVE_PERMISSION


class FaceAnomalyListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request: Request) -> Response:
        if not has_perm(request.user, APPROVE_PERMISSION):
            return error('You do not have permission to review punch patterns.', http_status=status.HTTP_403_FORBIDDEN)
        try:
            days = int(request.query_params.get('days', 7))
        except ValueError:
            days = 7
        rows = face_anomalies(request.user, days)
        page_obj, paginator = paginate(rows, request)
        people = {
            person.pk: person for person in get_user_model().objects.filter(pk__in=[row['employee'] for row in page_obj.object_list])
        }
        results = []
        for row in page_obj.object_list:
            person = people.get(row['employee'])
            results.append({
                'employee_uuid': str(row['employee']),
                'employee_id': getattr(person, 'employee_id', '') or '',
                'employee_name': getattr(person, 'full_name', '') or '',
                'branch': getattr(person, 'branch', '') or '',
                'flags': row['flags'],
            })
        return success('Punch patterns to review.', data=paginated_data(paginator, page_obj, results))
