"""
POST /api/attendance/face-challenge/   { "capture_session_id": "<uuid from the capture flow>" }

Returns the head-turn direction ("left" / "right", from the employee's own point of view) this capture session must
show (services_face_challenge). Always available so clients can start asking before the server enforces it.
"""
from __future__ import annotations

from rest_framework import serializers, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle
from rest_framework.views import APIView

from core.responses import error, first_error, success

from apps.attendance.services_face_challenge import CHALLENGE_TTL_SECONDS, issue_challenge


class FaceChallengeThrottle(UserRateThrottle):
    # One per liveness attempt; generous for retries, but stops anyone filling the cache. Own scope, so its history is
    # not mixed with the default per-user throttle's.
    scope = 'face_challenge'
    rate = '60/hour'


class FaceChallengeSerializer(serializers.Serializer):
    capture_session_id = serializers.RegexField(r'^[A-Za-z0-9-]{8,64}$')


class FaceChallengeView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [FaceChallengeThrottle]

    def post(self, request: Request) -> Response:
        serializer = FaceChallengeSerializer(data=request.data)
        if not serializer.is_valid():
            return error(first_error(serializer.errors), http_status=status.HTTP_422_UNPROCESSABLE_ENTITY)
        direction = issue_challenge(request.user, serializer.validated_data['capture_session_id'])
        return success('Turn challenge issued.', data={'direction': direction, 'expires_in': CHALLENGE_TTL_SECONDS})
