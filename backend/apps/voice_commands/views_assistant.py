"""
POST /api/voice/assistant/decision/  - confirm or cancel the caller's pending AI proposal (TEAM_CONTEXT plan Phase 2B).

Body: {"proposal_id": "...", "decision": "confirm" | "cancel"}. The id is only ever matched against the CALLER's own
pending proposal (assistant_proposals.take), so nobody can confirm someone else's. Answers 404 when the assistant is
not switched on for the caller - the endpoint then behaves as if it did not exist.
"""
from __future__ import annotations

from rest_framework import serializers, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from core.responses import error, first_error, success

from apps.voice_commands.assistant_config import is_planner_on_for
from apps.voice_commands.assistant_router import run_decision


class ProposalDecisionSerializer(serializers.Serializer):
    proposal_id = serializers.CharField(max_length=64)
    decision = serializers.ChoiceField(choices=['confirm', 'cancel'])


class VoiceAssistantDecisionView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request: Request) -> Response:
        if not is_planner_on_for(request.user):
            return error('Not found.', http_status=status.HTTP_404_NOT_FOUND)
        serializer = ProposalDecisionSerializer(data=request.data)
        if not serializer.is_valid():
            return error(first_error(serializer.errors), http_status=status.HTTP_400_BAD_REQUEST)
        payload = run_decision(
            request, serializer.validated_data['proposal_id'], serializer.validated_data['decision'] == 'confirm',
        )
        return success(payload['message'], payload)
