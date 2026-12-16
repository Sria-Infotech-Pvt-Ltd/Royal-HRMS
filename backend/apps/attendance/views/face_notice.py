"""
The updated Face ID notice (v3, the server face check) - services_face_notice.

POST /api/attendance/face-registration/me/acknowledge-notice/   the signed-in person agrees, with one tap at a punch,
                                                                 to the notice they were shown ({"consent_text_version":
                                                                 "v3"}), on their OWN active approved registration.
                                                                 Audited. No new registration is made.

Also: the shared "you were shown the older notice" refusal used by both registration endpoints.
"""
from __future__ import annotations

from typing import Optional

from rest_framework import serializers, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle
from rest_framework.views import APIView

from core.responses import error, first_error, success

from apps.attendance.models import FACE_CONSENT_TEXT_VERSION_SERVER_CHECK
from apps.attendance.services_face_notice import (
    OUTDATED_CONSENT_MESSAGE, NoticeError, acknowledge, outdated_consent_refusal,
)


def outdated_consent_response(shown_version: str) -> Optional[Response]:
    """409 with code 'consent_notice_outdated' when a registration showed v2 while the server face check is on."""
    refusal = outdated_consent_refusal(shown_version)
    if refusal is None:
        return None
    return error(OUTDATED_CONSENT_MESSAGE, data=refusal, http_status=status.HTTP_409_CONFLICT)


class FaceNoticeThrottle(UserRateThrottle):
    scope = 'face_notice_acknowledge'
    rate = '30/hour'


class FaceNoticeAcknowledgeSerializer(serializers.Serializer):
    # Only the notice that can be acknowledged this way (v3): the version the browser actually displayed.
    consent_text_version = serializers.ChoiceField(choices=[FACE_CONSENT_TEXT_VERSION_SERVER_CHECK])


class FaceNoticeAcknowledgeView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [FaceNoticeThrottle]

    def post(self, request: Request) -> Response:
        serializer = FaceNoticeAcknowledgeSerializer(data=request.data)
        if not serializer.is_valid():
            return error(first_error(serializer.errors), http_status=status.HTTP_422_UNPROCESSABLE_ENTITY)
        try:
            registration = acknowledge(request, serializer.validated_data['consent_text_version'])
        except NoticeError as exc:
            return error(str(exc), http_status=status.HTTP_404_NOT_FOUND)
        return success('Thank you. The updated Face ID notice is recorded.', {
            'notice_acknowledged_version': registration.notice_acknowledged_version,
            'notice_acknowledged_at': registration.notice_acknowledged_at,
        })
