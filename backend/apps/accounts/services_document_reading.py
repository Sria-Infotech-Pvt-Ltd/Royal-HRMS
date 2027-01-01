"""
Reading identity and bank documents to fill in a record, for a new hire (hire draft) and for an existing employee.

1. HR records that the person agreed. 2. The document is read on our own server; the values found are kept encrypted for ten minutes
and shown with their numbers hidden. 3. HR picks the values to use, and only those are written. A field that came from a document is
then read-only; changing it needs a reason (services_document_corrections). Every step is in the audit log, by field name, never by value.
"""
from __future__ import annotations

import json
import uuid
from dataclasses import dataclass

from django.core.cache import cache
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import AuditLog, DocumentConsent, DocumentReading, EmployeeProfile, HireAction, User
from apps.accounts.services_document_fields import find_fields
from apps.accounts.services_draft_secrets import SECRET_FIELDS, masked_value, open_draft, seal_draft
from core.document_ocr import read_lines
from core.encrypted_fields import blind_index, open_text, seal_text
from core.names import clean_person_name
from core.optional_tables import has_table

CONSENT_TEXT_VERSION = '2026-12'
KEEP_SECONDS = 600
# Details only an official document proves. Once read from one they are read-only; names, birth date and contact details stay editable.
DOCUMENT_FIELDS = frozenset({
    'pan_number', 'aadhaar_number', 'name_as_per_aadhar', 'passport_number', 'passport_issue_date', 'passport_expiry',
    'passport_place_of_issue', 'passport_country_of_issue', 'account_number', 'ifsc_code',
})
_NAME_PARTS = ('first_name', 'middle_name', 'last_name')


class ReadingRefused(Exception):
    """The message can be shown; `errors` belong beside the fields."""

    def __init__(self, message: str, errors: dict | None = None):
        super().__init__(message)
        self.message, self.errors = message, errors or {}


@dataclass(frozen=True)
class Subject:
    """Whose record is filled in: an employee, or the draft of somebody being hired."""
    employee: User | None = None
    hire_action: HireAction | None = None

    @property
    def lookup(self) -> dict:
        return {'employee': self.employee} if self.employee else {'hire_action_id': self.hire_action.pk, 'employee__isnull': True}

    @property
    def keys(self) -> dict:
        return {'employee': self.employee} if self.employee else {'hire_action_id': self.hire_action.pk}

    @property
    def object_id(self) -> str:
        return str(self.employee.pk if self.employee else self.hire_action.pk)

    def values(self) -> dict:
        """The record as it is now, with the real numbers. For the server only."""
        if self.hire_action is not None:
            return open_draft(self.hire_action.draft_data)
        profile = EmployeeProfile.objects.filter(user=self.employee).first()
        return {field: getattr(profile, field, '') for field in DOCUMENT_FIELDS}


def as_text(value) -> str:
    return str(value or '').strip()


def audit(subject: Subject, actor: User, action: str, changes: dict, ip_address: str | None) -> None:
    branch = subject.employee.branch if subject.employee else as_text((subject.hire_action.draft_data or {}).get('branch'))
    AuditLog.objects.create(user=actor, action=action, module='employees', object_id=subject.object_id, changes=changes, branch=branch or '', ip_address=ip_address)


# ── Consent ──────────────────────────────────────────────────────────────────

def consent_history(subject: Subject) -> list[DocumentConsent]:
    if not has_table(DocumentConsent):
        return []
    return list(DocumentConsent.objects.filter(**subject.lookup).select_related('recorded_by')[:20])


def has_consent(subject: Subject) -> bool:
    history = consent_history(subject)
    return bool(history) and history[0].action == DocumentConsent.ACTION_GIVEN


def record_consent(subject: Subject, action: str, actor: User, ip_address: str | None) -> None:
    """Keep one decision. While the table is missing it is kept in the audit log only, and asked for again with each document."""
    if has_table(DocumentConsent):
        DocumentConsent.objects.create(**subject.keys, action=action, text_version=CONSENT_TEXT_VERSION, recorded_by=actor)
    audit(subject, actor, f'document_consent_{action}', {'text_version': CONSENT_TEXT_VERSION}, ip_address)


# ── Reading ──────────────────────────────────────────────────────────────────

def _cache_key(token: str) -> str:
    return f'document_reading:{token}'


def _shown(field: str, value) -> str:
    return masked_value(field, value) if field in SECRET_FIELDS else as_text(value)


def _current(field: str, values: dict) -> str:
    if field == 'full_name':
        return ' '.join(filter(None, (as_text(values.get(part)) for part in _NAME_PARTS)))
    return as_text(values.get(field))


