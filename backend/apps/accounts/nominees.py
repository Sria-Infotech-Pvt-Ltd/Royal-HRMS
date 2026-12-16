"""Nominee details (EmployeeNominee) — validation, saving and API.

Same architecture as previous-experience records (experience.py / views_experience.py):
records belong to the user account, so they stay through onboarding draft, submission,
send-back, resubmission and approval without being copied; HR maintains them later
from the Employee Profile.

GET/PUT /api/onboarding/nominees/              — the candidate's own, while onboarding is open.
GET     /api/employees/me/nominees/             — the signed-in employee's own (read-only).
GET/PUT /api/employees/<employee_id>/nominees/  — HR: GET needs employees.view, PUT needs
                                                  employees.edit; same employee scope as
                                                  Employee Details.
PUT bodies are {"nominees": [...], "draft": false} and replace the whole list (order =
list order). Only the nominee's full name is required, and not on draft saves; every
other field is optional and checked only when given.
"""
from __future__ import annotations

import re
from datetime import date
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_date
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from core.permissions import has_perm
from core.responses import error, get_client_ip, success

MAX_RECORDS = 10
SETTING_KEY = 'nominee_details'          # the onboarding-settings row for this section
MINOR_AGE = 18

_PHONE_RE = re.compile(r'^\+?[\d\s\-()\./]{7,20}$')     # same rule as the profile's phone fields
_TEXT_LIMITS = {'full_name': 150, 'address': 500, 'nomination_type_other': 100,
                'guardian_name': 150, 'guardian_relationship': 50}
FIELDS = ('full_name', 'relationship', 'date_of_birth', 'gender', 'phone', 'address',
          'nomination_type', 'nomination_type_other', 'percentage',
          'guardian_name', 'guardian_relationship', 'guardian_phone')
_DENIED = 'You do not have permission to perform this action.'


def _choices():
    from apps.accounts.models import EmployeeNominee, EmployeeProfile
    return {
        'relationship':    {c for c, _ in EmployeeNominee.RELATIONSHIP_CHOICES},
        'gender':          {c for c, _ in EmployeeProfile.GENDER_CHOICES},
        'nomination_type': {c for c, _ in EmployeeNominee.TYPE_CHOICES},
    }


def serialize(n) -> dict:
    return {
        'id':                    n.id,
        'full_name':             n.full_name,
        'relationship':          n.relationship,
        'date_of_birth':         n.date_of_birth.isoformat() if n.date_of_birth else None,
        'gender':                n.gender,
        'phone':                 n.phone,
        'address':               n.address,
        'nomination_type':       n.nomination_type,
        'nomination_type_other': n.nomination_type_other,
        'percentage':            f'{n.percentage:.2f}' if n.percentage is not None else None,
        'guardian_name':         n.guardian_name,
        'guardian_relationship': n.guardian_relationship,
        'guardian_phone':        n.guardian_phone,
    }


def list_records(user) -> list[dict]:
    from apps.accounts.models import EmployeeNominee
    return [serialize(n) for n in EmployeeNominee.objects.filter(user=user).order_by('order', 'id')]


def is_minor(dob: date | None, today: date | None = None) -> bool:
    if not dob:
        return False
    today = today or timezone.localdate()
    age = today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))
    return age < MINOR_AGE


def _text(raw, key, label, i, errors) -> str:
    if raw is None:
        return ''
    if not isinstance(raw, str):
        errors.append(f'Nominee {i}: {label} must be text.')
        return ''
    value = raw.strip()
    limit = _TEXT_LIMITS.get(key, 20)
    if len(value) > limit:
        errors.append(f'Nominee {i}: {label} must be at most {limit} characters.')
    return value


def _date(raw, i, errors):
    if raw in (None, ''):
        return None
    try:
        parsed = parse_date(raw) if isinstance(raw, str) else None
    except ValueError:
        parsed = None
    if parsed is None:
        errors.append(f'Nominee {i}: Date of birth must be a valid date (YYYY-MM-DD).')
        return None
    if parsed > timezone.localdate():
        errors.append(f'Nominee {i}: Date of birth cannot be in the future.')
    return parsed


