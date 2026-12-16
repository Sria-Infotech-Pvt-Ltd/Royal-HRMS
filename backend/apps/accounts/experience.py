"""Previous-experience records (EmployeeExperience) — validation, saving and
the link to EmployeeProfile's single previous-employer fields.

The records are the source of truth. The first record is mirrored into
EmployeeProfile.previous_employer / previous_designation / leaving_reason so
existing rules that read those fields (onboarding required fields, the
fresher exemption, HR review screens) behave exactly as before. In the other
direction, a write to those single fields through an older path updates the
first record (signals.on_employee_profile_saved).
"""
from __future__ import annotations

from datetime import date

from django.db import transaction
from django.utils.dateparse import parse_date

MAX_RECORDS = 20
MAX_TEXT = 200
MAX_REASON = 2000

_PROFILE_FIELDS = ('previous_employer', 'previous_designation', 'leaving_reason')


def serialize(record) -> dict:
    return {
        'id':             record.id,
        'employer':       record.employer,
        'designation':    record.designation,
        'from_date':      record.from_date.isoformat() if record.from_date else None,
        'to_date':        record.to_date.isoformat() if record.to_date else None,
        'leaving_reason': record.leaving_reason,
    }


def list_records(user) -> list[dict]:
    from apps.accounts.models import EmployeeExperience
    return [serialize(r) for r in EmployeeExperience.objects.filter(user=user).order_by('order', 'id')]


def _text(raw, label: str, limit: int, errors: list, index: int) -> str:
    if raw is None:
        return ''
    if not isinstance(raw, str):
        errors.append(f'Experience {index}: {label} must be text.')
        return ''
    value = raw.strip()
    if len(value) > limit:
        errors.append(f'Experience {index}: {label} must be at most {limit} characters.')
    return value


def _date(raw, label: str, errors: list, index: int):
    if raw in (None, ''):
        return None
    try:
        parsed = parse_date(raw) if isinstance(raw, str) else None
    except ValueError:               # well-formed but impossible, e.g. month 13
        parsed = None
    if parsed is None:
        errors.append(f'Experience {index}: {label} must be a valid date (YYYY-MM-DD).')
        return None
    if parsed > date.today():
        errors.append(f'Experience {index}: {label} cannot be in the future.')
    return parsed


def validate(records) -> tuple[list[dict], list[str]]:
    """Returns (clean_records, errors). A record needs an employer; dates are
    optional but must be real, not in the future, and From before To."""
    errors: list[str] = []
    if not isinstance(records, list):
        return [], ['experiences must be a list.']
    if len(records) > MAX_RECORDS:
        return [], [f'You can add at most {MAX_RECORDS} previous experience records.']
    clean = []
    for i, raw in enumerate(records, start=1):
        if not isinstance(raw, dict):
            errors.append(f'Experience {i}: invalid record.')
            continue
        unknown = set(raw) - {'id', 'employer', 'designation', 'from_date', 'to_date', 'leaving_reason'}
        if unknown:
            errors.append(f'Experience {i}: unknown fields {", ".join(sorted(unknown))}.')
            continue
        employer    = _text(raw.get('employer'), 'Employer', MAX_TEXT, errors, i)
        designation = _text(raw.get('designation'), 'Designation', MAX_TEXT, errors, i)
        reason      = _text(raw.get('leaving_reason'), 'Reason for leaving', MAX_REASON, errors, i)
        from_date   = _date(raw.get('from_date'), 'From date', errors, i)
        to_date     = _date(raw.get('to_date'), 'To date', errors, i)
        if not employer:
            errors.append(f'Experience {i}: Employer is required.')
        if from_date and to_date and from_date > to_date:
            errors.append(f'Experience {i}: From date must be on or before To date.')
        clean.append({'employer': employer, 'designation': designation, 'from_date': from_date,
                      'to_date': to_date, 'leaving_reason': reason})
    return clean, errors


def _mirror_to_profile(user, first: dict | None) -> None:
    from apps.accounts.models import EmployeeProfile
    values = {
        'previous_employer':    (first or {}).get('employer', ''),
        'previous_designation': (first or {}).get('designation', ''),
        'leaving_reason':       (first or {}).get('leaving_reason', ''),
    }
    # update(), not save(): must not re-enter the post_save sync.
    if not EmployeeProfile.objects.filter(user=user).update(**values) and first:
        EmployeeProfile.objects.create(user=user, **values)


def replace_records(user, clean: list[dict]) -> list[dict]:
    """Replace all of a user's records with `clean` (already validated)."""
    from apps.accounts.models import EmployeeExperience
    with transaction.atomic():
        EmployeeExperience.objects.filter(user=user).delete()
        EmployeeExperience.objects.bulk_create([
            EmployeeExperience(user=user, order=i, **rec) for i, rec in enumerate(clean)
        ])
        _mirror_to_profile(user, clean[0] if clean else None)
    return list_records(user)


def sync_first_record_from_profile(profile) -> None:
    """Profile single fields written elsewhere -> first record. No-op when
    they already match (the normal case, including the experience API's own
    mirror writes)."""
    from apps.accounts.models import EmployeeExperience
    employer    = (profile.previous_employer or '').strip()
    designation = (profile.previous_designation or '').strip()
    reason      = (profile.leaving_reason or '').strip()
    with transaction.atomic():
        records = list(EmployeeExperience.objects.filter(user_id=profile.user_id).order_by('order', 'id')[:2])
        first = records[0] if records else None
        if not (employer or designation or reason):
            # Cleared through an old path: drop the first record only when it
            # is the only one, so a multi-record history is never wiped.
            if first and len(records) == 1:
                first.delete()
            return
        if first is None:
            EmployeeExperience.objects.create(user_id=profile.user_id, order=0, employer=employer,
                                              designation=designation, leaving_reason=reason)
            return
        if (first.employer, first.designation, first.leaving_reason) != (employer or first.employer, designation, reason):
            first.employer = employer or first.employer
            first.designation = designation
            first.leaving_reason = reason
            first.save(update_fields=['employer', 'designation', 'leaving_reason', 'updated_at'])
