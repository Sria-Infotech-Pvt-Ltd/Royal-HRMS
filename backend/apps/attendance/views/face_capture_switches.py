"""
The Face ID upgrade switches (services_face_switches.py).

GET   /api/attendance/face-capture-switches/        any signed-in person: the values a browser needs before a capture
                                                    (four distance switches + whether to send the face picture + whether
                                                    THIS person must first see the updated v3 notice - no query while
                                                    the server face check is off).
GET   /api/attendance/face-capture-switches/admin/  settings.view: the stored values, what is in effect, and whether
                                                    the server face check can be switched on here (and why not).
PATCH /api/attendance/face-capture-switches/admin/  settings.edit: change one or more switches. Audited. Optional
                                                    `reason` (max 500): REQUIRED when the change lowers protection
                                                    (400 "Please give a reason for turning this check off.").
"""
from __future__ import annotations

from rest_framework import serializers, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from core.permissions import HasSettingsPermission
from core.responses import error, first_error, success

from apps.attendance.models import FaceCaptureSwitches
from apps.attendance import services_face_switches as switches
from apps.attendance.services_face_notice import notice_needed_for


class FaceCaptureSwitchesPatchSerializer(serializers.Serializer):
    hd_camera = serializers.BooleanField(required=False)
    roi_detect = serializers.BooleanField(required=False)
    pixel_gate = serializers.BooleanField(required=False)
    auto_zoom = serializers.BooleanField(required=False)
    server_check = serializers.ChoiceField(choices=FaceCaptureSwitches.SERVER_CHECK_MODES, required=False)
    # Why the change is made; stored in the audit row. Required by services_face_switches.update when protection drops.
    reason = serializers.CharField(required=False, allow_blank=True, max_length=switches.MAX_REASON_LENGTH, default='')

    def validate(self, attrs: dict) -> dict:
        if not any(field in attrs for field in switches.EDITABLE_FIELDS):
            raise serializers.ValidationError('Nothing to change.')
        if attrs.get('server_check', FaceCaptureSwitches.SERVER_CHECK_OFF) != FaceCaptureSwitches.SERVER_CHECK_OFF:
            available, reason = switches.server_check_availability()
            if not available:
                raise serializers.ValidationError({'server_check': reason})
        return attrs


class FaceCaptureSwitchesView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request: Request) -> Response:
        values = switches.browser_switches()
        values['server_check_notice_needed'] = notice_needed_for(request.user)
        return success('Face ID upgrade switches.', values)


class FaceCaptureSwitchesAdminView(APIView):
    permission_classes = [HasSettingsPermission]

    def get(self, request: Request) -> Response:
        return success('Face ID upgrade switches.', switches.admin_view())

    def patch(self, request: Request) -> Response:
        serializer = FaceCaptureSwitchesPatchSerializer(data=request.data)
        if not serializer.is_valid():
            # The screen shows the message as is: the reason alone reads better than "server_check: <reason>".
            reason = serializer.errors.get('server_check')
            message = str(reason[0]) if isinstance(reason, list) and reason else first_error(serializer.errors)
            return error(message, data=serializer.errors, http_status=status.HTTP_422_UNPROCESSABLE_ENTITY)
        changes = dict(serializer.validated_data)
        reason = changes.pop('reason', '')
        try:
            saved = switches.update(request, changes, reason=reason)
        except switches.ReasonRequired as exc:
            return error(str(exc), data={'reason': [str(exc)]}, http_status=status.HTTP_400_BAD_REQUEST)
        return success('Face ID upgrade switches saved.', saved)
