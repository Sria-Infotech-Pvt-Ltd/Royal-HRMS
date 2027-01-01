"""Device enrollment, re-authorization, revocation and session-end suspension.

All state changes happen under a row lock on the employee's registry, so concurrent requests serialize.
"""
import logging
from datetime import timedelta

from django.db import transaction
from django.db.models import F
from django.utils import timezone

from apps.auto_attendance.models import AutoDevice, AutoDeviceRegistry, AutoPushToken
from apps.auto_attendance.services import audit, enrollment_codes, key_attestation, rules
from apps.auto_attendance.services.challenges import (
    CacheUnavailable, RateLimited, consume_challenge, hit_rate_limit, issue_challenge, peek_challenge,
)
from apps.auto_attendance.services.config import FeatureUnavailable, require_feature_enabled, runtime_identity
from apps.auto_attendance.services.device_crypto import (
    CryptoInputError, challenge_payload, load_stored_key, parse_public_key, verify_signature,
)
from apps.auto_attendance.services.eligibility import is_currently_eligible
from apps.auto_attendance.services.errors import AutoApiError

logger = logging.getLogger(__name__)

PURPOSE_ENROLL = 'enroll'
PURPOSE_REAUTHORIZE = 'reauthorize'
PURPOSE_TOKEN = 'token'
PURPOSE_ACTIVATE = 'activate'
_CHALLENGE_LIMIT = (10, 300)  # 10 per 5 minutes, per subject


def translate_feature_error(exc: FeatureUnavailable) -> AutoApiError:
    status = 503 if exc.code == 'NOT_CONFIGURED' else 403
    return AutoApiError(exc.code, exc.message, status)


def guard_cache(call):
    """Run a challenge-store call, mapping outages and limits to API errors (fail closed, retryable)."""
    try:
        return call()
    except RateLimited as exc:
        raise AutoApiError('RATE_LIMITED', 'Too many requests. Try again later.', 429, retryable=True, extra={'retry_after_seconds': exc.retry_after_seconds})
    except CacheUnavailable:
        raise AutoApiError('SERVICE_UNAVAILABLE', 'Temporarily unavailable.', 503, retryable=True)


def get_registry(employee, *, lock: bool = False) -> AutoDeviceRegistry:
    registry, _ = AutoDeviceRegistry.objects.get_or_create(employee=employee)
    if lock:
        registry = AutoDeviceRegistry.objects.select_for_update().get(pk=registry.pk)
    return registry


def active_device(registry: AutoDeviceRegistry) -> AutoDevice | None:
    return registry.devices.filter(revoked_at__isnull=True).first()


def _stored_detail(verdict: dict | None) -> dict:
    return {key: value for key, value in (verdict or {}).items() if key != 'status'}


def device_view(device: AutoDevice | None) -> dict | None:
    if device is None:
        return None
    meta = device.metadata or {}
    return {
        'fingerprint': device.fingerprint, 'registeredAt': device.registered_at,
        'manufacturer': meta.get('manufacturer'), 'model': meta.get('model'), 'appVersion': meta.get('appVersion'),
        'attestation': {'status': device.attestation_status, 'reasons': (device.attestation_detail or {}).get('reasons', []), 'attestedAt': device.attested_at},
    }


def status_view(registry: AutoDeviceRegistry) -> dict:
    return {
        'state': registry.state, 'device': device_view(active_device(registry)), 'authVersion': registry.auth_version,
        'epoch': registry.authorization_epoch, 'expiresAt': registry.authorization_expires_at,
        'enforced': registry.binding_enforced, 'registrationGeneration': registry.registration_generation,
    }


# ---------------------------------------------------------------- challenges
def begin_employee_challenge(employee, purpose: str, fingerprint: str = '') -> dict:
    try:
        require_feature_enabled()
    except FeatureUnavailable as exc:
        raise translate_feature_error(exc)
    if purpose not in (PURPOSE_ENROLL, PURPOSE_REAUTHORIZE, PURPOSE_ACTIVATE):
        raise AutoApiError('INVALID_REQUEST', 'Unknown challenge purpose.')
    if purpose in (PURPOSE_REAUTHORIZE, PURPOSE_ACTIVATE) and not fingerprint:
        raise AutoApiError('INVALID_REQUEST', 'fingerprint is required.')
    guard_cache(lambda: hit_rate_limit('chal', str(employee.pk), limit=_CHALLENGE_LIMIT[0], window_seconds=_CHALLENGE_LIMIT[1]))
    return guard_cache(lambda: issue_challenge(purpose, employee_id=employee.pk, fingerprint=fingerprint))


