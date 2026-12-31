"""
A second (new) recognition model, run silently next to face-api.js - plan Phase 3. No re-registration needed.

Flow, all behind switches in config/settings.py (OFF by default):
  1. FACE_SHADOW_MODEL_VERSION names the model the capture flow sends descriptors from (services_face_signals).
  2. Every punch: if the employee already has a new-model reference, the distance to it is logged on the attempt
     (shadow_distance) - the data the calibration report (manage.py face_shadow_calibration) sets the threshold from.
  3. Silent enrolment: a punch the OLD model accepts very confidently (distance <= SAMPLE_MAX_LEGACY_DISTANCE, liveness
     passed, geofence passed) stores the new-model descriptor as a sample. Once there are SAMPLE_MIN_COUNT samples
     from SAMPLE_MIN_DAYS different days that agree with each other (FACE_SHADOW_ENROL_MAX_SPREAD), they are averaged
     into the employee's new-model reference and deleted. An impostor would have to pass the old model by a wide margin
     on several different days to poison it.
  4. A new or updated registration may carry a new-model descriptor itself; it becomes the reference on approval.
  5. Cut-over, per employee: with FACE_SHADOW_PRIMARY on and FACE_SHADOW_MATCH_MAX_DISTANCE calibrated (> 0), an
     employee who HAS a new-model reference and whose punch carries a new-model descriptor is decided by the new model
     (same shape of rules: a limit plus a hard-reject band under it). Everyone else stays on face-api.js. Turning the
     switch off rolls everyone back instantly.
  6. Agreement (the strict mode, instead of 5): with FACE_SHADOW_AGREE_DISTANCE > 0, a punch face-api.js accepts must ALSO
     be within that distance of the employee's new-model reference. face-api.js rates some different people as close as
     0.48, so its own limit cannot refuse them without refusing genuine employees too; the two models rarely make the
     same mistake. Once an employee has a reference, a punch WITHOUT a new-model descriptor is refused as well -
     otherwise leaving it out would skip the check. It can only refuse, never accept what face-api.js refused.
     Transition: FACE_SHADOW_ALLOW_MISSING lets a punch without a descriptor through to face-api.js and the colleague
     check, for mobile app versions that cannot send one yet. It leaves the gap above open, so it must be temporary.
"""
from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from itertools import combinations
from typing import Optional

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.attendance.models import FaceRegistrationRequest, FaceShadowSample, FaceTemplate, FaceVerificationAttempt
from apps.attendance.services_face_templates import euclidean_distance

logger = logging.getLogger(__name__)

SAMPLE_MAX_LEGACY_DISTANCE = 0.45
SAMPLE_MIN_COUNT = 3
SAMPLE_MIN_DAYS = 2
SAMPLE_MAX_KEPT = 10


def configured_version() -> str:
    return str(getattr(settings, 'FACE_SHADOW_MODEL_VERSION', '') or '')


def _primary_threshold() -> float:
    if not getattr(settings, 'FACE_SHADOW_PRIMARY', False):
        return 0.0
    return float(getattr(settings, 'FACE_SHADOW_MATCH_MAX_DISTANCE', 0.0) or 0.0)


def agree_distance() -> float:
    return float(getattr(settings, 'FACE_SHADOW_AGREE_DISTANCE', 0.0) or 0.0)


@dataclass(frozen=True)
class ShadowResult:
    version: str
    distance: Optional[float]       # None when the employee has no new-model reference yet
    threshold: float                # > 0 only when the new model decides this punch
    band: float

    @property
    def decides(self) -> bool:
        return self.threshold > 0 and self.distance is not None

    def verdict(self) -> tuple[bool, bool]:
        """(is_match, is_low_confidence) by the new model's rules."""
        is_match = self.distance <= self.threshold
        return is_match, is_match and (self.threshold - self.distance) <= self.band


def shadow_reference(registration: FaceRegistrationRequest, version: str) -> Optional[FaceTemplate]:
    return FaceTemplate.objects.filter(
        registration=registration, model_version=version, is_active=True,
        source=FaceTemplate.SOURCE_SHADOW_ENROLMENT,
    ).first()


def evaluate(registration: FaceRegistrationRequest, signals: dict) -> Optional[ShadowResult]:
    """None when no usable new-model descriptor came with this capture."""
    version = configured_version()
    embedding = signals.get('shadow_embedding')
    if not version or not embedding or signals.get('shadow_model_version') != version:
        return None
    reference = shadow_reference(registration, version)
    distance = None
    if reference is not None:
        try:
            distance = euclidean_distance(reference.embedding, embedding)
        except ValueError:
            logger.warning('New-model reference %s has a different length than the punch descriptor.', reference.pk)
    band = float(getattr(settings, 'FACE_SHADOW_REJECT_BAND', 0.05) or 0.0)
    return ShadowResult(version=version, distance=distance, threshold=_primary_threshold(), band=band)


