"""
Face verification for the punch flow.

Gated by the org-wide AttendanceFaceVerificationRules.is_mandatory toggle
(Attendance Settings -> Face ID Verification), which is the single source of
truth for the whole feature:

  - OFF — face verification is switched off organisation-wide. No punch is
    ever required to carry a face descriptor, even for an employee who
    registered while it was previously ON.
  - ON  — every employee must have an *approved* FaceRegistrationRequest.
    A punch without one is rejected outright (register first); one with an
    approved registration must submit a live face descriptor that matches it
    before the punch is accepted.

Every self-service punch is gated — web, voice and mobile alike, punch in
and punch out. The client-supplied `source` never decides whether a face is
checked: an exemption by source let anyone send source=mobile from a browser
and punch without a face. The only people not asked are the ones
services_face_policy.is_exempt names (seat-based: superuser or settings.edit
holder) and the organisation's Face ID fallback policy. HR 'manual' punches
never come through here — services_manual_punches / services_hr_corrections /
services_invalid_punch create them directly behind their own permission
checks — and the punch endpoint refuses 'manual'/'biometric' (422).

Matching stays server-side deliberately (Euclidean distance only — see
_euclidean_distance below) rather than shipping the stored embedding to the
browser for a client-side diff: FaceRegistrationReadSerializer already never
re-exposes a stored embedding over the wire once submitted (an approver
decides from liveness_passed/liveness_score alone), and reversing that for
punch-time matching would hand a malicious client both vectors needed to
fabricate a match offline. The actual heavy compute — face detection and
descriptor extraction via face-api.js's neural nets — has always run
client-side (see frontend/lib/faceApi/); the distance check that remains here
is a handful of subtractions and a sqrt over two float arrays, not a GPU
workload, so keeping it server-side costs nothing in the "no server
GPU/compute" sense this feature was scoped against.

Two independent anti-spoofing defenses (attempt cap + replay detection —
see services_face_antispoofing.py) sit in front of the actual match; this
module orchestrates them but delegates their implementation there to stay
under the project's 300-line-per-file convention.
"""
from __future__ import annotations

import logging
from typing import Optional

from django.conf import settings
from django.utils import timezone

from apps.attendance.models import AttendancePunch, FaceRegistrationRequest, FaceVerificationAttempt
from apps.attendance.services_face_antispoofing import FaceAntiSpoofingGuard, fingerprint_embedding
from apps.attendance.services_face_colleagues import fits_someone_else
from apps.attendance.services_face_gates import SERVER_CHECK_MESSAGE
from apps.attendance.services_face_templates import best_match, mark_matched
# Re-exported: callers have always imported these from this module.
from apps.attendance.services_face_outcome import FaceVerificationBlockedError, FaceVerificationOutcome  # noqa: F401
from apps.attendance.services_face_registration_state import (  # noqa: F401
    activate_registration, is_face_verification_mandatory,
)
from apps.attendance.services_face_messages import (  # noqa: F401 - re-used below
    _EMBEDDING_REQUIRED_MESSAGE,
    _EMBEDDING_MISMATCH_MESSAGE,
    _LOW_CONFIDENCE_MESSAGE,
    _INSECURE_TRANSPORT_MESSAGE,
)

logger = logging.getLogger(__name__)

# face-api.js's own recommended match threshold for its faceRecognitionNet
# descriptors — euclidean distance <= this value is considered the same face.
# Tied to FACE_RECOGNITION_MODEL_VERSION (models.py); revisit if that model changes.
# NOT safely lowerable on its own: a 2026-08-13 false-accept incident matched a
# different person at distance 0.578, then 0.556 after frontend multi-frame
# averaging (frontend/components/FaceVerificationModal.tsx) reduced per-capture
# noise — but this employee's own genuine distances already range up to 0.554,
# a 0.002 gap from that impostor attempt. No threshold separates the two;
# frame-averaging alone can't either, since it cancels per-capture noise, not a
# genuine lack of separation between two specific people's embeddings. See
# FACE_MATCH_LOW_CONFIDENCE_MARGIN below, and services_face_colleagues, for the actual defenses against that gap.
FACE_MATCH_MAX_DISTANCE = 0.6

