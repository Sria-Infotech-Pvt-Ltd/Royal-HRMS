"""Daily face-verified activation.

A separate, isolated path: it reuses AIRA's face verification and geofence services but NEVER calls
PunchService.record_punch, and writes no AttendancePunch / AttendanceRecord (SHADOW mode). The working day and the
verification time are derived on the server; the client supplies neither.
"""
import logging

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.auto_attendance.models import AutoDailyAuthorization
from apps.auto_attendance.services import audit
from apps.auto_attendance.services.aggregation_work import mark_dirty
from apps.auto_attendance.services.challenges import consume_challenge, peek_challenge
from apps.auto_attendance.services.config import FeatureUnavailable, require_feature_enabled, runtime_identity
from apps.auto_attendance.services.device_crypto import challenge_payload, load_stored_key, verify_signature
from apps.auto_attendance.services.device_gate import assert_registry_authorizes
from apps.auto_attendance.services.device_lifecycle import (
    PURPOSE_ACTIVATE, active_device, get_registry, guard_cache, translate_feature_error,
)
from apps.auto_attendance.services.eligibility import current_row
from apps.auto_attendance.services.errors import AutoApiError
from apps.auto_attendance.services.geofence import GeofenceNotConfigured, current_version, is_configured as geofence_is_configured
from apps.auto_attendance.services.work_day import not_applicable_reason

logger = logging.getLogger(__name__)
IDENTITY_ASSURANCE = 'FACE_VERIFIED'


def authorization_view(row: AutoDailyAuthorization, *, already: bool = False) -> dict:
    return {
        'workingDate': row.working_date.isoformat(), 'verifiedAt': row.verified_at, 'branchId': row.branch_id,
        'identityAssurance': row.identity_assurance, 'alreadyActivated': already,
    }


def working_date_now():
    """The server's working day (Django TIME_ZONE, IST), never a client-supplied date."""
    return timezone.localdate()


def _check_day_applicable(employee, working_date) -> None:
    from apps.accounts.services_lifecycle_status import ACTION_PUNCH, block_message

    blocked = block_message(employee, ACTION_PUNCH)
    if blocked:
        raise AutoApiError('NOT_ELIGIBLE_TODAY', blocked, 403)
    reason = not_applicable_reason(employee, working_date)
    if reason:
        raise AutoApiError('NOT_APPLICABLE_TODAY', 'Smart Geo Attendance does not apply today.', 409, extra={'reason': reason})


def _check_device_proof(employee, fingerprint, challenge_id, signature, identity):
    registry = get_registry(employee)
    device = active_device(registry)
    if device is None or device.fingerprint != fingerprint:
        raise AutoApiError('DEVICE_NOT_AUTHORIZED', 'This device is not authorized for this account.', 403)
    assert_registry_authorizes(registry, employee)
    record = guard_cache(lambda: peek_challenge(challenge_id))
    if record is None or record.get('purpose') != PURPOSE_ACTIVATE or record.get('employee_id') != str(employee.pk) \
            or record.get('fingerprint') != fingerprint:
        raise AutoApiError('CHALLENGE_INVALID', 'The challenge is invalid or has expired.', 400)
    payload = challenge_payload(str(employee.pk), challenge_id, record['nonce'], fingerprint, identity.app_id)
    if not verify_signature(load_stored_key(device.public_key_b64).key, payload, signature):
        raise AutoApiError('SIGNATURE_INVALID', 'The signature could not be verified.', 401)
    if not guard_cache(lambda: consume_challenge(challenge_id)):
        raise AutoApiError('CHALLENGE_INVALID', 'The challenge is invalid or has expired.', 400)
    return registry, device


def _check_location(employee, eligibility, capture: dict):
    from apps.attendance.services_geofencing import GeofencingService

    geo = GeofencingService.validate(
        employee=employee, attendance_mode='office', employee_lat=capture.get('latitude'),
        employee_lon=capture.get('longitude'), employee_accuracy=capture.get('accuracy'),
    )
    if not geo.is_allowed:
        raise AutoApiError('NOT_AT_OFFICE', geo.rejection_message or 'You are not at the office.', 403)
    if geo.branch is None or geo.branch.pk != eligibility.monitoring_branch_id:
        raise AutoApiError('NOT_AT_MONITORING_BRANCH', 'You are not at your assigned monitoring branch.', 403)
    return geo


