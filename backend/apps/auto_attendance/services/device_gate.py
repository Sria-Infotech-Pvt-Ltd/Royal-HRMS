"""Live authorization checks shared by token issuance and every ingest request.

The registry is re-read from the database each time; a still-valid token never authorizes by itself.
"""
import uuid

from django.conf import settings
from django.utils import timezone

from apps.auto_attendance.models import AutoDevice, AutoDeviceRegistry
from apps.auto_attendance.services import audit, consent
from apps.auto_attendance.services.challenges import consume_challenge, hit_rate_limit, peek_challenge
from apps.auto_attendance.services.config import FeatureUnavailable, require_feature_enabled, runtime_identity
from apps.auto_attendance.services.device_crypto import challenge_payload, load_stored_key, verify_signature
from apps.auto_attendance.services.device_lifecycle import PURPOSE_TOKEN, guard_cache, translate_feature_error
from apps.auto_attendance.services.device_tokens import TOKEN_SCOPE, mint_token, token_lifetime_seconds
from apps.auto_attendance.services.eligibility import is_currently_eligible
from apps.auto_attendance.services.errors import AutoApiError

NOT_AUTHORIZED = ('DEVICE_NOT_AUTHORIZED', 'This device is not authorized for this account.')


def _denied() -> AutoApiError:
    return AutoApiError(NOT_AUTHORIZED[0], NOT_AUTHORIZED[1], 403)


def assert_registry_authorizes(registry: AutoDeviceRegistry, employee) -> AutoDevice:
    """Raise a definitive AutoApiError unless the registry currently authorizes uploads. Returns the active device."""
    if registry.state == AutoDeviceRegistry.STATE_SUSPENDED:
        raise AutoApiError('AUTHORIZATION_SUSPENDED', 'Sign in again to resume automatic attendance.', 403)
    if registry.state != AutoDeviceRegistry.STATE_ACTIVE:
        raise _denied()
    if registry.authorization_expires_at is not None and registry.authorization_expires_at <= timezone.now():
        raise AutoApiError('AUTHORIZATION_EXPIRED', 'The device authorization has expired.', 403)
    device = registry.devices.filter(revoked_at__isnull=True).first()
    if device is None or device.auth_version_at_registration != registry.auth_version:
        raise _denied()
    if not is_currently_eligible(employee):
        raise AutoApiError('EMPLOYEE_NOT_ELIGIBLE', 'Smart Geo Attendance is not enabled for this employee.', 403)
    consent.assert_given(employee)  # also stops token issue, ingest and the daily check when the employee withdrew or has not accepted
    return device


def issue_device_token(*, challenge_id: str, fingerprint: str, signature: str, client_ip: str) -> dict:
    """Challenge-response token issuance for the native worker. All unknown/revoked/mismatch cases look identical."""
    try:
        require_feature_enabled()
        identity = runtime_identity()
    except FeatureUnavailable as exc:
        raise translate_feature_error(exc)
    if not getattr(settings, 'AUTO_ATTENDANCE_DEVICE_TOKEN_ENABLED', False):  # CLAUDE.md exception not yet approved
        raise AutoApiError('DEVICE_TOKEN_DISABLED', 'Automatic attendance upload is not available yet.', 503)
    guard_cache(lambda: hit_rate_limit('token-fp', fingerprint, limit=20, window_seconds=300))
    guard_cache(lambda: hit_rate_limit('token-ip', client_ip, limit=60, window_seconds=300))
    record = guard_cache(lambda: peek_challenge(challenge_id))
    if record is None or record.get('purpose') != PURPOSE_TOKEN or record.get('fingerprint') != fingerprint:
        raise AutoApiError('CHALLENGE_INVALID', 'The challenge is invalid or has expired.', 400)
    device = AutoDevice.objects.select_related('registry', 'registry__employee').filter(fingerprint=fingerprint, revoked_at__isnull=True).first()
    if device is None:
        guard_cache(lambda: consume_challenge(challenge_id))
        raise _denied()
    employee = device.registry.employee
    payload = challenge_payload(str(employee.pk), challenge_id, record['nonce'], fingerprint, identity.app_id)
    if not verify_signature(load_stored_key(device.public_key_b64).key, payload, signature):
        raise _denied()
    if not guard_cache(lambda: consume_challenge(challenge_id)):
        raise AutoApiError('CHALLENGE_INVALID', 'The challenge is invalid or has expired.', 400)
    if not employee.is_available:
        raise _denied()
    registry = AutoDeviceRegistry.objects.get(pk=device.registry_id)  # fresh read after the signature checks
    assert_registry_authorizes(registry, employee)
    token, expires_at = mint_token(
        employee_id=str(employee.pk), fingerprint=fingerprint, auth_version=registry.auth_version,
        epoch=registry.authorization_epoch, token_id=uuid.uuid4().hex,
    )
    return {
        'token': token, 'tokenType': 'AiraDevice', 'scope': TOKEN_SCOPE, 'expiresAtMs': expires_at * 1000,
        'expiresInSeconds': token_lifetime_seconds(), 'authVersion': registry.auth_version, 'epoch': registry.authorization_epoch,
        'employeeUid': str(employee.pk),
    }


def authorize_claims(claims) -> tuple[AutoDeviceRegistry, AutoDevice, object]:
    """The per-ingest live check: claims must match the CURRENT registry (version, epoch, fingerprint)."""
    try:
        require_feature_enabled()  # switching the feature off also stops uploads from tokens minted a moment earlier
    except FeatureUnavailable as exc:
        raise translate_feature_error(exc)
    registry = AutoDeviceRegistry.objects.select_related('employee').filter(employee_id=claims.employee_id).first()
    if registry is None or not registry.employee.is_available:
        raise _denied()
    if claims.auth_version != registry.auth_version or claims.epoch != registry.authorization_epoch:
        raise AutoApiError('DEVICE_TOKEN_INVALID', 'The credential is no longer valid.', 401, retryable=True)
    device = assert_registry_authorizes(registry, registry.employee)
    if device.fingerprint != claims.fingerprint:
        raise _denied()
    return registry, device, registry.employee
