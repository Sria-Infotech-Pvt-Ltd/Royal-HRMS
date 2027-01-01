"""
"Is this face someone else's?" - the check that stops a colleague's face being accepted for this employee's punch.

Why the distance limit alone was not enough: face-api.js's descriptors put some DIFFERENT people closer than 0.55, the
distance up to which services_face_matching accepts. Lowering the limit is no answer: one employee's own genuine
distances reach 0.554. So a face that passes the limit is also compared with every OTHER active employee's registered
Face ID, and refused when it fits somebody else better, or as good as equally well (within MARGIN).

Measured on the public LFW photos with the app's own pipeline (Dec 2026): different registered people accepted fell from
0.248% to 0.015% of comparisons; genuine attempts lost about 2 points on that hard set (different photos, years apart).
What it does NOT stop: a lookalike who has no Face ID here themselves has no closer reference to be recognised by.

Rules:
  * it can only turn an accept into a refusal, never the other way round, so it cannot weaken any existing check;
  * someone registered under two accounts is one person: a reference within SAME_PERSON_DISTANCE of this employee's own
    is ignored, or they could never punch (`manage.py face_duplicate_registrations` lists such pairs);
  * the refusal is an ordinary mismatch to the user. WHO the face resembled is never returned, stored or logged.

Speed: references are decrypted once and kept in this process's memory (never in the shared cache), and only the
rows that changed are read again; the comparison itself takes a few milliseconds for a thousand employees.
"""
from __future__ import annotations

import logging
import math
import threading
from typing import Iterator, NamedTuple, Optional

from django.conf import settings
from django.db.models import Count, Max

from apps.attendance.models import FaceRegistrationRequest, FaceTemplate
from apps.attendance.services_face_templates import multi_matching_enabled

logger = logging.getLogger(__name__)

MARGIN = 0.02
SAME_PERSON_DISTANCE = 0.45


class Reference(NamedTuple):
    employee_id: object
    model_version: str
    is_registration: bool
    embedding: tuple


_lock = threading.Lock()
_stamp: Optional[tuple] = None
_cached: dict[tuple, Reference] = {}  # (is_registration, pk, updated_at) -> reference
_references: list[Reference] = []


def enabled() -> bool:
    return bool(getattr(settings, 'FACE_COLLEAGUE_CHECK', True))


def _registrations():
    return FaceRegistrationRequest.objects.filter(
        is_active=True, status=FaceRegistrationRequest.STATUS_APPROVED, employee__is_active=True,
    )


def _templates():
    return FaceTemplate.objects.filter(
        is_active=True, source=FaceTemplate.SOURCE_AUTO_PUNCH, registration__is_active=True, employee__is_active=True,
    )


def _querysets() -> Iterator[tuple]:
    """(queryset, embedding field, model field, is_registration). Extra references count only while matching uses them."""
    yield _registrations(), 'face_embedding', 'embedding_model_version', True
    if multi_matching_enabled():
        yield _templates(), 'embedding', 'model_version', False


def _load(cached: dict) -> dict:
    """The current references, decrypting only the rows `cached` does not already hold in their present version. With
    auto-learned templates a row changes on many punches, and decrypting everybody again each time would be felt."""
    current: dict = {}
    for queryset, field, version_field, is_registration in _querysets():
        queryset = queryset.order_by()
        keys = {pk: (is_registration, pk, updated_at) for pk, updated_at in queryset.values_list('pk', 'updated_at')}
        changed = [pk for pk, key in keys.items() if key not in cached]
        current.update((key, cached[key]) for key in keys.values() if key in cached)
        if not changed:
            continue
        rows = queryset.filter(pk__in=changed).values_list('pk', 'employee_id', version_field, field)
        current.update(
            (keys[pk], Reference(employee_id, version, is_registration, tuple(embedding or ())))
            for pk, employee_id, version, embedding in rows
        )
    return current


def active_references() -> list[Reference]:
    """Every active employee's references, decrypted; re-read only when one was added, replaced or removed."""
    global _stamp, _cached, _references
    stamp = tuple(
        (is_registration, *queryset.aggregate(n=Count('pk'), latest=Max('updated_at')).values())
        for queryset, _, _, is_registration in _querysets()
    )
    with _lock:
        if stamp != _stamp:
            _cached = _load(_cached)
            _references = [reference for reference in _cached.values() if reference.embedding]
            _stamp = stamp
        return _references


def fits_someone_else(registration: FaceRegistrationRequest, embedding: list, distance: float) -> bool:
    """True when `embedding`, already within the limit of this employee at `distance`, is at least as close to another
    employee (within MARGIN)."""
    if not enabled():
        return False
    comparable = [
        ref for ref in active_references()
        if ref.employee_id != registration.employee_id and len(ref.embedding) == len(embedding)
        and ref.model_version == registration.embedding_model_version
    ]
    rivals = {ref.employee_id for ref in comparable if math.dist(ref.embedding, embedding) < distance + MARGIN}
    if not rivals:
        return False
    same_person = {
        ref.employee_id for ref in comparable
        if ref.employee_id in rivals and ref.is_registration
        and math.dist(ref.embedding, registration.face_embedding) <= SAME_PERSON_DISTANCE
    }
    return bool(rivals - same_person)
