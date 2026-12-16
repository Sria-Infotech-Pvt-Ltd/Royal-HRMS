"""
Extra per-capture signals, attached to a capture session instead of to the punch request (plan Phases 2 and 3).

The capture flow (frontend useFaceLivenessCapture - shared by the web punch buttons AND the voice punch) posts them
right before it hands the face back. The face check then picks them up ONCE, by capture_session_id, inside
FaceVerificationService.verify_for_punch, the single check every punch path goes through. So web and voice are covered
the same way, and no punch payload or voice dialogue had to change.

Signals (all optional; validated and bounded here):
  * passive_liveness_score / passive_liveness_model - photo / screen-replay score (0-1, higher = more likely real);
  * shadow_embedding / shadow_model_version         - the new recognition model's descriptor (unit length, 64-1024).

The face picture ('face_crop', plan Phase 3) is kept only while the server face check is on AND the person has agreed
to the notice that describes it (v3, services_face_notice); otherwise it is dropped here, unread and never stored.

Stored in the Django cache (Redis in production) for SIGNALS_TTL_SECONDS, ENCRYPTED with the same Fernet key as
stored face embeddings (core.encrypted_fields), bound to the employee and the session, and deleted when read.
Nothing here ever decides a punch by itself: services_face_matching / services_face_shadow decide what a signal (or
its absence) means, behind their own switches.
"""
from __future__ import annotations

import json
import math
from typing import Optional

from django.core.cache import cache

from core.encrypted_fields import _fernet

SIGNALS_TTL_SECONDS = 180
# Plan Phase 3: one small face picture (base64 JPEG/PNG) for the server's own check (services_face_server_check).
MAX_FACE_CROP_CHARS = 64_000
MIN_EMBEDDING_LENGTH = 64
MAX_EMBEDDING_LENGTH = 1024
_KEY = 'face-capture-signals:{employee}:{session}'


class SignalsError(ValueError):
    """A malformed signals payload (user-facing message)."""


def _key(employee, capture_session_id: str) -> str:
    return _KEY.format(employee=employee.pk, session=capture_session_id)


def _clean_embedding(value) -> list:
    if not isinstance(value, list) or not (MIN_EMBEDDING_LENGTH <= len(value) <= MAX_EMBEDDING_LENGTH):
        raise SignalsError('The new-model descriptor has an unexpected size.')
    if not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in value):
        raise SignalsError('The new-model descriptor contains invalid values.')
    norm = math.sqrt(sum(v * v for v in value))
    if not 0.98 <= norm <= 1.02:
        raise SignalsError('The new-model descriptor must be unit length.')
    return [float(v) for v in value]


def clean_signals(data: dict) -> dict:
    """Validated copy of the signals; raises SignalsError. Unknown keys are dropped."""
    cleaned: dict = {}
    score = data.get('passive_liveness_score')
    if score is not None:
        if isinstance(score, bool) or not isinstance(score, (int, float)) or not 0 <= score <= 1:
            raise SignalsError('The liveness score must be between 0 and 1.')
        cleaned['passive_liveness_score'] = float(score)
        cleaned['passive_liveness_model'] = str(data.get('passive_liveness_model') or '')[:50]
    embedding = data.get('shadow_embedding')
    if embedding is not None:
        cleaned['shadow_embedding'] = _clean_embedding(embedding)
        version = str(data.get('shadow_model_version') or '')
        if not version or len(version) > 50:
            raise SignalsError('The new-model version is missing.')
        cleaned['shadow_model_version'] = version
    crop = data.get('face_crop')
    if crop:
        if not isinstance(crop, str) or len(crop) > MAX_FACE_CROP_CHARS:
            raise SignalsError('The face picture is too large.')
        cleaned['face_crop'] = crop  # checked (decoded, size/format) only by services_face_server_check
    return cleaned


def _may_keep_face_crop(employee) -> bool:
    """The picture is used only while the server check is on, and only for someone who agreed to the v3 notice."""
    from apps.attendance.services_face_notice import notice_needed_for
    from apps.attendance.services_face_switches import server_check_mode

    if server_check_mode() == 'off':
        return False
    return not notice_needed_for(employee)


def store_signals(employee, capture_session_id: str, data: dict) -> dict:
    cleaned = clean_signals(data)
    if 'face_crop' in cleaned and not _may_keep_face_crop(employee):
        del cleaned['face_crop']   # never stored: the check is off, or the person has not agreed to its notice
    if cleaned:
        token = _fernet().encrypt(json.dumps(cleaned).encode('utf-8')).decode('ascii')
        cache.set(_key(employee, capture_session_id), token, timeout=SIGNALS_TTL_SECONDS)
    return cleaned


def take_signals(employee, capture_session_id: str) -> dict:
    """The session's signals, removed from the cache; {} when there are none (or they expired / cannot be read)."""
    if not capture_session_id:
        return {}
    key = _key(employee, capture_session_id)
    token: Optional[str] = cache.get(key)
    if token is None:
        return {}
    cache.delete(key)
    try:
        return json.loads(_fernet().decrypt(token.encode('ascii')).decode('utf-8'))
    except Exception:  # noqa: BLE001 - an unreadable entry is treated as no signals
        return {}
