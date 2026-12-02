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
from typing import Optional

from django.conf import settings

from apps.attendance.models import FaceVerificationAttempt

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