# Width of the hard-reject band right below the threshold — see the
# low-confidence-match log in _match_and_record. An earlier version of this
# check let a match in this band through if a SECOND independent capture also
# landed here ("corroboration"), on the theory that two low-confidence
# coincidences in a row from an unrelated face would be rare. A real retest
# disproved that: the same impostor reproduced a borderline distance on 4 of 5
# captures (0.556-0.588) — a consistent near-threshold result for that specific
# face against this reference, not independent noise, so requiring a second
# draw barely lowered the odds. This band is now a hard reject with no
# escalation path — retrying can never turn it into an accept.
FACE_MATCH_LOW_CONFIDENCE_MARGIN = 0.05



class FaceVerificationService:
    """Single entry point PunchService.record_punch calls before writing a punch."""

    @classmethod
    def verify_for_punch(
        cls, employee, source: str, submitted_embedding: Optional[list], *,
        capture_session_id: str = '', liveness_passed: Optional[bool] = None,
        liveness_score: Optional[float] = None, is_secure: bool = True,
    ) -> FaceVerificationOutcome:
        # `source` is recorded on the attempt row only; it never exempts a punch (see module docstring).
        if not is_face_verification_mandatory():
            # Org-wide toggle is off — the feature is switched off entirely,
            # even for someone who has an approved registration from before.
            return cls._not_required(submitted_embedding)

        from apps.attendance.services_face_policy import is_exempt

        if is_exempt(employee):
            # A superuser or System Admin is never asked for a face (see services_face_policy.is_exempt).
            return cls._not_required(submitted_embedding)

        registration = cls._resolve_active_registration(employee)
        if registration is None:
            from apps.attendance.services_face_policy import fallback_allows

            if fallback_allows(employee):
                return FaceVerificationOutcome(
                    required=False, embedding_provided=bool(submitted_embedding), is_match=False,
                    distance=None, rejection_message=None, fallback=True,
                )
        precondition_failure = cls._check_preconditions(
            registration, submitted_embedding, is_secure, employee,
            source=source, capture_session_id=capture_session_id,
            liveness_passed=liveness_passed, liveness_score=liveness_score,
        )
        if precondition_failure:
            return precondition_failure

        fingerprint = fingerprint_embedding(submitted_embedding)
        attempt_args = (employee, source, capture_session_id, fingerprint, liveness_passed, liveness_score)

        from apps.attendance.services_face_gates import annotate_attempt, server_check_gate
        from apps.attendance.services_face_signals import take_signals
        # Extra signals the capture flow attached to this capture session (passive liveness, new-model descriptor);
        # read once, here, for every punch path alike - see services_face_signals.
        signals = take_signals(employee, capture_session_id)
        started = timezone.now()
        spoofing_rejection = cls._check_anti_spoofing_gates(*attempt_args, signals=signals)
        if spoofing_rejection:
            annotate_attempt(employee, capture_session_id, started, signals)
            return spoofing_rejection

        server = server_check_gate(registration, submitted_embedding, attempt_args, signals)  # plan Phase 3, switched
        if server.outcome:
            annotate_attempt(employee, capture_session_id, started, signals, server.fields)
            return server.outcome
        from apps.attendance.services_face_shadow import evaluate, learn_from_confident_match

        shadow = evaluate(registration, signals)
        outcome = cls._match_and_record(registration, submitted_embedding, *attempt_args, shadow=shadow)
        annotate_attempt(employee, capture_session_id, started, signals, {**server.fields, **({
            'shadow_distance': shadow.distance, 'shadow_model_version': shadow.version,
        } if shadow else {})})
        if outcome.is_match:
            learn_from_confident_match(
                employee, registration, signals, legacy_distance=outcome.anchor_distance,
                liveness_passed=liveness_passed, capture_session_id=capture_session_id,
            )
        return outcome

    @staticmethod
    def _check_preconditions(
        registration, submitted_embedding: Optional[list], is_secure: bool, employee, *,
        source: str = AttendancePunch.SOURCE_WEB, capture_session_id: str = '',
        liveness_passed: Optional[bool] = None, liveness_score: Optional[float] = None,
    ) -> Optional[FaceVerificationOutcome]:
        """Cheap, no-DB-write checks that must pass before a submitted embedding
        is touched any further. Returns the terminal outcome to short-circuit
        with, or None to continue."""
        if not registration:
            from apps.attendance.services_face_policy import employee_state, instruction_for

            return FaceVerificationOutcome(
                required=True, embedding_provided=False, is_match=False,
                distance=None, rejection_message=instruction_for(employee_state(employee)),
            )
        if not submitted_embedding:
            return FaceVerificationOutcome(
                required=True, embedding_provided=False, is_match=False,
                distance=None, rejection_message=_EMBEDDING_REQUIRED_MESSAGE,
            )
        # Every leg from here on carries a raw embedding — confirm TLS before
        # touching it further. Checks IS_LOCAL_OR_TEST_ENV, not DEBUG itself
        # — Django's test runner force-overrides settings.DEBUG to False for
        # every test run, which would otherwise make every punch test that
        # submits a face_embedding over the (plain-HTTP-by-default) test
        # client fail this check; see that setting's own comment in
        # config/settings.py. Same "local dev/test must keep working" intent
        # the project's `secure=not settings.DEBUG` cookie convention has.
        if not is_secure and not settings.IS_LOCAL_OR_TEST_ENV:
            logger.warning('Face verification rejected: insecure transport for employee %s', employee.pk)
            # Audit row so repeated insecure attempts are visible (and count toward the failed-attempt cap).
            FaceAntiSpoofingGuard.record_attempt(
                employee, source, capture_session_id, fingerprint_embedding(submitted_embedding),
                liveness_passed, liveness_score,
                is_match=False, distance=None, rejection_reason=FaceVerificationAttempt.REJECTION_INSECURE,
            )
            return FaceVerificationOutcome(
                required=True, embedding_provided=True, is_match=False,
                distance=None, rejection_message=_INSECURE_TRANSPORT_MESSAGE, blocked=True,
            )
        return None

    @classmethod
    def _check_anti_spoofing_gates(
        cls, employee, source: str, capture_session_id: str, fingerprint: str,
        liveness_passed: Optional[bool], liveness_score: Optional[float], *, signals: Optional[dict] = None,
    ) -> Optional[FaceVerificationOutcome]:
        """Extra liveness gates, explicit liveness failure, attempt cap, replay - see
        services_face_gates.anti_spoofing_rejection. The terminal outcome, or None to go on to the match."""
        from apps.attendance.services_face_gates import anti_spoofing_rejection

        return anti_spoofing_rejection(
            employee, source, capture_session_id, fingerprint, liveness_passed, liveness_score, signals or {},
        )

    @classmethod
    def _match_and_record(
        cls, registration, submitted_embedding: list, employee, source: str,
        capture_session_id: str, fingerprint: str,
        liveness_passed: Optional[bool], liveness_score: Optional[float], *, shadow=None,
    ) -> FaceVerificationOutcome:
        """The actual distance check, always followed by an audit row —
        matched or not (see FaceVerificationAttempt's docstring for why every
        attempt is recorded, not just failures)."""
        try:
            match = best_match(registration, submitted_embedding)
        except ValueError:
            FaceAntiSpoofingGuard.record_attempt(
                employee, source, capture_session_id, fingerprint, liveness_passed, liveness_score,
                is_match=False, distance=None, rejection_reason=FaceVerificationAttempt.REJECTION_MISMATCH,
            )
            return FaceVerificationOutcome(
                required=True, embedding_provided=True, is_match=False,
                distance=None, rejection_message=_EMBEDDING_MISMATCH_MESSAGE,
            )

        distance = match.distance
        if shadow is not None and shadow.decides:
            # Cut-over (services_face_shadow): this employee has a new-model reference and FACE_SHADOW_PRIMARY is on,
            # so the new model's limit and reject band decide. `distance` stays face-api.js's, for the record.
            is_match, is_low_confidence = shadow.verdict()
        else:
            is_match = distance <= FACE_MATCH_MAX_DISTANCE
            is_low_confidence = is_match and (FACE_MATCH_MAX_DISTANCE - distance) <= FACE_MATCH_LOW_CONFIDENCE_MARGIN

        if is_low_confidence:
            # Hard reject, always - retrying can never turn this band into an accept (the 2026-08-13 impostor reproduced
            # 0.556-0.588 on 4 of 5 captures; see FACE_MATCH_LOW_CONFIDENCE_MARGIN above for the full history).
            logger.warning(
                'Low-confidence face match rejected: employee=%s source=%s distance=%.4f (threshold=%.2f)',
                employee.pk, source, distance, FACE_MATCH_MAX_DISTANCE,
            )
            FaceAntiSpoofingGuard.record_attempt(
                employee, source, capture_session_id, fingerprint, liveness_passed, liveness_score,
                is_match=False, distance=distance,
                rejection_reason=FaceVerificationAttempt.REJECTION_LOW_CONFIDENCE_PENDING,
                matched_template=match.template,
            )
            return FaceVerificationOutcome(
                required=True, embedding_provided=True, is_match=False,
                distance=distance, rejection_message=_LOW_CONFIDENCE_MESSAGE, blocked=True,
                registration_id=registration.pk, anchor_distance=match.anchor_distance,
            )

        rejection_reason = '' if is_match else FaceVerificationAttempt.REJECTION_MISMATCH
        rejection_message = _EMBEDDING_MISMATCH_MESSAGE
        # Strict mode: the second recognition model must agree (services_face_shadow, 6). Only ever turns a yes into a no.
        if is_match and not (shadow is not None and shadow.decides):
            from apps.attendance.services_face_shadow import agreement_refusal

            refusal = agreement_refusal(registration, shadow)
            if refusal:
                is_match, rejection_reason = False, refusal
                if refusal == FaceVerificationAttempt.REJECTION_SECOND_MODEL_MISSING:
                    rejection_message = SERVER_CHECK_MESSAGE   # nothing was compared, so not "we couldn't match"
                logger.warning('Face punch refused by the second model: employee=%s reason=%s distance=%.4f', employee.pk, refusal, distance)
        # The limit alone lets some other people through: a face that fits a colleague as well or better is refused, as an
        # ordinary mismatch. Skipped when the new recognition model decided - it was built to tell them apart.
        if is_match and not (shadow is not None and shadow.decides) and fits_someone_else(registration, submitted_embedding, distance):
            is_match, rejection_reason = False, FaceVerificationAttempt.REJECTION_FITS_SOMEONE_ELSE
            logger.warning('Face punch refused, it fits another employee better: employee=%s distance=%.4f', employee.pk, distance)

        FaceAntiSpoofingGuard.record_attempt(
            employee, source, capture_session_id, fingerprint, liveness_passed, liveness_score,
            is_match=is_match, distance=distance, rejection_reason=rejection_reason,
            matched_template=match.template,
        )
        if is_match:
            mark_matched(match.template)
        return FaceVerificationOutcome(
            required=True, embedding_provided=True, is_match=is_match,
            distance=distance,
            rejection_message=None if is_match else rejection_message,
            registration_id=registration.pk, anchor_distance=match.anchor_distance,
        )

    @staticmethod
    def _not_required(submitted_embedding: Optional[list]) -> FaceVerificationOutcome:
        return FaceVerificationOutcome(
            required=False, embedding_provided=bool(submitted_embedding),
            is_match=False, distance=None, rejection_message=None,
        )

    @staticmethod
    def _resolve_active_registration(employee) -> Optional[FaceRegistrationRequest]:
        # Approved AND active - defined once in services_face_policy.active_registration, which the policy
        # (status endpoint, fallback rule) and the voice punch use too, so they cannot disagree about what counts as
        # a valid Face ID. See activate_registration, called at the two places a registration becomes approved.
        from apps.attendance.services_face_policy import active_registration

        return active_registration(employee)