def begin_native_challenge(fingerprint: str, client_ip: str) -> dict:
    """Challenge for the native worker. Looks identical for known and unknown fingerprints."""
    try:
        require_feature_enabled()
    except FeatureUnavailable as exc:
        raise translate_feature_error(exc)
    guard_cache(lambda: hit_rate_limit('chal-fp', fingerprint, limit=20, window_seconds=300))
    guard_cache(lambda: hit_rate_limit('chal-ip', client_ip, limit=60, window_seconds=300))
    # Whatever addresses or fingerprints a caller invents, the total number of anonymous challenges stored is bounded.
    guard_cache(lambda: hit_rate_limit('chal-all', 'all', limit=rules.get('native_challenge_global_limit'), window_seconds=300))
    return guard_cache(lambda: issue_challenge(PURPOSE_TOKEN, fingerprint=fingerprint))


def _take_challenge(challenge_id: str, purpose: str, employee_id, fingerprint: str) -> dict:
    """Validate a stored challenge WITHOUT consuming it (the signature is checked first, then it is burned)."""
    record = guard_cache(lambda: peek_challenge(challenge_id))
    ok = (
        record is not None and record.get('purpose') == purpose
        and (employee_id is None or record.get('employee_id') == str(employee_id))
        and (not record.get('fingerprint') or record.get('fingerprint') == fingerprint)
    )
    if not ok:
        raise AutoApiError('CHALLENGE_INVALID', 'The challenge is invalid or has expired.', 400)
    return record


def _burn(challenge_id: str) -> None:
    if not guard_cache(lambda: consume_challenge(challenge_id)):
        raise AutoApiError('CHALLENGE_INVALID', 'The challenge is invalid or has expired.', 400)


# ---------------------------------------------------------------- admin: enrollment window
@transaction.atomic
def open_enrollment(employee, admin, *, window_hours: int | None, reason: str, ip_address=None) -> dict:
    longest = enrollment_codes.max_window_hours()
    window_hours = enrollment_codes.default_window_hours() if window_hours is None else window_hours
    if not 1 <= window_hours <= longest:
        raise AutoApiError('INVALID_REQUEST', f'windowHours must be between 1 and {longest}.')
    registry = get_registry(employee, lock=True)
    code, salt = enrollment_codes.new_code(), enrollment_codes.new_salt()
    registry.enrollment_code_salt = salt
    registry.enrollment_code_hash = enrollment_codes.hash_code(code, salt)
    registry.enrollment_expires_at = timezone.now() + timedelta(hours=window_hours)
    registry.enrollment_failed_attempts = 0
    registry.save(update_fields=['enrollment_code_salt', 'enrollment_code_hash', 'enrollment_expires_at', 'enrollment_failed_attempts', 'updated_at'])
    audit.record(admin, 'auto_attendance_enrollment_opened', object_id=employee.pk, changes={'window_hours': window_hours, 'reason': reason}, ip_address=ip_address)
    return {'enrollmentCode': code, 'enrollmentExpiresAt': registry.enrollment_expires_at}


def _code_is_valid(registry: AutoDeviceRegistry, submitted: str) -> bool:
    """Check and, on failure, count the attempt. A wrong/expired/used/burned code are indistinguishable to the caller."""
    live = bool(registry.enrollment_code_hash) and registry.enrollment_expires_at and registry.enrollment_expires_at > timezone.now()
    if live and registry.enrollment_failed_attempts < enrollment_codes.max_attempts():
        if enrollment_codes.matches(submitted, registry.enrollment_code_salt, registry.enrollment_code_hash):
            return True
        registry.enrollment_failed_attempts += 1
        if registry.enrollment_failed_attempts >= enrollment_codes.max_attempts():
            registry.enrollment_code_hash = ''
        registry.save(update_fields=['enrollment_failed_attempts', 'enrollment_code_hash', 'updated_at'])
    # A wrong or expired phone code is worth a trail (a guessing attempt, or an employee who needs help). The code itself is never recorded.
    audit.record(registry.employee, 'auto_attendance_enrollment_code_rejected', object_id=registry.employee_id,
                 changes={'failed_attempts': registry.enrollment_failed_attempts})
    return False


