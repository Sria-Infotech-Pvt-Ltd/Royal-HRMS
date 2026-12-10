"""
The AI voice assistant switches (assistant_switches.py).

GET   /api/voice/switches/        any signed-in person: whether the browser should use live speech.
GET   /api/voice/switches/admin/  settings.view: stored values, what is in effect, server overrides, how many seats
                                  hold voice.assistant_tools.
PATCH /api/voice/switches/admin/  settings.edit: change the assistant mode and/or live speech. Audited. Optional
                                  `reason` (trimmed, at most 500 characters) is stored in the audit row. Same body
                                  contract as the face switches, but never required here: neither voice switch is a
                                  safeguard (turning one off removes a feature, it weakens no check), so
                                  switches.SAFEGUARD_FIELDS is empty and REASON_REQUIRED_MESSAGE is never returned today.
"""
from __future__ import annotations

from rest_framework import serializers, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from core.permissions import HasSettingsPermission
from core.responses import error, first_error, success

from apps.voice_commands import assistant_switches as switches
from apps.voice_commands.models import VoiceAssistantSwitches


class VoiceSwitchesPatchSerializer(serializers.Serializer):
    assistant_mode = serializers.ChoiceField(choices=VoiceAssistantSwitches.MODES, required=False)
    streaming = serializers.BooleanField(required=False)
    reason = serializers.CharField(required=False, allow_blank=True, max_length=switches.MAX_REASON_CHARS, trim_whitespace=True)

    def validate(self, attrs: dict) -> dict:
        if not [field for field in attrs if field != 'reason']:
            raise serializers.ValidationError('Nothing to change.')
        return attrs


class VoiceSwitchesView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request: Request) -> Response:
        return success('Voice assistant switches.', {'streaming': switches.streaming_enabled()})


class VoiceSwitchesAdminView(APIView):
    permission_classes = [HasSettingsPermission]

    def get(self, request: Request) -> Response:
        return success('Voice assistant switches.', switches.admin_view())

    def patch(self, request: Request) -> Response:
        serializer = VoiceSwitchesPatchSerializer(data=request.data)
        if not serializer.is_valid():
            return error(first_error(serializer.errors), data=serializer.errors,
                         http_status=status.HTTP_422_UNPROCESSABLE_ENTITY)
        changes = dict(serializer.validated_data)
        reason = changes.pop('reason', '')
        if switches.weakens_safeguard(changes) and not reason:
            return error(switches.REASON_REQUIRED_MESSAGE, http_status=status.HTTP_400_BAD_REQUEST)
        return success('Voice assistant switches saved.', switches.update(request, changes, reason=reason))
