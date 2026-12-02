"""
Which Face ID registration is the live one, and whether Face ID is switched on at all - small helpers shared by the
approval views, the HR register view and punch-time verification. Re-exported by services_face_matching, where callers
have always imported them from.
"""
from __future__ import annotations

from django.db import transaction

from apps.attendance.models import FaceRegistrationRequest


@transaction.atomic
def activate_registration(face_request: FaceRegistrationRequest) -> None:
    """
    Marks face_request as the sole active reference for its employee —
    call this the moment a registration becomes approved (self-service
    review approval, or HR's auto-approved direct register in
    face_registration_hr.py). select_for_update stops two concurrent
    approvals for the same employee both landing as active; the
    UniqueConstraint on FaceRegistrationRequest.is_active is the actual
    backstop if that ever raced anyway.
    """
    (
        FaceRegistrationRequest.objects
        .select_for_update()
        .filter(employee_id=face_request.employee_id, is_active=True)
        .exclude(pk=face_request.pk)
        .update(is_active=False)
    )
    face_request.is_active = True
    face_request.save(update_fields=['is_active', 'updated_at'])
    # A registration captured with the configured new recognition model also gives its new-model reference now
    # (plan Phase 3 - services_face_shadow; nothing happens when no new model is configured).
    from apps.attendance.services_face_shadow import enrol_from_registration

    enrol_from_registration(face_request)


def is_face_verification_mandatory() -> bool:
    """
    Reads the org-wide toggle (cached — see core.cache_service.AttendanceSettingsCacheService).
    Defaults to False (feature off) if settings haven't been configured yet,
    matching every other AttendanceSettings child's "not configured = off" fallback.
    """
    from core.cache_service import AttendanceSettingsCacheService
    settings_obj = AttendanceSettingsCacheService.get()
    if settings_obj is None or not hasattr(settings_obj, 'face_verification'):
        return False
    return settings_obj.face_verification.is_mandatory
