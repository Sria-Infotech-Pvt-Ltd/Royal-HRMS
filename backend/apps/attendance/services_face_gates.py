"""
Extra liveness gates for punch-time face verification (plan Phase 2), kept out of services_face_matching to keep that
module about matching. Both are OFF unless their switch is set:

  * directed head turn  - FACE_DIRECTED_TURN_CHALLENGE: the capture session must have asked for (and so been shown) a
                          server-chosen turn direction (services_face_challenge);
  * passive liveness    - FACE_PASSIVE_LIVENESS_MIN_SCORE > 0: the capture session must carry a photo/screen-replay
                          score at least that high (services_face_signals). 0 = the score is only recorded.

A refusal here is recorded like a failed liveness check (and counts towards the lockout like one).
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Optional

from django.conf import settings

from apps.attendance.models import FaceVerificationAttempt
from apps.attendance.services_face_antispoofing import FaceAntiSpoofingGuard
from apps.attendance.services_face_messages import _ATTEMPT_CAP_MESSAGE, _LIVENESS_FAILED_MESSAGE, _REPLAY_MESSAGE
from apps.attendance.services_face_outcome import FaceVerificationOutcome

logger = logging.getLogger(__name__)

PASSIVE_LIVENESS_MESSAGE = (
    "We couldn't confirm a live face in front of the camera. Please face the camera yourself, in good light, and try again."
)


def passive_min_score() -> float:
    return float(getattr(settings, 'FACE_PASSIVE_LIVENESS_MIN_SCORE', 0.0) or 0.0)


def extra_liveness_refusal(employee, capture_session_id: str, signals: dict) -> Optional[str]:
    """None when the punch may continue; otherwise the user-facing message."""
    from apps.attendance.services_face_challenge import refusal_for_punch

    challenge_refusal = refusal_for_punch(employee, capture_session_id)
    if challenge_refusal:
        return challenge_refusal
    minimum = passive_min_score()
    if minimum > 0:
        score = signals.get('passive_liveness_score')
        if score is None or score < minimum:
            logger.warning(
                'Passive liveness refused for employee %s: score=%s minimum=%.2f', employee.pk, score, minimum,
            )
            return PASSIVE_LIVENESS_MESSAGE
    return None


def annotate_attempt(employee, capture_session_id: str, since, signals: dict, extra_fields: Optional[dict] = None) -> None:
    """Writes this capture's signals (and any extra fields, e.g. the new model's distance) onto the attempt row the
    check just recorded. One UPDATE; nothing to do when there is nothing to add."""
    fields = dict(extra_fields or {})
    if 'passive_liveness_score' in signals:
        fields['passive_liveness_score'] = signals['passive_liveness_score']
        fields['passive_liveness_model'] = signals.get('passive_liveness_model', '')
    if not fields:
        return
    FaceVerificationAttempt.objects.filter(
        employee=employee, capture_session_id=capture_session_id or '', created_at__gte=since,
    ).update(**fields)


SERVER_CHECK_MESSAGE = "We couldn't verify your face this time. Please face the camera in good light and try again."


@dataclass
class ServerGate:
    outcome: Optional[FaceVerificationOutcome] = None
    fields: dict = field(default_factory=dict)


def server_check_gate(registration, submitted_embedding, attempt_args: tuple, signals: dict) -> ServerGate:
    """Plan Phase 3 (FACE_SERVER_CROP_CHECK): the server's own check of the capture's face picture. Off -> nothing.
    Record -> only the numbers for the attempt row. Enforce + a failed/impossible check -> a refusal recorded like any
    failed check (counts towards the lockout), with the normal "try again" message."""
    from apps.attendance.services_face_server_check import evaluate

    check = evaluate(registration, submitted_embedding, signals)
    if check is None:
        return ServerGate()
    if not check.refused:
        return ServerGate(fields=check.fields)
    logger.warning('Server face check refused a punch for employee %s: status=%s', attempt_args[0].pk, check.status)
    FaceAntiSpoofingGuard.record_attempt(
        *attempt_args, is_match=False, distance=None, rejection_reason=FaceVerificationAttempt.REJECTION_SERVER_CHECK,
    )
    return ServerGate(
        outcome=FaceVerificationOutcome(
            required=True, embedding_provided=True, is_match=False, distance=None, rejection_message=SERVER_CHECK_MESSAGE,
        ),
        fields=check.fields,
    )


def anti_spoofing_rejection(
    employee, source: str, capture_session_id: str, fingerprint: str,
    liveness_passed: Optional[bool], liveness_score: Optional[float], signals: dict,
) -> Optional[FaceVerificationOutcome]:
    """Extra liveness gates, then an explicit liveness failure, then the attempt cap, then replay detection
    (services_face_antispoofing) - each records its own audit row on rejection. Returns the terminal outcome, or None
    to continue on to the actual distance match."""
    challenge_refusal = extra_liveness_refusal(employee, capture_session_id, signals)
    if challenge_refusal:
        # Directed-turn challenge missing, or passive liveness too low (services_face_gates; both switched): treated
        # like a failed liveness check, and counted towards the lockout like one.
        FaceAntiSpoofingGuard.record_attempt(
            employee, source, capture_session_id, fingerprint, liveness_passed, liveness_score,
            is_match=False, distance=None, rejection_reason=FaceVerificationAttempt.REJECTION_LIVENESS_FAILED,
        )
        return FaceVerificationOutcome(
            required=True, embedding_provided=True, is_match=False,
            distance=None, rejection_message=challenge_refusal,
        )
    if liveness_passed is False:
        # Only gates an explicit False — None means the caller (e.g. an
        # older client build) never reported a liveness result at all,
        # which is not the same claim as "the check ran and failed."
        FaceAntiSpoofingGuard.record_attempt(
            employee, source, capture_session_id, fingerprint, liveness_passed, liveness_score,
            is_match=False, distance=None, rejection_reason=FaceVerificationAttempt.REJECTION_LIVENESS_FAILED,
        )
        return FaceVerificationOutcome(
            required=True, embedding_provided=True, is_match=False,
            distance=None, rejection_message=_LIVENESS_FAILED_MESSAGE,
        )
    if FaceAntiSpoofingGuard.check_attempt_cap(employee, source):
        FaceAntiSpoofingGuard.record_attempt(
            employee, source, capture_session_id, fingerprint, liveness_passed, liveness_score,
            is_match=False, distance=None, rejection_reason=FaceVerificationAttempt.REJECTION_CAP,
        )
        return FaceVerificationOutcome(
            required=True, embedding_provided=True, is_match=False,
            distance=None, rejection_message=_ATTEMPT_CAP_MESSAGE, blocked=True,
            retry_after_seconds=FaceAntiSpoofingGuard.seconds_until_unblocked(employee, source),
        )
    if (
        FaceAntiSpoofingGuard.check_replay(employee, fingerprint, capture_session_id)
        or FaceAntiSpoofingGuard.is_evidence_consumed(employee, fingerprint)  # already authorised a punch, whatever the session
    ):
        FaceAntiSpoofingGuard.record_attempt(
            employee, source, capture_session_id, fingerprint, liveness_passed, liveness_score,
            is_match=False, distance=None, rejection_reason=FaceVerificationAttempt.REJECTION_REPLAY,
        )
        return FaceVerificationOutcome(
            required=True, embedding_provided=True, is_match=False,
            distance=None, rejection_message=_REPLAY_MESSAGE, blocked=True,
        )
    return None