def read_document(subject: Subject, data: bytes, content_type: str, document_type: str, actor: User) -> dict:
    """{token, document_type, fields: [{field, value, current, is_same}]}. Raises UnreadableDocument."""
    found = find_fields(read_lines(data, content_type), document_type)
    if subject.employee is not None:
        found = {field: value for field, value in found.items() if field in DOCUMENT_FIELDS}
    token = uuid.uuid4().hex
    held = {'actor': str(actor.pk), 'subject': subject.object_id, 'document_type': document_type, 'found': found}
    cache.set(_cache_key(token), seal_text(json.dumps(held)), KEEP_SECONDS)
    values = subject.values()
    return {
        'token': token, 'document_type': document_type,
        'fields': [
            {'field': field, 'value': _shown(field, value), 'current': _shown(field, _current(field, values)),
             'is_same': _current(field, values).casefold() == value.casefold()}
            for field, value in found.items()
        ],
    }


def held_reading(token: str, subject: Subject, actor: User) -> dict:
    """What read_document() kept, only for the same person reading the same record."""
    sealed = cache.get(_cache_key(token)) if token else None
    held = json.loads(open_text(sealed) or '{}') if sealed else {}
    if held.get('actor') != str(actor.pk) or held.get('subject') != subject.object_id:
        raise ReadingRefused('This reading is no longer available. Read the document again.')
    return held


# ── Writing what was accepted ────────────────────────────────────────────────

def _as_draft_values(chosen: dict) -> dict:
    """The names of the wizard's fields: a full name is split into first, middle and last name."""
    values = {field: value for field, value in chosen.items() if field != 'full_name'}
    if chosen.get('full_name'):
        first, *others = clean_person_name(chosen['full_name']).split()
        values.update({'first_name': first, 'middle_name': ' '.join(others[:-1]), 'last_name': others[-1] if others else ''})
    return values


def _save_draft(action: HireAction, chosen: dict) -> None:
    from apps.accounts.services_hire_draft_fields import validate_draft_fields

    values, refused = validate_draft_fields(_as_draft_values(chosen))
    if refused:
        raise ReadingRefused(next(iter(refused.values())), refused)
    action.draft_data = {**action.draft_data, **seal_draft(values)}
    action.save(update_fields=['draft_data', 'updated_at'])


def _save_profile(employee: User, chosen: dict, actor: User) -> None:
    from apps.accounts.serializers import EmployeeProfileSerializer
    from apps.accounts.services_employee_edit import waiting_bank_refusal
    from core.responses import first_error

    EmployeeProfile.objects.get_or_create(user=employee)
    profile = EmployeeProfile.objects.select_for_update().get(user=employee)
    serializer = EmployeeProfileSerializer(profile, data=chosen, partial=True)
    if not serializer.is_valid():
        raise ReadingRefused(first_error(serializer.errors), serializer.errors)
    refusal = waiting_bank_refusal(profile, serializer.validated_data)
    if refusal:
        raise ReadingRefused(refusal)
    profile._changed_by = actor
    serializer.save()


def _remember(subject: Subject, chosen: dict, document_type: str, actor: User) -> None:
    if not has_table(DocumentReading):
        return
    for field in DOCUMENT_FIELDS & set(chosen):
        DocumentReading.objects.update_or_create(**subject.keys, field=field, defaults={
            'document_type': document_type, 'value_hash': blind_index(as_text(chosen[field])), 'read_by': actor, 'read_at': timezone.now(),
            'corrected_by': None, 'corrected_at': None, 'correction_reason': '',
        })


@transaction.atomic
def apply_reading(subject: Subject, token: str, fields: list[str], actor: User, ip_address: str | None) -> list[str]:
    """Write the accepted values and return the names of the fields written."""
    held = held_reading(token, subject, actor)
    chosen = {field: value for field, value in held['found'].items() if field in fields}
    if not chosen:
        raise ReadingRefused('Choose at least one detail to fill in.')
    if subject.hire_action is not None:
        _save_draft(subject.hire_action, chosen)
    else:
        _save_profile(subject.employee, chosen, actor)
    _remember(subject, chosen, held['document_type'], actor)
    audit(subject, actor, 'document_reading_applied', {'document_type': held['document_type'], 'fields': sorted(chosen)}, ip_address)
    cache.delete(_cache_key(token))
    return sorted(_as_draft_values(chosen) if subject.hire_action is not None else chosen)


def move_to_employee(action: HireAction, employee: User) -> None:
    """The hire is complete: the consent and the readings now belong to the employee."""
    for model in (DocumentConsent, DocumentReading):
        if has_table(model):
            model.objects.filter(hire_action_id=action.pk, employee__isnull=True).update(employee=employee)
