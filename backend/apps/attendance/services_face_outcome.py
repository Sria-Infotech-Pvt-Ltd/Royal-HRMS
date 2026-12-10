"""
Result types of punch-time face verification (services_face_matching), in their own module so every part of the check
(matching, the liveness/anti-spoofing gates in services_face_gates) can build them without importing each other.
Re-exported by services_face_matching, where callers have always imported them from.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


class FaceVerificationBlockedError(PermissionError):
    """Raised instead of a plain PermissionError when the rejection is a
    terminal block (attempt cap, replay, low-confidence) rather than an
    ordinary retryable mismatch (see FaceVerificationOutcome.blocked), so
    callers that surface a countdown / disable-retry UI (AttendancePunchView,
    voice's _execute_punch) can tell the two apart without inspecting the
    message string."""

    def __init__(self, message: str, retry_after_seconds: Optional[int] = None):
        super().__init__(message)
        self.retry_after_seconds = retry_after_seconds


@dataclass
class FaceVerificationOutcome:
    required:           bool
    embedding_provided: bool
    is_match:           bool
    distance:           Optional[float]
    rejection_message:  Optional[str]
    # True for a terminal rejection a retry can never fix this cycle (attempt
    # cap, replay, or a low-confidence match) — as opposed to a normal
    # mismatch, which a fresh capture can still resolve. Voice's conversational
    # retry loop (see apps.voice_commands.conversation_clock_in_face) uses
    # this to decide whether "try again" is even worth offering.
    blocked:            bool = False
    # True when the punch goes ahead WITHOUT a face match because the employee has no approved face ID yet and the
    # organisation's Face ID fallback allows it (see services_face_policy.fallback_allows). Always flagged and audited.
    fallback:           bool = False
    # Only ever set alongside blocked=True from the attempt-cap gate — how
    # many more seconds the cap stays tripped, so a caller can show a
    # countdown / disable retry instead of repeating the same rejection
    # message on every click (see FaceAntiSpoofingGuard.seconds_until_unblocked).
    retry_after_seconds: Optional[int] = None
    # The approved registration the punch was matched against, and the distance to it (the closest reference may be an
    # extra template - see services_face_templates). Read by record_punch to learn new references.
    registration_id:    Optional[object] = None
    anchor_distance:    Optional[float] = None
