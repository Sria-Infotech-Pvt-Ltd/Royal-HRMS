"""
The registry of "before marking attendance" requirements.

Each entry knows how to check a whole list of employees in a constant number of queries:

    evaluate(employee_ids) -> {employee_id: True | False | None}
        True  = requirement met        False = not met        None = does not apply to this person (never blocks)

services_requirements.py turns these answers into modes, waivers, the punch gate and the HR report. To add a requirement,
add one function and one Requirement(...) line to REGISTRY; nothing else changes.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from django.contrib.auth import get_user_model
from django.db.models import Q

PROFILE_URL = '/dashboard/profile'


@dataclass(frozen=True)
class Requirement:
    key: str
    label: str
    fix_url: str
    evaluate: Callable[[list], dict]


def _all(ids: list, value) -> dict:
    return {pk: value for pk in ids}


def _profile_photo(ids: list) -> dict:
    with_photo = set(
        get_user_model().objects.filter(pk__in=ids).exclude(profile_photo='').exclude(profile_photo__isnull=True)
        .values_list('pk', flat=True)
    )
    return {pk: pk in with_photo for pk in ids}


def _face_registered(ids: list) -> dict:
    """Only when Face ID is switched on for punches; people the organisation never asks for a Face ID are skipped."""
    from apps.attendance.models import FaceRegistrationRequest
    from apps.attendance.services_face_policy import exempt_q, is_mandatory

    if not is_mandatory():
        return _all(ids, None)
    exempt = set(get_user_model().objects.filter(pk__in=ids).filter(exempt_q()).values_list('pk', flat=True))
    registered = set(
        FaceRegistrationRequest.objects.filter(
            employee_id__in=ids, status=FaceRegistrationRequest.STATUS_APPROVED, is_active=True,
        ).values_list('employee_id', flat=True)
    )
    return {pk: None if pk in exempt else pk in registered for pk in ids}


def _smart_geo_ready(ids: list) -> dict:
    """Only for people with Smart Geo switched on: an active registered phone and current location consent."""
    from apps.auto_attendance.models import AutoAttendanceSettings, AutoConsent, AutoDeviceRegistry, EmployeeAutoEligibility
    from apps.auto_attendance.services import rules

    if not AutoAttendanceSettings.load().is_enabled:
        return _all(ids, None)
    eligible = set(
        EmployeeAutoEligibility.objects.filter(employee_id__in=ids, effective_to__isnull=True, is_enabled=True)
        .values_list('employee_id', flat=True)
    )
    if not eligible:
        return _all(ids, None)
    with_device = set(
        AutoDeviceRegistry.objects.filter(employee_id__in=eligible, state=AutoDeviceRegistry.STATE_ACTIVE)
        .values_list('employee_id', flat=True)
    )
    latest: dict = {}
    for row in AutoConsent.objects.filter(employee_id__in=eligible).order_by('created_at', 'id'):
        latest[row.employee_id] = row  # oldest first, so the last one kept is the newest
    wording = rules.get('consent_text_version')
    consent_required = bool(rules.get('consent_required'))

    def consent_ok(pk) -> bool:
        row = latest.get(pk)
        if row is not None and row.action == AutoConsent.ACTION_WITHDRAWN:
            return False
        granted = row is not None and row.action == AutoConsent.ACTION_GRANTED and row.text_version == wording
        return granted or not consent_required

    return {pk: (pk in with_device and consent_ok(pk)) if pk in eligible else None for pk in ids}


def _personal_details(ids: list) -> dict:
    """Phone number, an emergency contact (name and phone) and a current address."""
    complete = set()
    rows = get_user_model().objects.filter(pk__in=ids).values_list(
        'pk', 'phone', 'profile__emergency_name', 'profile__emergency_phone', 'profile__current_address',
    )
    for pk, phone, emergency_name, emergency_phone, address in rows:
        if all((value or '').strip() for value in (phone, emergency_name, emergency_phone, address)):
            complete.add(pk)
    return {pk: pk in complete for pk in ids}


def _policy_ack(ids: list) -> dict:
    """Every company-wide policy whose newest published version asks for acknowledgement has been acknowledged.
    Not applicable when there is no such policy."""
    from apps.accounts.models import PolicyAcknowledgement, PolicyDocumentVersion

    newest: dict = {}
    versions = PolicyDocumentVersion.objects.filter(
        status=PolicyDocumentVersion.STATUS_PUBLISHED, document__is_active=True, document__branch__isnull=True,
    ).order_by('document_id', 'version_number')
    for version in versions:
        newest[version.document_id] = version  # ascending, so the last one kept is the newest
    required = {version.pk for version in newest.values() if version.requires_reacknowledgement}
    if not required:
        return _all(ids, None)
    acknowledged: dict = {}
    for employee_id, version_id in PolicyAcknowledgement.objects.filter(
        employee_id__in=ids, version_id__in=required,
    ).values_list('employee_id', 'version_id'):
        acknowledged.setdefault(employee_id, set()).add(version_id)
    return {pk: acknowledged.get(pk, set()) >= required for pk in ids}


def _onboarding_documents(ids: list) -> dict:
    """Every document type HR marked required and visible has an uploaded document. Not applicable when none is required."""
    from apps.accounts.models import EmployeeDocument
    from core.cache_service import DocumentTypeConfigCacheService

    required = {c.type_key for c in DocumentTypeConfigCacheService.get_all() if c.visible and c.required}
    if not required:
        return _all(ids, None)
    uploaded: dict = {}
    for user_id, type_key in EmployeeDocument.objects.filter(user_id__in=ids, document_type__in=required).values_list('user_id', 'document_type'):
        uploaded.setdefault(user_id, set()).add(type_key)
    return {pk: uploaded.get(pk, set()) >= required for pk in ids}


REGISTRY: tuple = (
    Requirement('profile_photo', 'Upload your profile photo', PROFILE_URL, _profile_photo),
    Requirement('face_registered', 'Register your Face ID', PROFILE_URL, _face_registered),
    Requirement('smart_geo_ready', 'Set up Smart Geo on your phone and give consent', PROFILE_URL, _smart_geo_ready),
    Requirement('personal_details', 'Complete your personal details (phone, emergency contact, address)', PROFILE_URL, _personal_details),
    Requirement('policy_ack', 'Acknowledge the latest company policy', '/dashboard/documents', _policy_ack),
    Requirement('onboarding_documents', 'Upload your required documents', PROFILE_URL, _onboarding_documents),
)
BY_KEY = {requirement.key: requirement for requirement in REGISTRY}
# Location consent cannot be a condition of marking attendance: this one may warn but never block.
NOT_BLOCKABLE = frozenset({'smart_geo_ready'})


# ── Requirements HR created (see services_requirements_custom.py) ────────────────────────────────────────────────────
# The built-in ones above are code; custom ones live in the database, so the lookups below add them on every call.

def all_requirements() -> tuple:
    """Built-in requirements followed by the active custom ones, in the order HR created them."""
    from apps.attendance.services_requirements_custom import custom_requirements

    return REGISTRY + custom_requirements()


def requirement_for(key: str):
    """The Requirement for a key (built-in or custom, archived ones included so old waivers and attempts keep their label), or None."""
    if key in BY_KEY:
        return BY_KEY[key]
    from apps.attendance.services_requirements_custom import custom_requirement_for

    return custom_requirement_for(key)


def label_for(key: str) -> str:
    requirement = requirement_for(key)
    return requirement.label if requirement else key
