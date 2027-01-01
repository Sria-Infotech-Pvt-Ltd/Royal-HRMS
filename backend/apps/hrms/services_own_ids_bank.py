"""
An employee edits the government IDs and bank details on their own record. What they save is on record at once, without an approval
(owner's decision, 1 Jan 2027).

Salary is paid to this account and statutory returns use these numbers, so every save leaves a trace: HR is told when the account
changes and the employee gets a security alert when one is replaced (both in EmployeeProfile.save), and the audit entry names the fields,
never the values. Everything of one request is stored, or nothing.
"""
from __future__ import annotations

import re

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.accounts.models import AuditLog, EmployeeProfile, User, find_conflicting_pan_profile, normalize_and_validate_pan
from apps.accounts.services_document_corrections import changed_readings, record_corrections
from apps.accounts.services_document_reading import Subject
from apps.accounts.services_employee_edit import ACCOUNT_FIELDS
from apps.accounts.services_statutory_rules import number_problem

from .models import HR_HELP_RESOLVED, HRHelpRequest
from .profile_change_fields import BANK, CHANGE_FIELDS, KIND_IFSC, KIND_TEXT, TARGET_PROFILE, ChangeField, mask_sensitive, spec_for_key
from .services_profile_change import DECISION_REJECTED, ProfileChangeError, clean_new_value, suggested_spec

# Changed only here and by HR on the record itself; unlike the bank details there is no HR Help request for them.
_GOVERNMENT_IDS = tuple(
    ChangeField(key=key, section='Government IDs', label=label, target=TARGET_PROFILE, attr=key, max_length=max_length)
    for key, label, max_length in (
        ('pan_number', 'PAN', 10), ('aadhaar_number', 'Aadhaar number', 12), ('passport_number', 'Passport number', 9),
        ('name_as_per_aadhar', 'Name as per Aadhaar', 150), ('uan_number', 'UAN', 12), ('esi_number', 'ESI number', 10),
    )
)
EDITABLE: dict[str, ChangeField] = {spec.key: spec for spec in (*_GOVERNMENT_IDS, *(spec for spec in CHANGE_FIELDS if spec.section == BANK))}
_ID_NUMBERS = frozenset(spec.key for spec in _GOVERNMENT_IDS) - {'name_as_per_aadhar'}
# Names go into the PF and bank files as they are, so only what such a name consists of is accepted: letters (Indian scripts included),
# digits, spaces and a few marks, beginning with a letter or digit.
_NAME_TEXT_RE = re.compile(r"[^\W_](?:[^\W_]|[\u0900-\u0DFF\u200c\u200d .,'\u2019&()/-])*")
_LONGEST_ENCRYPTED = 127   # bytes: encrypted, more than this does not fit the column, and a letter of an Indian script takes three
# Says nothing about whose PAN it is: the person typing it may be anybody.
PAN_TAKEN = 'This PAN is already on the record of another employee. Please contact HR.'
REMOVE_REFUSED = 'A detail on record can be replaced here, but not removed. Ask HR to remove it.'
NOTHING_CHANGED = 'Nothing was changed.'
PAIR_NEEDED = 'Enter the account number and the IFSC code together.'
_OWN_CHANGE = 'Changed by the employee on their own profile.'


class OwnDetailsError(Exception):
    """Nothing was stored. `errors` holds one message per field; it is empty when the message is about the whole request."""

    def __init__(self, message: str, errors: dict[str, str] | None = None):
        super().__init__(message)
        self.message, self.errors = message, errors or {}


def save_own_details(employee: User, sent: dict[str, str], ip_address: str | None) -> list[str]:
    """Store what was typed and return the names of the fields that changed."""
    with transaction.atomic():
        EmployeeProfile.objects.get_or_create(user=employee)
        profile = EmployeeProfile.objects.select_for_update().get(user=employee)
        wanted = _checked(employee, profile, sent)
        _need_account_pair(profile, wanted)
        subject = Subject(employee=employee)
        read_from_document = changed_readings(subject, wanted)
        for key, value in wanted.items():
            setattr(profile, EDITABLE[key].attr, value)
        if ACCOUNT_FIELDS & wanted.keys():
            # Another account asked for earlier and still undecided (during onboarding) would replace this one when it is approved.
            profile._clear_pending_bank_change()
        profile._changed_by = employee
        profile.save()
        record_corrections(subject, read_from_document, {row.field: _OWN_CHANGE for row in read_from_document}, employee, ip_address)
        _settle_requests(employee, wanted)
        changed = sorted(wanted)
        AuditLog.objects.create(
            user=employee, action='own_ids_bank_changed', module='employees', object_id=str(employee.id),
            changes={'employee_id': employee.employee_id, 'fields': changed}, branch=employee.branch, ip_address=ip_address,
        )
    return changed