def _percentage(raw, i, errors):
    if raw in (None, ''):
        return None
    try:
        value = Decimal(str(raw).strip())
    except (InvalidOperation, ValueError):
        errors.append(f'Nominee {i}: Nomination percentage must be a number.')
        return None
    if not value.is_finite() or value <= 0 or value > 100:
        errors.append(f'Nominee {i}: Nomination percentage must be greater than 0 and at most 100.')
        return None
    if value.as_tuple().exponent < -2:
        errors.append(f'Nominee {i}: Nomination percentage can have at most 2 decimal places.')
        return None
    return value.quantize(Decimal('0.01'))


def validate(records, *, draft: bool = False) -> tuple[list[dict], list[str]]:
    """(clean_records, errors). Only the full name is required (not on drafts); other
    fields are optional and validated when given. Duplicate = same name, date of birth
    and nomination type."""
    errors: list[str] = []
    if not isinstance(records, list):
        return [], ['nominees must be a list.']
    if len(records) > MAX_RECORDS:
        return [], [f'You can add at most {MAX_RECORDS} nominees.']
    choices = _choices()
    clean, seen = [], set()
    for i, raw in enumerate(records, start=1):
        if not isinstance(raw, dict):
            errors.append(f'Nominee {i}: invalid record.')
            continue
        unknown = set(raw) - set(FIELDS) - {'id'}
        if unknown:
            errors.append(f'Nominee {i}: unknown fields {", ".join(sorted(unknown))}.')
            continue
        rec = {
            'full_name':             _text(raw.get('full_name'), 'full_name', 'Full name', i, errors),
            'address':               _text(raw.get('address'), 'address', 'Address', i, errors),
            'nomination_type_other': _text(raw.get('nomination_type_other'), 'nomination_type_other',
                                           'Other nomination type', i, errors),
            'guardian_name':         _text(raw.get('guardian_name'), 'guardian_name', 'Guardian name', i, errors),
            'guardian_relationship': _text(raw.get('guardian_relationship'), 'guardian_relationship',
                                           'Guardian relationship', i, errors),
            'date_of_birth':         _date(raw.get('date_of_birth'), i, errors),
            'percentage':            _percentage(raw.get('percentage'), i, errors),
        }
        for key, label in (('relationship', 'Relationship'), ('gender', 'Gender'),
                           ('nomination_type', 'Nomination type')):
            value = _text(raw.get(key), key, label, i, errors)
            if value and value not in choices[key]:
                errors.append(f'Nominee {i}: {label} is not a valid option.')
            rec[key] = value
        for key, label in (('phone', 'Contact number'), ('guardian_phone', 'Guardian contact number')):
            value = _text(raw.get(key), key, label, i, errors)
            if value and not _PHONE_RE.match(value):
                errors.append(f'Nominee {i}: Enter a valid {label.lower()} (digits, spaces, +, -, ( ) allowed).')
            rec[key] = value
        if rec['nomination_type'] != 'other':
            rec['nomination_type_other'] = ''
        if not rec['full_name'] and not draft:
            errors.append(f'Nominee {i}: Full name is required.')
        if rec['full_name']:
            key = (rec['full_name'].lower(), rec['date_of_birth'], rec['nomination_type'])
            if key in seen:
                errors.append(f'Nominee {i}: this nominee is already added for this nomination type.')
            seen.add(key)
        clean.append(rec)
    return clean, errors


def replace_records(user, clean: list[dict]) -> list[dict]:
    from apps.accounts.models import EmployeeNominee
    with transaction.atomic():
        EmployeeNominee.objects.filter(user=user).delete()
        EmployeeNominee.objects.bulk_create([
            EmployeeNominee(user=user, order=i, **rec) for i, rec in enumerate(clean)
        ])
    return list_records(user)


def _as_stored(rec: dict) -> dict:
    out = dict(rec)
    out['date_of_birth'] = rec['date_of_birth'].isoformat() if rec.get('date_of_birth') else None
    out['percentage'] = f"{rec['percentage']:.2f}" if rec.get('percentage') is not None else None
    return out


