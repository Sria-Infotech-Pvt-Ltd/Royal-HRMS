"""
POST /api/attendance/face-capture-signals/

The capture flow attaches optional extra signals to its capture session just before handing the face back
(services_face_signals): a passive liveness score and/or the new recognition model's descriptor. They are read once by
the face check of the punch that carries the same capture_session_id. Nothing is decided here.
"""
from __future__ import annotations

from rest_framework import serializers, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle
from rest_framework.views import APIView

from core.responses import error, first_error, success

from apps.attendance.services_face_signals import MAX_EMBEDDING_LENGTH, MAX_FACE_CROP_CHARS, SignalsError, store_signals


class FaceSignalsThrottle(UserRateThrottle):
    scope = 'face_capture_signals'
    rate = '60/hour'


class FaceSignalsSerializer(serializers.Serializer):
    capture_session_id     = serializers.RegexField(r'^[A-Za-z0-9-]{8,64}$')
    passive_liveness_score = serializers.FloatField(required=False, allow_null=True, min_value=0, max_value=1)
    passive_liveness_model = serializers.CharField(required=False, allow_blank=True, max_length=50, default='')
    shadow_embedding       = serializers.ListField(
        child=serializers.FloatField(), required=False, allow_null=True, max_length=MAX_EMBEDDING_LENGTH,
    )
    shadow_model_version   = serializers.CharField(required=False, allow_blank=True, max_length=50, default='')
    # Plan Phase 3: one small face picture for the server-side check. Dropped unless the check is on and the person agreed
    # to its notice; otherwise held only encrypted in the cache for at most 3 minutes (services_face_signals).
    face_crop              = serializers.CharField(required=False, allow_blank=True, max_length=MAX_FACE_CROP_CHARS, default='')


class FaceSignalsView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [FaceSignalsThrottle]

    def post(self, request: Request) -> Response:
        serializer = FaceSignalsSerializer(data=request.data)
        if not serializer.is_valid():
            return error(first_error(serializer.errors), http_status=status.HTTP_422_UNPROCESSABLE_ENTITY)
        data = dict(serializer.validated_data)
        session = data.pop('capture_session_id')
        try:
            stored = store_signals(request.user, session, data)
        except SignalsError as exc:
            return error(str(exc), http_status=status.HTTP_422_UNPROCESSABLE_ENTITY)
        return success('Capture signals recorded.', data={'signals': sorted(stored)})
