"""Short-lived, upload-only device credential and its dedicated DRF authentication class.

Security notes
- The token is an HMAC-signed `django.core.signing` value under its own salt. It is NOT a JWT, so it can never be
  accepted by CookieJWTAuthentication, and AIRA access tokens can never be accepted here.
- It is accepted only by views that list DeviceTokenAuthentication explicitly; the scheme `AiraDevice` is not in
  REST_FRAMEWORK DEFAULT_AUTHENTICATION_CLASSES, so no existing API will ever read it.
- The token is only a claim. Every request re-reads the registry from the database (see ingest_gate.py).
- Tokens are never logged.
"""
from dataclasses import dataclass

from django.core import signing
from django.utils import timezone
from rest_framework import exceptions
from rest_framework.authentication import BaseAuthentication, get_authorization_header

from apps.auto_attendance.services import rules

TOKEN_SALT = 'auto-attendance.device-upload.v1'
TOKEN_SCOPE = 'auto_attendance.ingest'
SCHEME = 'AiraDevice'


def token_lifetime_seconds() -> int:
    return rules.get('device_token_minutes') * 60


@dataclass(frozen=True)
class DeviceClaims:
    employee_id: str
    fingerprint: str
    auth_version: int
    epoch: int
    scope: str
    token_id: str
    issued_at: int


class DeviceIdentity:
    """The `request.user` of a device-authenticated request. Not a Django user, never matches any permission."""

    is_authenticated = True
    is_active = True
    is_staff = False
    is_superuser = False
    pk = None

    def __init__(self, claims: DeviceClaims):
        self.claims = claims

    def __str__(self) -> str:
        return 'device-upload'


def mint_token(*, employee_id: str, fingerprint: str, auth_version: int, epoch: int, token_id: str) -> tuple[str, int]:
    """Sign a token. Returns (token, expires_at_epoch_seconds)."""
    issued_at = int(timezone.now().timestamp())
    payload = {
        'sub': str(employee_id), 'fp': fingerprint, 'dv': auth_version, 'ep': epoch, 'scope': TOKEN_SCOPE,
        'jti': token_id, 'iat': issued_at,
    }
    return signing.dumps(payload, salt=TOKEN_SALT, compress=False), issued_at + token_lifetime_seconds()


def read_token(token: str) -> DeviceClaims:
    """Validate signature and age (raises signing.BadSignature / SignatureExpired)."""
    payload = signing.loads(token, salt=TOKEN_SALT, max_age=token_lifetime_seconds())
    return DeviceClaims(
        employee_id=str(payload['sub']), fingerprint=str(payload['fp']), auth_version=int(payload['dv']),
        epoch=int(payload['ep']), scope=str(payload['scope']), token_id=str(payload['jti']), issued_at=int(payload['iat']),
    )


class DeviceTokenAuthentication(BaseAuthentication):
    """Authenticates `Authorization: AiraDevice <token>` only. Any other scheme is ignored (not an error)."""

    def authenticate(self, request):
        header = get_authorization_header(request).split()
        if not header or header[0].decode('latin-1', 'replace').lower() != SCHEME.lower():
            return None
        if len(header) != 2:
            raise exceptions.AuthenticationFailed({'code': 'DEVICE_TOKEN_INVALID'})
        try:
            claims = read_token(header[1].decode('ascii'))
        except signing.SignatureExpired:
            raise exceptions.AuthenticationFailed({'code': 'DEVICE_TOKEN_EXPIRED'})
        except (signing.BadSignature, KeyError, ValueError, UnicodeDecodeError, TypeError):
            raise exceptions.AuthenticationFailed({'code': 'DEVICE_TOKEN_INVALID'})
        if claims.scope != TOKEN_SCOPE:
            raise exceptions.AuthenticationFailed({'code': 'DEVICE_TOKEN_INVALID'})
        return DeviceIdentity(claims), claims

    def authenticate_header(self, request) -> str:
        return SCHEME
