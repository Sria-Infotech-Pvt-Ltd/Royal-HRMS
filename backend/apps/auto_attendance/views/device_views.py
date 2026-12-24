"""Device enrollment, re-authorization, native token issuance and status endpoints."""
import time

from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.views import APIView

from apps.auto_attendance import serializers
from apps.auto_attendance.services import device_gate, device_lifecycle, phone_code_requests
from apps.auto_attendance.views.base import mapped, validated
from apps.auto_attendance.services.client_ip import get_client_ip
from core.responses import success


def _expires_in_ms(challenge: dict) -> int:
    return int(time.time() * 1000) + challenge['expires_in_seconds'] * 1000


def _challenge_body(challenge: dict) -> dict:
    return {'challengeId': challenge['challenge_id'], 'nonce': challenge['nonce'], 'expiresAtMs': _expires_in_ms(challenge)}


class EmployeeChallengeView(APIView):
    """POST device/challenge/ - employee session. Single-use challenge for enrollment or re-authorization."""

    permission_classes = [IsAuthenticated]

    @mapped
    def post(self, request):
        data = validated(serializers.EmployeeChallengeSerializer, request.data)
        challenge = device_lifecycle.begin_employee_challenge(request.user, data['purpose'], data.get('fingerprint', ''))
        return success('Challenge issued.', _challenge_body(challenge))


class EnrollView(APIView):
    """POST device/enroll/ - employee session + device key proof + admin-issued single-use code."""

    permission_classes = [IsAuthenticated]

    @mapped
    def post(self, request):
        data = validated(serializers.EnrollSerializer, request.data)
        result = device_lifecycle.enroll(
            request.user, challenge_id=data['challengeId'], public_key_b64=data['publicKey'], signature=data['signature'],
            metadata=dict(data['metadata']), enrollment_code=data.get('enrollmentCode', ''), ip_address=get_client_ip(request),
            attestation=list(data.get('attestation') or []),
        )
        return success('Device enrollment processed.', result)


class ReauthorizeView(APIView):
    """POST device/reauthorize/ - employee session + device key proof; resumes a suspended authorization."""

    permission_classes = [IsAuthenticated]

    @mapped
    def post(self, request):
        data = validated(serializers.ReauthorizeSerializer, request.data)
        result = device_lifecycle.reauthorize(
            request.user, challenge_id=data['challengeId'], fingerprint=data['fingerprint'], signature=data['signature'],
            ip_address=get_client_ip(request),
        )
        return success('Device re-authorized.', result)


class DeviceStatusView(APIView):
    """GET device/status/ - the employee's own device authorization state."""

    permission_classes = [IsAuthenticated]

    @mapped
    def get(self, request):
        return success('Device status.', device_lifecycle.status_view(device_lifecycle.get_registry(request.user)))


class RequestPhoneCodeView(APIView):
    """POST device/request-code/ - employee session. Asks HR for a new phone code and must say why; HR still has to give it (nothing is issued here)."""

    permission_classes = [IsAuthenticated]

    @mapped
    def post(self, request):
        data = validated(serializers.CodeRequestSerializer, request.data)
        result = phone_code_requests.request_code(request.user, data['reason'], ip_address=get_client_ip(request))
        message = 'Request sent to HR.' if result['status'] == 'requested' else 'You have already asked. HR will send your code.'
        return success(message, result)


class NativeChallengeView(APIView):
    """POST device/token/challenge/ - native worker, no session. Same answer for known and unknown fingerprints."""

    permission_classes = [AllowAny]
    authentication_classes: list = []
    throttle_classes: list = []

    @mapped
    def post(self, request):
        data = validated(serializers.NativeChallengeSerializer, request.data)
        challenge = device_lifecycle.begin_native_challenge(data['fingerprint'], get_client_ip(request))
        return success('Challenge issued.', _challenge_body(challenge))


class DeviceTokenView(APIView):
    """POST device/token/ - native worker. Returns the upload-only token in the JSON body.

    SECURITY EXCEPTION (needs recorded approval): CLAUDE.md forbids tokens in response bodies. The native WorkManager
    process has no cookie jar and must never hold the user's JWT/refresh token, so this single endpoint returns a
    15-minute, ingest-only, non-refreshable credential bound to a hardware-keyed device. It must stay disabled in
    production until the exception is approved (see settings AUTO_ATTENDANCE_* and the feature switch).
    """

    permission_classes = [AllowAny]
    authentication_classes: list = []
    throttle_classes: list = []

    @mapped
    def post(self, request):
        data = validated(serializers.TokenRequestSerializer, request.data)
        token = device_gate.issue_device_token(
            challenge_id=data['challengeId'], fingerprint=data['fingerprint'], signature=data['signature'],
            client_ip=get_client_ip(request),
        )
        response = success('Device token issued.', token)
        response['Cache-Control'] = 'no-store'
        return response
