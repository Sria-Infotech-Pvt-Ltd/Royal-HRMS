"""
Correcting the name of an employee whose onboarding is complete: only by an authorised person, never one's own, and always with a reason.

Authorised is whoever may both approve and edit employee records (HR), or an administrator (settings.edit): the same people who decide
position changes. The old name, the new name and the reason stay in the audit log. The names on documents (as per Aadhaar, the bank
account holder) are separate details and are not touched.
"""
from __future__ import annotations

import re

from django.db import transaction

from apps.accounts.models import AuditLog, EmployeeProfile, User
from core.names import clean_full_name, clean_person_name, split_stored_name
from core.permissions import has_perm
from core.person_names import format_person_name

_APPROVER_PERMISSIONS = ('employees.approve', 'employees.edit')
_ADMIN_PERMISSION = 'settings.edit'
MIN_REASON_LENGTH = 5
MAX_REASON_LENGTH = 300
_MAX_PART_LENGTH = 100
_MAX_FULL_NAME_LENGTH = 150
# Letters of any script, and the marks that belong to names: no digits, no symbols, no markup.
_NAME_PART = re.compile(r"[^\W\d_](?:[^\W\d_]|[\u0300-\u036f\u0900-\u0dff .'’-])*")
_REQUIRED = {'first_name': 'First name', 'last_name': 'Last name'}


class NameCorrectionRefused(Exception):
    """The correction cannot be made; `errors` holds the message of each field, `message` the first one."""

    def __init__(self, errors: dict[str, str]):
        self.message = next(iter(errors.values()))
        super().__init__(self.message)
        self.errors = errors


def may_correct_name(actor: User, employee: User) -> bool:
    """That the employee is in the actor's scope is checked by the view."""
    if actor.pk == employee.pk:
        return False
    return has_perm(actor, _ADMIN_PERMISSION) or all(has_perm(actor, codename) for codename in _APPROVER_PERMISSIONS)


def _checked(data: dict) -> tuple[dict[str, str], str]:
    parts = {field: ' '.join(str(data.get(field) or '').split()) for field in ('first_name', 'middle_name', 'last_name')}
    errors = {field: f'{label} is required.' for field, label in _REQUIRED.items() if not parts[field]}
    for field, text in parts.items():
        if text and (len(text) > _MAX_PART_LENGTH or not _NAME_PART.fullmatch(text)):
            errors[field] = 'Use letters, spaces, hyphens, apostrophes and full stops only.'
    reason = ' '.join(str(data.get('reason') or '').split())
    if not MIN_REASON_LENGTH <= len(reason) <= MAX_REASON_LENGTH:
        errors['reason'] = f'Give the reason for this correction ({MIN_REASON_LENGTH} to {MAX_REASON_LENGTH} characters).'
    if errors:
        raise NameCorrectionRefused(errors)
    return parts, reason


def _display_name(profile: EmployeeProfile, old_full_name: str, new_full_name: str) -> str:
    """The display name follows the correction when it was built from the old name; one somebody chose themselves stays."""
    held = (profile.display_name or '').strip()
    built_from_old = {f'{title} {old_full_name}'.strip().lower() for title in ('', profile.salutation or '')}
    if held.lower() not in built_from_old:
        return held
    return f'{profile.salutation} {new_full_name}' if held.lower() != old_full_name.lower() else new_full_name


@transaction.atomic
def correct_name(actor: User, employee: User, data: dict, ip_address: str | None) -> User:
    parts, reason = _checked(data)
    employee = User.objects.select_for_update().get(pk=employee.pk)
    profile, _ = EmployeeProfile.objects.get_or_create(user=employee)
    before = employee.full_name
    middle = clean_person_name(parts['middle_name'])
    after = format_person_name(clean_full_name(parts['first_name'], parts['last_name'], middle))
    if len(after) > _MAX_FULL_NAME_LENGTH:
        raise NameCorrectionRefused({'last_name': f'The full name may have up to {_MAX_FULL_NAME_LENGTH} characters.'})
    if after == before and middle == split_stored_name(before, profile.middle_name)[1]:
        raise NameCorrectionRefused({'first_name': 'The name is the same as the one on record.'})
    if after != before:
        profile.display_name = _display_name(profile, before, after) or after
    profile.middle_name = middle
    profile.save(update_fields=['display_name', 'middle_name', 'updated_at'])
    employee.full_name = after
    employee.save(update_fields=['full_name', 'updated_at'])
    AuditLog.objects.create(
        user=actor, action='employee_name_corrected', module='employees', object_id=str(employee.pk), branch=employee.branch or '', ip_address=ip_address,
        changes={'employee_id': employee.employee_id, 'name': {'from': before, 'to': after}, 'reason': reason},
    )
    return employee