def agreement_refusal(registration: FaceRegistrationRequest, shadow: Optional[ShadowResult]) -> str:
    """Why the new model refuses this punch (a FaceVerificationAttempt reason), or '' when it does not - see 6 above."""
    limit = agree_distance()
    if limit <= 0 or not configured_version():
        return ''
    if shadow is not None and shadow.distance is not None:
        return '' if shadow.distance <= limit else FaceVerificationAttempt.REJECTION_SECOND_MODEL
    if shadow_reference(registration, configured_version()) is None:
        return ''   # not enrolled yet: face-api.js and the colleague check decide, as before
    if shadow is None and getattr(settings, 'FACE_SHADOW_ALLOW_MISSING', False):
        return ''   # transition mode; a descriptor that came but cannot be compared is still refused
    return FaceVerificationAttempt.REJECTION_SECOND_MODEL_MISSING


def _unit_mean(vectors: list[list[float]]) -> list[float]:
    mean = [sum(column) / len(vectors) for column in zip(*vectors)]
    norm = math.sqrt(sum(v * v for v in mean))
    return [v / norm for v in mean] if norm else []


def try_enrol(employee, registration: FaceRegistrationRequest, version: str) -> Optional[FaceTemplate]:
    """Turns enough consistent samples into the new-model reference (and deletes them). None when not ready."""
    if shadow_reference(registration, version) is not None:
        return None
    samples = list(FaceShadowSample.objects.filter(registration=registration, model_version=version))
    days = {timezone.localtime(sample.created_at).date() for sample in samples}
    if len(samples) < SAMPLE_MIN_COUNT or len(days) < SAMPLE_MIN_DAYS:
        return None
    vectors = [sample.embedding for sample in samples]
    if len({len(v) for v in vectors}) != 1:
        return None
    max_spread = float(getattr(settings, 'FACE_SHADOW_ENROL_MAX_SPREAD', 0.9) or 0.9)
    if max(euclidean_distance(a, b) for a, b in combinations(vectors, 2)) > max_spread:
        logger.info('New-model samples for employee %s do not agree yet - not enrolled.', employee.pk)
        return None
    template = FaceTemplate.objects.create(
        employee=employee, registration=registration, model_version=version,
        source=FaceTemplate.SOURCE_SHADOW_ENROLMENT, embedding=_unit_mean(vectors),
        anchor_distance=round(sum(s.legacy_distance for s in samples) / len(samples), 4),
    )
    FaceShadowSample.objects.filter(pk__in=[s.pk for s in samples]).delete()
    _audit(employee, 'face_shadow_enrolled', template, {'samples': len(samples), 'days': len(days)})
    return template


def learn_from_confident_match(
    employee, registration: FaceRegistrationRequest, signals: dict, *, legacy_distance: Optional[float],
    liveness_passed: Optional[bool], capture_session_id: str = '',
) -> None:
    """Silent enrolment step after an accepted punch. Never raises."""
    version = configured_version()
    embedding = signals.get('shadow_embedding')
    if not version or not embedding or signals.get('shadow_model_version') != version:
        return
    if liveness_passed is not True or legacy_distance is None or legacy_distance > SAMPLE_MAX_LEGACY_DISTANCE:
        return
    try:
        with transaction.atomic():
            FaceRegistrationRequest.objects.select_for_update().filter(pk=registration.pk).first()
            if shadow_reference(registration, version) is not None:
                return
            FaceShadowSample.objects.create(
                employee=employee, registration=registration, model_version=version, embedding=list(embedding),
                legacy_distance=round(legacy_distance, 4), capture_session_id=(capture_session_id or '')[:64],
            )
            stale = FaceShadowSample.objects.filter(registration=registration, model_version=version) \
                .order_by('-created_at').values_list('pk', flat=True)[SAMPLE_MAX_KEPT:]
            FaceShadowSample.objects.filter(pk__in=list(stale)).delete()
            try_enrol(employee, registration, version)
    except Exception:  # noqa: BLE001 - silent enrolment must never affect the punch
        logger.exception('Silent new-model enrolment failed for employee %s', employee.pk)


def enrol_from_registration(registration: FaceRegistrationRequest) -> Optional[FaceTemplate]:
    """On approval: a registration captured with the configured new model gives the new-model reference at once."""
    version = configured_version()
    embedding = registration.shadow_embedding
    if not version or not embedding or registration.shadow_model_version != version:
        return None
    if shadow_reference(registration, version) is not None:
        return None
    template = FaceTemplate.objects.create(
        employee=registration.employee, registration=registration, model_version=version,
        source=FaceTemplate.SOURCE_SHADOW_ENROLMENT, embedding=list(embedding), anchor_distance=0.0,
    )
    _audit(registration.employee, 'face_shadow_enrolled', template, {'from': 'registration'})
    return template


def _audit(user, action: str, template: FaceTemplate, changes: dict) -> None:
    from apps.accounts.models import AuditLog

    AuditLog.objects.create(
        user=user, action=action, module='attendance', object_id=str(template.pk),
        branch=getattr(template.employee, 'branch', '') or '',
        changes={'model_version': template.model_version, **changes},
    )