# ---------------------------------------------------------------- employee: enroll / reauthorize
def _authorized_result(registry: AutoDeviceRegistry) -> dict:
    return {**status_view(registry), 'registryState': registry.state, 'state': 'authorized'}


def enroll(employee, *, challenge_id: str, public_key_b64: str, signature: str, metadata: dict, enrollment_code: str, ip_address=None, attestation=None) -> dict:
    try:
        require_feature_enabled()
        identity = runtime_identity()
    except FeatureUnavailable as exc:
        raise translate_feature_error(exc)
    if not is_currently_eligible(employee):
        raise AutoApiError('EMPLOYEE_NOT_ELIGIBLE', 'Smart Geo Attendance is not enabled for this employee.', 403)
    try:
        parsed = parse_public_key(public_key_b64)
    except CryptoInputError as exc:
        raise AutoApiError(exc.code, 'The public key is not acceptable.', 400)
    _take_challenge(challenge_id, PURPOSE_ENROLL, employee.pk, '')
    record = guard_cache(lambda: peek_challenge(challenge_id))
    if record is None:
        raise AutoApiError('CHALLENGE_INVALID', 'The challenge is invalid or has expired.', 400)
    payload = challenge_payload(str(employee.pk), challenge_id, record['nonce'], parsed.fingerprint, identity.app_id)
    if not verify_signature(parsed.key, payload, signature):
        raise AutoApiError('SIGNATURE_INVALID', 'The signature could not be verified.', 401)
    _burn(challenge_id)
    verdict = _attestation_verdict(attestation, parsed.public_key_b64, record['nonce'])
    return _enroll_locked(employee, parsed, metadata, enrollment_code, ip_address, verdict)


def _attestation_verdict(chain, public_key_b64: str, nonce: str) -> dict:
    """Check the key proof per the `attestation_mode` rule: off skips it, record keeps the verdict, enforce also refuses a failing or missing one."""
    mode = rules.get('attestation_mode')
    if mode == 'off':
        return {'status': key_attestation.NOT_CHECKED, 'reasons': []}
    verdict = key_attestation.evaluate(chain, public_key_b64, nonce)
    if mode == 'enforce' and verdict['status'] in (key_attestation.FAILED, key_attestation.MISSING):
        raise AutoApiError('DEVICE_ATTESTATION_FAILED', 'This phone could not prove its security. Please update the app or contact HR.', 403,
                           extra={'reasons': verdict['reasons']})
    return verdict


@transaction.atomic
def _enroll_locked(employee, parsed, metadata: dict, enrollment_code: str, ip_address, verdict: dict | None = None) -> dict:
    registry = get_registry(employee, lock=True)
    current = active_device(registry)
    if current is not None:
        if current.fingerprint == parsed.fingerprint and registry.state == AutoDeviceRegistry.STATE_ACTIVE:
            return _authorized_result(registry)  # a retry after a lost response: same device, same result
        return {'state': 'restricted', 'reason': 'OTHER_DEVICE_REGISTERED'}
    if not enrollment_code:
        return {'state': 'restricted', 'reason': 'ENROLLMENT_CODE_REQUIRED'}
    if not _code_is_valid(registry, enrollment_code):
        return {'state': 'restricted', 'reason': 'ENROLLMENT_CODE_INVALID'}
    if AutoDevice.objects.filter(fingerprint=parsed.fingerprint, revoked_at__isnull=True).exists():
        return {'state': 'restricted', 'reason': 'ENROLLMENT_CODE_INVALID'}  # one key, one employee (no shared handsets)
    now = timezone.now()
    registry.auth_version += 1
    registry.registration_generation += 1
    registry.state = AutoDeviceRegistry.STATE_ACTIVE
    registry.binding_enforced = True
    registry.authorized_at = now
    registry.enrollment_code_hash = ''
    registry.enrollment_expires_at = None
    registry.enrollment_failed_attempts = 0
    registry.save()
    AutoDevice.objects.create(
        registry=registry, fingerprint=parsed.fingerprint, public_key_b64=parsed.public_key_b64, metadata=metadata,
        registration_generation=registry.registration_generation, auth_version_at_registration=registry.auth_version, registered_at=now,
        attestation_status=(verdict or {}).get('status', key_attestation.NOT_CHECKED), attestation_detail=_stored_detail(verdict),
        attested_at=now if verdict and verdict['status'] != key_attestation.NOT_CHECKED else None,
    )
    audit.record(employee, 'auto_attendance_device_enrolled', object_id=employee.pk,
                 changes={'fingerprint': parsed.fingerprint[:12], 'attestation': (verdict or {}).get('status', key_attestation.NOT_CHECKED)}, ip_address=ip_address)
    return _authorized_result(registry)


