"""
Extra face references per employee (Phase 1b of the Dec 2026 Face ID plan).

Two independent switches (config/settings.py, both OFF by default):
  * FACE_AUTO_TEMPLATE_LEARNING  - store a new reference after a VERY confident punch;
  * FACE_MULTI_TEMPLATE_MATCHING - let punches match against those references as well as the registration.
Learning can run on its own first (references build up, nothing about matching changes), then matching is switched on.

Rules for learning a reference - all must hold, otherwise nothing is stored:
  * the punch matched (legacy model) at distance <= AUTO_TEMPLATE_MAX_DISTANCE (0.40, far inside the 0.60 limit and
    the 0.55-0.60 reject band - the band itself can never produce a reference);
  * the capture is ALSO within AUTO_TEMPLATE_MAX_ANCHOR_DISTANCE of the approved registration itself, so a chain of
    references can never drift away from the person HR approved (template-poisoning guard);
  * liveness passed and the punch was written (so the geofence passed too - record_punch checks it first);
  * the capture adds something: at least AUTO_TEMPLATE_MIN_NOVELTY from every existing reference;
  * at most one new reference per employee per day and AUTO_TEMPLATE_MAX_ACTIVE active ones in total.
Each new reference is written to the audit log; HR can deactivate any of them (deactivate_template).

Matching takes the closest reference. The 0.60 limit and the reject band apply to that closest distance unchanged.
"""
from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from typing import Optional

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.attendance.models import FaceRegistrationRequest, FaceTemplate

logger = logging.getLogger(__name__)

AUTO_TEMPLATE_MAX_DISTANCE = 0.40
AUTO_TEMPLATE_MAX_ANCHOR_DISTANCE = 0.45
AUTO_TEMPLATE_MIN_NOVELTY = 0.10
AUTO_TEMPLATE_MAX_ACTIVE = 4          # + the registration = at most 5 references per person


def learning_enabled() -> bool:
    return bool(getattr(settings, 'FACE_AUTO_TEMPLATE_LEARNING', False))


def multi_matching_enabled() -> bool:
    return bool(getattr(settings, 'FACE_MULTI_TEMPLATE_MATCHING', False))


def euclidean_distance(a: list, b: list) -> float:
    if len(a) != len(b):
        raise ValueError('Face descriptor length mismatch.')
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))


@dataclass(frozen=True)
class BestMatch:
    distance: float
    anchor_distance: float          # distance to the approved registration itself
    template: Optional[FaceTemplate]  # None when the registration gave the best distance


def _active_auto_templates(registration: FaceRegistrationRequest):
    return FaceTemplate.objects.filter(
        registration=registration, is_active=True, source=FaceTemplate.SOURCE_AUTO_PUNCH,
        model_version=registration.embedding_model_version,
    )


def best_match(registration: FaceRegistrationRequest, embedding: list) -> BestMatch:
    """Closest legacy-model reference. Raises ValueError on a length mismatch with the registration (a malformed
    descriptor); a template of a different length is skipped, never allowed to win."""
    anchor = euclidean_distance(registration.face_embedding, embedding)
    best = BestMatch(distance=anchor, anchor_distance=anchor, template=None)
    if not multi_matching_enabled():
        return best
    for template in _active_auto_templates(registration):
        try:
            distance = euclidean_distance(template.embedding, embedding)
        except ValueError:
            logger.warning('Skipping face template %s: descriptor length differs from the punch.', template.pk)
            continue
        if distance < best.distance:
            best = BestMatch(distance=distance, anchor_distance=anchor, template=template)
    return best


def mark_matched(template: Optional[FaceTemplate]) -> None:
    if template is not None:
        FaceTemplate.objects.filter(pk=template.pk).update(last_matched_at=timezone.now())


def _refusal_reason(registration, embedding: list, *, distance, anchor_distance, liveness_passed) -> Optional[str]:
    """Why this capture must NOT become a reference, or None when it may. Cheap checks first."""
    if liveness_passed is not True:
        return 'liveness_not_confirmed'
    if distance is None or anchor_distance is None:
        return 'no_distance'
    if distance > AUTO_TEMPLATE_MAX_DISTANCE:
        return 'not_confident_enough'
    if anchor_distance > AUTO_TEMPLATE_MAX_ANCHOR_DISTANCE:
        return 'too_far_from_registration'
    if len(embedding) != len(registration.face_embedding):
        return 'length_mismatch'
    existing = list(_active_auto_templates(registration))
    if len(existing) >= AUTO_TEMPLATE_MAX_ACTIVE:
        return 'limit_reached'
    today = timezone.localdate()
    if any(timezone.localtime(t.created_at).date() == today for t in existing):
        return 'already_learned_today'
    references = [registration.face_embedding] + [t.embedding for t in existing]
    if min(euclidean_distance(reference, embedding) for reference in references) < AUTO_TEMPLATE_MIN_NOVELTY:
        return 'adds_nothing_new'
    return None


def learn_from_verified_punch(
    employee, registration_id, embedding: Optional[list], *, distance: Optional[float],
    anchor_distance: Optional[float], liveness_passed: Optional[bool], capture_session_id: str = '',
) -> Optional[FaceTemplate]:
    """Called by PunchService.record_punch AFTER a face-verified punch was written. Never raises: a failure here must
    never undo or block a punch that already succeeded."""
    if not learning_enabled() or not embedding or registration_id is None:
        return None
    try:
        with transaction.atomic():
            registration = (
                FaceRegistrationRequest.objects.select_for_update()
                .filter(pk=registration_id, employee=employee, is_active=True,
                        status=FaceRegistrationRequest.STATUS_APPROVED)
                .first()
            )
            if registration is None:
                return None
            reason = _refusal_reason(
                registration, embedding, distance=distance, anchor_distance=anchor_distance,
                liveness_passed=liveness_passed,
            )
            if reason:
                logger.debug('Face template not learned for employee %s: %s', employee.pk, reason)
                return None
            template = FaceTemplate.objects.create(
                employee=employee, registration=registration, model_version=registration.embedding_model_version,
                source=FaceTemplate.SOURCE_AUTO_PUNCH, embedding=list(embedding),
                anchor_distance=round(anchor_distance, 4), capture_session_id=(capture_session_id or '')[:64],
            )
            _audit(employee, 'face_template_learned', template, {
                'distance': round(distance, 4), 'anchor_distance': round(anchor_distance, 4),
                'model_version': template.model_version,
            })
            return template
    except Exception:  # noqa: BLE001 - see docstring: learning is best-effort, the punch already succeeded
        logger.exception('Learning a face template failed for employee %s', employee.pk)
        return None


def deactivate_template(template: FaceTemplate, actor, reason: str) -> FaceTemplate:
    """HR switches a reference off (it stays for the audit trail; the embedding is cleared - it is no longer needed)."""
    template.is_active = False
    template.deactivated_at = timezone.now()
    template.deactivated_by = actor
    template.deactivation_reason = (reason or '')[:200]
    template.embedding = []
    template.save(update_fields=[
        'is_active', 'deactivated_at', 'deactivated_by', 'deactivation_reason', 'embedding', 'updated_at',
    ])
    _audit(actor, 'face_template_deactivated', template, {
        'employee_id': template.employee.employee_id, 'reason': template.deactivation_reason,
    })
    return template


def _audit(user, action: str, template: FaceTemplate, changes: dict) -> None:
    from apps.accounts.models import AuditLog

    AuditLog.objects.create(
        user=user, action=action, module='attendance', object_id=str(template.pk),
        branch=getattr(template.employee, 'branch', '') or '',
        changes={'source': template.source, **changes},
    )
