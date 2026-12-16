"""
Anti-spoofing / replay defenses for face verification at punch time.

Split out of services_face_matching.py to stay under this project's
300-line-per-file convention. FaceVerificationService.verify_for_punch is the
single call site that orchestrates these gates alongside the actual distance
match — see FaceVerificationAttempt's own docstring (attendance/models.py)
for the full reasoning behind both defenses below.

Deliberately scoped to punch-time verification only, not registration
submissions: registration is a single HR-reviewed event, lower frequency and
lower risk than an unattended repeated clock-in attempt.
"""
from __future__ import annotations

import hashlib
from datetime import timedelta
from typing import Optional

from django.core.cache import cache
from django.utils import timezone

from apps.attendance.models import FaceVerificationAttempt

# How many failed attempts an employee can rack up before further tries are
# blocked outright, and over what rolling window. Independent of any
# conversational retry counter (e.g. voice's own "3 tries then suggest manual
# clock-in" — see apps.voice_commands.conversation_clock_in_face) — that
# counter resets every time a fresh conversation starts, so on its own it
# could never stop someone from just starting over repeatedly.
MAX_FAILED_ATTEMPTS = 5
ATTEMPT_CAP_WINDOW_SECONDS = 900   # 15 minutes

# How long a byte-identical embedding stays "recently seen" for
# duplicate-submission (replay) detection across capture sessions.
REPLAY_WINDOW_SECONDS = 300   # 5 minutes

# Evidence that has already authorised a punch can never authorise another. A fresh live capture never produces a
# byte-identical descriptor, so a repeat is a resend, however it is labelled; kept for a day in the cache (Redis in
# production), well past any retry. A cache outage degrades to the 5-minute database check above, never to a refusal.
CONSUMED_EVIDENCE_SECONDS = 86400
_CONSUMED_KEY = 'face-evidence-used:{employee}:{fingerprint}'

# Smart Geo Attendance's daily face verification records its attempts under this source. It has its OWN failed-attempt
# count (same limit and window), so failures there can never lock a normal punch, and failures at a normal punch can
# never lock the daily verification. Normal punch sources are validated by the punch serializer and cannot send this.
AUTO_ATTENDANCE_SOURCE = 'autogeo'


def fingerprint_embedding(embedding: list) -> str:
    """SHA-256 hex digest of the embedding — used for cap/replay lookups so
    the raw vector is never persisted a second time outside
    FaceRegistrationRequest/AttendancePunch."""
    payload = ','.join(f'{value:.10f}' for value in embedding).encode('utf-8')
    return hashlib.sha256(payload).hexdigest()


class FaceAntiSpoofingGuard:
    """Attempt-cap + replay-detection checks, and the audit trail behind both."""

    @staticmethod
    def _failed_attempts(employee, window_start, source: Optional[str]):
        """Failed attempts in the window that count towards the cap for `source`'s channel: the daily verification
        channel counts only its own; every normal punch channel (web, mobile, voice) counts one shared pool as before.
        `source=None` keeps the old behaviour of counting everything."""
        attempts = FaceVerificationAttempt.objects.filter(employee=employee, is_match=False, created_at__gte=window_start)
        if source == AUTO_ATTENDANCE_SOURCE:
            return attempts.filter(source=AUTO_ATTENDANCE_SOURCE)
        if source is not None:
            return attempts.exclude(source=AUTO_ATTENDANCE_SOURCE)
        return attempts

    @staticmethod
    def check_attempt_cap(employee, source: Optional[str] = None) -> bool:
        """True when this employee has already hit MAX_FAILED_ATTEMPTS failed
        attempts within the rolling window, counted per channel (see _failed_attempts)."""
        window_start = timezone.now() - timedelta(seconds=ATTEMPT_CAP_WINDOW_SECONDS)
        failed_count = FaceAntiSpoofingGuard._failed_attempts(employee, window_start, source).count()
        return failed_count >= MAX_FAILED_ATTEMPTS

    @staticmethod
    def seconds_until_unblocked(employee, source: Optional[str] = None) -> Optional[int]:
        """How many more seconds the cap stays tripped for this employee, or
        None if it isn't tripped at all right now. Used to tell the frontend
        when it's worth letting the employee try again, instead of leaving
        them to guess — see check_attempt_cap for the trip condition itself.

        The window is rolling, so the cap clears the moment the OLDEST failed
        attempt inside it ages past ATTEMPT_CAP_WINDOW_SECONDS (that's the
        attempt whose expiry drops the in-window failed count back below
        MAX_FAILED_ATTEMPTS)."""
        window_start = timezone.now() - timedelta(seconds=ATTEMPT_CAP_WINDOW_SECONDS)
        failed = list(
            FaceAntiSpoofingGuard._failed_attempts(employee, window_start, source)
            .order_by('created_at')
            .values_list('created_at', flat=True)[:MAX_FAILED_ATTEMPTS]
        )
        if len(failed) < MAX_FAILED_ATTEMPTS:
            return None
        oldest_of_the_cap = failed[0]
        remaining = (oldest_of_the_cap + timedelta(seconds=ATTEMPT_CAP_WINDOW_SECONDS)) - timezone.now()
        return max(0, int(remaining.total_seconds()) + 1)

    @staticmethod
    def check_replay(employee, fingerprint: str, capture_session_id: str) -> bool:
        """True when this exact embedding was already submitted by this
        employee within the replay window from a DIFFERENT capture session."""
        window_start = timezone.now() - timedelta(seconds=REPLAY_WINDOW_SECONDS)
        query = FaceVerificationAttempt.objects.filter(
            employee=employee, embedding_fingerprint=fingerprint, created_at__gte=window_start,
        )
        if capture_session_id:
            query = query.exclude(capture_session_id=capture_session_id)
        return query.exists()

    @staticmethod
    def is_evidence_consumed(employee, fingerprint: str) -> bool:
        """True when this exact descriptor has already authorised a punch for this employee (any session)."""
        return bool(cache.get(_CONSUMED_KEY.format(employee=employee.pk, fingerprint=fingerprint)))

    @staticmethod
    def consume_embedding(employee, embedding: Optional[list]) -> None:
        """Marks the descriptor as spent. Call only once the punch (or daily verification) it authorised is saved."""
        if not embedding:
            return
        key = _CONSUMED_KEY.format(employee=employee.pk, fingerprint=fingerprint_embedding(embedding))
        cache.set(key, 1, timeout=CONSUMED_EVIDENCE_SECONDS)

    @staticmethod
    def record_attempt(
        employee, source: str, capture_session_id: str, fingerprint: str,
        liveness_passed: Optional[bool], liveness_score: Optional[float],
        *, is_match: bool, distance: Optional[float], rejection_reason: str, matched_template=None,
    ) -> FaceVerificationAttempt:
        return FaceVerificationAttempt.objects.create(
            employee=employee,
            source=source,
            capture_session_id=capture_session_id or '',
            embedding_fingerprint=fingerprint,
            liveness_passed=bool(liveness_passed),
            liveness_score=liveness_score,
            is_match=is_match,
            distance=distance,
            rejection_reason=rejection_reason,
            matched_template=matched_template,
        )