def reauthorize(employee, *, challenge_id: str, fingerprint: str, signature: str, ip_address=None) -> dict:
    try:
        require_feature_enabled()
        identity = runtime_identity()
    except FeatureUnavailable as exc:
        raise translate_feature_error(exc)
    if not is_currently_eligible(employee):
        raise AutoApiError('EMPLOYEE_NOT_ELIGIBLE', 'Smart Geo Attendance is not enabled for this employee.', 403)
    registry = get_registry(employee)
    device = active_device(registry)
    if device is None or device.fingerprint != fingerprint or registry.state == AutoDeviceRegistry.STATE_REVOKED:
        raise AutoApiError('DEVICE_NOT_AUTHORIZED', 'This device is not authorized for this account.', 403)
    record = _take_challenge(challenge_id, PURPOSE_REAUTHORIZE, employee.pk, fingerprint)
    payload = challenge_payload(str(employee.pk), challenge_id, record['nonce'], fingerprint, identity.app_id)
    if not verify_signature(load_stored_key(device.public_key_b64).key, payload, signature):
        raise AutoApiError('SIGNATURE_INVALID', 'The signature could not be verified.', 401)
    _burn(challenge_id)
    with transaction.atomic():
        registry = get_registry(employee, lock=True)
        if registry.state == AutoDeviceRegistry.STATE_SUSPENDED:
            registry.state = AutoDeviceRegistry.STATE_ACTIVE
            registry.authorized_at = timezone.now()
            registry.save(update_fields=['state', 'authorized_at', 'updated_at'])
            audit.record(employee, 'auto_attendance_device_reauthorized', object_id=employee.pk, ip_address=ip_address)
        elif registry.state != AutoDeviceRegistry.STATE_ACTIVE:
            raise AutoApiError('DEVICE_NOT_AUTHORIZED', 'This device is not authorized for this account.', 403)
    return _authorized_result(registry)


# ---------------------------------------------------------------- admin / system
@transaction.atomic
def revoke(employee, admin, *, reason: str, ip_address=None) -> dict:
    """Close the active device period and invalidate every outstanding token. No post-revocation upload window exists."""
    registry = get_registry(employee, lock=True)
    now = timezone.now()
    closed = registry.devices.filter(revoked_at__isnull=True).update(revoked_at=now, revoke_reason=reason[:300], revoked_by=admin, updated_at=now)
    registry.state = AutoDeviceRegistry.STATE_REVOKED
    registry.auth_version += 1
    registry.authorization_epoch += 1
    registry.enrollment_code_hash = ''
    registry.enrollment_expires_at = None
    registry.save()
    AutoPushToken.objects.filter(employee=employee).delete()
    audit.record(admin, 'auto_attendance_device_revoked', object_id=employee.pk, changes={'reason': reason, 'closed_periods': closed}, ip_address=ip_address)
    return status_view(registry)


def suspend_for_session_end(user_ids) -> int:
    """Called when sessions end (logout, password change/reset, deactivation, sign-out-everyone).

    Durable: active registries are suspended and their epoch bumped, which kills every outstanding device token and
    blocks new ones until the employee re-authorizes from a signed-in session. Never raises into the caller's
    logout/password flow; a failure is logged and the live is_active/eligibility checks still apply.
    """
    try:
        with transaction.atomic():  # a savepoint: a failure here must not poison a caller's transaction
            AutoPushToken.objects.filter(employee_id__in=list(user_ids)).delete()   # a signed-out phone gets no reminders; it registers again on sign-in
            return AutoDeviceRegistry.objects.filter(employee_id__in=list(user_ids), state=AutoDeviceRegistry.STATE_ACTIVE).update(
                state=AutoDeviceRegistry.STATE_SUSPENDED, authorization_epoch=F('authorization_epoch') + 1, updated_at=timezone.now(),
            )
    except Exception:  # noqa: BLE001 - must never break logout; logged for investigation
        logger.exception('Could not suspend Smart Geo Attendance authorization at session end')
        return 0