def _verify_face(employee, capture: dict, is_secure: bool) -> None:
    """Existing AIRA face verification, unchanged. Anything short of a real, required, matched verification is refused:
    an exempt or fallback pass is never reported as a biometric verification."""
    from apps.attendance.services_face_antispoofing import AUTO_ATTENDANCE_SOURCE
    from apps.attendance.services_face_matching import FaceVerificationService
    from apps.auto_attendance.services.face_alerts import alert_if_repeated_failures

    # Its own attempt source: this channel's failed attempts are counted apart from normal punches (same limit and window).
    # is_secure is the REAL transport of this request, exactly as the normal punch passes it: face data is refused over HTTP.
    outcome = FaceVerificationService.verify_for_punch(
        employee, AUTO_ATTENDANCE_SOURCE, capture.get('face_embedding'), capture_session_id=capture.get('capture_session_id') or '',
        liveness_passed=capture.get('liveness_passed'), liveness_score=capture.get('liveness_score'), is_secure=is_secure,
    )
    if outcome.required and outcome.embedding_provided and not outcome.is_match:
        alert_if_repeated_failures(employee)
    if not outcome.required or outcome.fallback:
        raise AutoApiError(
            'FACE_POLICY_RESTRICTED', 'Daily identity verification is not available for this account under the current face policy.', 422,
        )
    if outcome.blocked:
        raise AutoApiError('FACE_BLOCKED', outcome.rejection_message or 'Too many attempts.', 429, retryable=True,
                           extra={'retry_after_seconds': outcome.retry_after_seconds})
    if not outcome.embedding_provided:
        raise AutoApiError('FACE_REQUIRED', outcome.rejection_message or 'A face capture is required.', 400)
    if not outcome.is_match:
        raise AutoApiError('FACE_FAILED', outcome.rejection_message or 'Face verification failed.', 401)


def activate(employee, *, challenge_id: str, fingerprint: str, signature: str, capture: dict, ip_address=None, is_secure: bool = False) -> dict:
    try:
        require_feature_enabled()
        identity = runtime_identity()
    except FeatureUnavailable as exc:
        raise translate_feature_error(exc)
    eligibility = current_row(employee.pk)
    if not employee.is_available or eligibility is None or not eligibility.is_enabled:
        raise AutoApiError('EMPLOYEE_NOT_ELIGIBLE', 'Smart Geo Attendance is not enabled for this employee.', 403)
    working_date = working_date_now()
    existing = AutoDailyAuthorization.objects.filter(employee=employee, working_date=working_date).first()
    if existing is not None:  # a retry after a lost response: the original verification time is returned untouched
        return authorization_view(existing, already=True)
    _check_day_applicable(employee, working_date)
    if not geofence_is_configured(eligibility.monitoring_branch):  # before any device or face work: nothing to verify against
        raise AutoApiError('BRANCH_GEOFENCE_NOT_CONFIGURED', 'The monitoring branch has no geofence configured.', 409)
    registry, device = _check_device_proof(employee, fingerprint, challenge_id, signature, identity)
    _check_location(employee, eligibility, capture)
    _verify_face(employee, capture, is_secure)
    result = _store(employee, registry, device, eligibility, working_date, ip_address)
    from apps.attendance.services_face_antispoofing import FaceAntiSpoofingGuard

    FaceAntiSpoofingGuard.consume_embedding(employee, capture.get('face_embedding'))  # spent: it cannot verify another day
    return result


def _store(employee, registry, device, eligibility, working_date, ip_address) -> dict:
    try:
        version = current_version(eligibility.monitoring_branch)
    except GeofenceNotConfigured:
        raise AutoApiError('BRANCH_GEOFENCE_NOT_CONFIGURED', 'The monitoring branch has no geofence configured.', 409)
    try:
        with transaction.atomic():
            row = AutoDailyAuthorization.objects.create(
                employee=employee, working_date=working_date, device=device, device_auth_version=registry.auth_version,
                authorization_epoch=registry.authorization_epoch, branch=eligibility.monitoring_branch, geofence_version=version,
                verified_at=timezone.now(), face_verified=True, identity_assurance=IDENTITY_ASSURANCE,
            )
            mark_dirty(employee.pk, working_date)
    except IntegrityError:  # a concurrent request won: return its record, never create a second anchor
        winner = AutoDailyAuthorization.objects.get(employee=employee, working_date=working_date)
        return authorization_view(winner, already=True)
    audit.record(employee, 'auto_attendance_daily_activated', object_id=row.pk, changes={'working_date': str(working_date)}, ip_address=ip_address)
    return authorization_view(row)