def change_summary(before: list[dict], incoming: list, clean: list[dict], after: list[dict]) -> dict:
    """What changed, for the audit log — counts and field names only, never values.
    `incoming` (with the ids of existing nominees) and `clean` are in the same order."""
    old = {r['id']: r for r in before}
    kept_ids: set = set()
    changed: set[str] = set()
    for raw, rec in zip(incoming, clean):
        prev = old.get(raw.get('id')) if isinstance(raw, dict) else None
        if prev is None or raw['id'] in kept_ids:
            continue
        kept_ids.add(raw['id'])
        stored = _as_stored(rec)
        changed.update(f for f in FIELDS if (stored.get(f) or '') != (prev.get(f) or ''))
    return {
        'nominees_before': len(before), 'nominees_after': len(after),
        'added': len(after) - len(kept_ids), 'removed': len(old) - len(kept_ids),
        'changed_fields': sorted(changed),
    }


def submit_problem(user) -> str | None:
    """Why onboarding can't be submitted because of nominees, or None. Nominees are only
    required when the company made Nominee Details required in Onboarding Settings."""
    from apps.accounts.models import EmployeeNominee, OnboardingFieldConfig
    nominees = list(EmployeeNominee.objects.filter(user=user).values_list('full_name', flat=True))
    if any(not (name or '').strip() for name in nominees):
        return 'Please enter the full name of every nominee'
    setting = OnboardingFieldConfig.objects.filter(field_key=SETTING_KEY).first()
    if setting and setting.visible and setting.required and not nominees:
        return f'Please add at least one nominee ({setting.label})'
    return None


def _parse(request, *, allow_draft: bool):
    body = request.data
    if not isinstance(body, dict) or 'nominees' not in body or set(body) - {'nominees', 'draft'}:
        return None, 'Send {"nominees": [...]}.'
    draft = allow_draft and body.get('draft') is True
    clean, errors = validate(body['nominees'], draft=draft)
    return (None, ' '.join(errors)) if errors else (clean, '')


class OnboardingNomineeView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return success('Nominees retrieved.', data={'nominees': list_records(request.user)})

    def put(self, request):
        from apps.accounts.models import User
        from apps.accounts.views import _onboarding_locked_error
        if request.user.onboarding_status == User.ONBOARDING_COMPLETE:
            return error('Onboarding is already complete and cannot be modified.',
                         http_status=status.HTTP_403_FORBIDDEN)
        locked = _onboarding_locked_error(request.user)
        if locked:
            return locked
        clean, problem = _parse(request, allow_draft=True)
        if problem:
            return error(problem, http_status=status.HTTP_422_UNPROCESSABLE_ENTITY)
        records = replace_records(request.user, clean)
        if request.user.onboarding_status == User.ONBOARDING_PENDING:
            User.objects.filter(pk=request.user.pk).update(onboarding_status=User.ONBOARDING_DRAFT)
        return success('Nominees saved.', data={'nominees': records})


class MyNomineeView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return success('Nominees retrieved.', data={'nominees': list_records(request.user)})


class EmployeeNomineeView(APIView):
    permission_classes = [IsAuthenticated]

    @staticmethod
    def _employee(request, employee_id):
        from apps.accounts.views import _employee_out_of_branch_scope, _get_employee
        employee = _get_employee(employee_id)
        if employee is None or _employee_out_of_branch_scope(request.user, employee):
            return None
        return employee

    def get(self, request, employee_id: str):
        if not has_perm(request.user, 'employees.view'):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        employee = self._employee(request, employee_id)
        if employee is None:
            return error('Employee not found.', http_status=status.HTTP_404_NOT_FOUND)
        return success('Nominees retrieved.', data={'nominees': list_records(employee)})

    def put(self, request, employee_id: str):
        from apps.accounts.models import AuditLog
        if not has_perm(request.user, 'employees.edit'):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        employee = self._employee(request, employee_id)
        if employee is None:
            return error('Employee not found.', http_status=status.HTTP_404_NOT_FOUND)
        clean, problem = _parse(request, allow_draft=False)
        if problem:
            return error(problem, http_status=status.HTTP_422_UNPROCESSABLE_ENTITY)
        before = list_records(employee)
        records = replace_records(employee, clean)
        AuditLog.objects.create(
            user=request.user, action='employee_nominees_updated', module='employees',
            object_id=str(employee.pk),
            changes=change_summary(before, request.data['nominees'], clean, records),
            ip_address=get_client_ip(request) or None, branch=employee.branch or '',
        )
        return success('Nominees saved.', data={'nominees': records})
