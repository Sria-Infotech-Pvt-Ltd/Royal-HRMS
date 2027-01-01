"""
"Requirements before marking attendance" endpoints (all under /api/attendance/).

GET  requirements/my/                  any signed-in person: their own checklist
GET  requirements/settings/            requirement view permission: every requirement with its mode, dates and counts, plus `notGated`
                                       (what is deliberately NOT blocked: biometric device punches, Smart Geo, HR corrections)
PUT  requirements/settings/            requirement manage/waive permission: save modes / dates (audited)
GET  requirements/report/              requirement view permission: who is missing what (paginated, scoped to the caller's branch / team)
GET  requirements/waivers/             requirement view permission: the waiver register (?status=active|all, paginated, scoped like the report)
POST requirements/waivers/             requirement manage/waive permission: excuse one person from one requirement (reason 3-300, expiry required,
                                       at most 180 days; never for yourself; one live waiver per person and requirement)
POST requirements/waivers/<uuid>/revoke/  requirement manage/waive permission: revoke with a reason (audited with the original reason)
DELETE requirements/waivers/<uuid>/    requirement manage/waive permission: revoke (optional reason; kept for older callers)
GET  requirements/blocked-attempts/    requirement view permission: punches refused because of a requirement (paginated)
"""
from __future__ import annotations

import logging

from django.contrib.auth import get_user_model
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from core.pagination import paginate, paginated_data
from core.person_photos import photo_urls_for
from core.responses import error, first_error, success

from apps.attendance import services_requirements as requirements
from apps.attendance.views.requirements_permissions import CanManageRequirements, CanWaiveRequirements
from apps.attendance import services_requirements_admin as admin_service
from apps.attendance.models import AttendanceRequirementWaiver
from apps.attendance.services_requirements_registry import label_for
from apps.attendance.serializers_requirements import (
    BlockedAttemptSerializer,
    RequirementSettingsWriteSerializer,
    WaiverCreateSerializer,
    WaiverRevokeSerializer,
    WaiverSerializer,
)

logger = logging.getLogger(__name__)
User = get_user_model()


class MyRequirementsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return success('Your checklist.', requirements.my_checklist(request.user))


class RequirementSettingsView(APIView):
    permission_classes = [CanManageRequirements]

    def get(self, request):
        return success('Requirement settings.', admin_service.settings_view(request.user))

    def put(self, request):
        serializer = RequirementSettingsWriteSerializer(data=request.data)
        if not serializer.is_valid():
            return error(first_error(serializer.errors), http_status=status.HTTP_400_BAD_REQUEST)
        try:
            data = admin_service.update_settings(request, serializer.validated_data['items'])
        except admin_service.RequirementError as exc:
            return error(str(exc), http_status=status.HTTP_400_BAD_REQUEST)
        return success('Requirement settings saved.', data)


class RequirementReportView(APIView):
    permission_classes = [CanManageRequirements]

    def get(self, request):
        search = request.query_params.get('search', '').strip()[:100]
        key = request.query_params.get('key', '').strip()
        rows = admin_service.report_rows(request.user, search, key)
        page_obj, paginator = paginate(rows, request)
        photos = photo_urls_for([row[0].pk for row in page_obj.object_list], request)
        results = [
            {
                'employeeId': str(user.pk), 'employeeCode': user.employee_id, 'fullName': user.full_name,
                'profilePhotoUrl': photos.get(user.pk), 'missing': missing, 'waived': waived,
                'waivers': [{'key': key, 'waiverId': str(excused[key])} for key in waived],
            }
            for user, missing, waived, excused in page_obj.object_list
        ]
        data = paginated_data(paginator, page_obj, results)
        data.update(_links(request, page_obj))
        return success('Report ready.', data)


def _links(request, page_obj) -> dict:
    return {
        'next': _page_link(request, page_obj.next_page_number() if page_obj.has_next() else None),
        'previous': _page_link(request, page_obj.previous_page_number() if page_obj.has_previous() else None),
    }


def _page_link(request, page_number):
    if page_number is None:
        return None
    query = request.query_params.copy()
    query['page'] = str(page_number)
    return f'{request.build_absolute_uri(request.path)}?{query.urlencode()}'