def _checked(employee: User, profile: EmployeeProfile, sent: dict[str, str]) -> dict[str, str]:
    """The values that really change, cleaned. Raises with one message per field that cannot be stored."""
    wanted, errors = {}, {}
    for key, raw in sent.items():
        spec, text, held = EDITABLE[key], (raw or '').strip(), getattr(profile, key) or ''
        if key in _ID_NUMBERS or spec.kind == KIND_IFSC:
            text = ''.join(text.split()).upper()   # often typed in groups; stored in capitals, so the same code in small letters is no change
        if not text and held:
            errors[key] = REMOVE_REFUSED
        elif text != held:
            try:
                wanted[key] = _clean(employee, profile, spec, text)
            except ProfileChangeError as exc:
                errors[key] = exc.message
    if errors:
        raise OwnDetailsError(next(iter(errors.values())), errors)
    if not wanted:
        raise OwnDetailsError(NOTHING_CHANGED)
    return wanted


def _clean(employee: User, profile: EmployeeProfile, spec: ChangeField, text: str) -> str:
    value = clean_new_value(employee, spec, text)
    if spec.key == 'pan_number':
        try:
            value = normalize_and_validate_pan(value)
        except ValueError as exc:
            raise ProfileChangeError(str(exc)) from None
        if find_conflicting_pan_profile(value, exclude_profile_pk=profile.pk):
            raise ProfileChangeError(PAN_TAKEN)
    elif spec.key in _ID_NUMBERS:
        problem = number_problem(spec.key, value)
        if problem:
            raise ProfileChangeError(problem)
    elif spec.key == 'name_as_per_aadhar' and len(value.encode()) > _LONGEST_ENCRYPTED:
        raise ProfileChangeError(f'{spec.label} is too long.')
    elif spec.kind == KIND_TEXT and not _NAME_TEXT_RE.fullmatch(value):
        raise ProfileChangeError(f"{spec.label} can only have letters, digits, spaces and . , ' & ( ) / -")
    return value


def _need_account_pair(profile: EmployeeProfile, wanted: dict) -> None:
    """Money cannot be sent to an account number without its IFSC code."""
    missing = [key for key in ACCOUNT_FIELDS if not (wanted.get(key) or getattr(profile, key))]
    if missing and ACCOUNT_FIELDS & wanted.keys():
        raise OwnDetailsError(PAIR_NEEDED, {key: PAIR_NEEDED for key in missing})


def _settle_requests(employee: User, wanted: dict) -> None:
    """HR Help requests about the same details are settled: applied later, they would put an older value over the one just saved. The account
    number and the IFSC code belong together, so a request about one of them ends with a change of the other."""
    fields = wanted.keys() | (ACCOUNT_FIELDS if ACCOUNT_FIELDS & wanted.keys() else set())
    undecided = HRHelpRequest.objects.select_for_update().filter(submitted_by=employee, change_decision='')
    for ticket in undecided.filter(Q(change_field__in=fields) | (Q(change_field='', topic='profile_correction') & ~Q(status=HR_HELP_RESOLVED))):
        spec = spec_for_key(ticket.change_field) or suggested_spec(ticket)
        if spec is None or spec.key not in fields:
            continue
        if spec.is_sensitive:
            ticket.change_new_value = mask_sensitive(ticket.change_new_value)
        ticket.change_decision = DECISION_REJECTED
        if ticket.status != HR_HELP_RESOLVED:   # one that HR resolved by hand keeps HR's own answer
            ticket.status, ticket.response, ticket.resolved_at = HR_HELP_RESOLVED, _OWN_CHANGE, timezone.now()
        ticket.save()