class RequirementWaiverListCreateView(APIView):
    """GET: the waiver register (scoped like the report). POST: waive one person for one requirement.
    Writes are company-wide and need settings.edit (HasSettingsPermission): no branch fallback on purpose."""

    permission_classes = [CanWaiveRequirements]

    def get(self, request):
        status_filter = 'all' if request.query_params.get('status', 'active') == 'all' else 'active'
        page_obj, paginator = paginate(admin_service.waiver_register(request.user, status_filter), request)
        results = [_register_row(waiver) for waiver in page_obj.object_list]
        data = paginated_data(paginator, page_obj, results)
        data.update(_links(request, page_obj))
        return success('Waivers.', data)

    def post(self, request):
        serializer = WaiverCreateSerializer(data=request.data)
        if not serializer.is_valid():
            return error(first_error(serializer.errors), http_status=status.HTTP_400_BAD_REQUEST)
        data = serializer.validated_data
        employee = User.objects.filter(pk=data['employeeId'], is_active=True, login_disabled=False).first()
        if employee is None:
            return error('Employee not found.', http_status=status.HTTP_404_NOT_FOUND)
        try:
            waiver = admin_service.create_waiver(request, employee, data['key'], data['reason'], data['expiresOn'])
        except admin_service.RequirementError as exc:
            return error(str(exc), http_status=status.HTTP_400_BAD_REQUEST)
        return success('Requirement waived.', WaiverSerializer(waiver).data, http_status=status.HTTP_201_CREATED)


def _register_row(waiver) -> dict:
    return {
        'id': str(waiver.pk), 'employeeCode': waiver.employee.employee_id, 'fullName': waiver.employee.full_name,
        'key': waiver.key, 'label': label_for(waiver.key), 'reason': waiver.reason,
        'waivedBy': waiver.waived_by.full_name if waiver.waived_by_id else '',
        'createdAt': waiver.created_at, 'expiresOn': waiver.expires_on.isoformat() if waiver.expires_on else None,
        'revokedAt': waiver.revoked_at, 'revokedBy': waiver.revoked_by.full_name if waiver.revoked_by_id else '',
        'revokeReason': waiver.revoke_reason,
    }


class RequirementWaiverDetailView(APIView):
    """DELETE: revoke (optional ?reason= or body reason). Company-wide, settings.edit only."""

    permission_classes = [CanWaiveRequirements]

    def delete(self, request, pk):
        body_reason = request.data.get('reason') if hasattr(request.data, 'get') else None
        return _revoke(request, pk, body_reason or request.query_params.get('reason'))


class RequirementWaiverRevokeView(APIView):
    """POST waivers/<uuid>/revoke/ {"reason"}: revoke with a reason (3-300 characters)."""

    permission_classes = [CanWaiveRequirements]

    def post(self, request, pk):
        serializer = WaiverRevokeSerializer(data=request.data)
        if not serializer.is_valid() or 'reason' not in serializer.validated_data:
            return error('Please give a reason of 3 to 300 characters.', http_status=status.HTTP_400_BAD_REQUEST)
        return _revoke(request, pk, serializer.validated_data['reason'])


def _revoke(request, pk, reason):
    waiver = AttendanceRequirementWaiver.objects.filter(pk=pk, revoked_at__isnull=True).select_related('employee').first()
    if waiver is None:
        return error('Waiver not found.', http_status=status.HTTP_404_NOT_FOUND)
    try:
        admin_service.revoke_waiver(request, waiver, reason)
    except admin_service.RequirementError as exc:
        return error(str(exc), http_status=status.HTTP_400_BAD_REQUEST)
    return success('Waiver revoked.', {})


class BlockedAttemptsView(APIView):
    permission_classes = [CanManageRequirements]

    def get(self, request):
        queryset = admin_service.blocked_attempts(request.user)
        page_obj, paginator = paginate(queryset, request)
        data = paginated_data(paginator, page_obj, BlockedAttemptSerializer(page_obj.object_list, many=True).data)
        data.update(_links(request, page_obj))
        return success('Blocked attempts.', data)
