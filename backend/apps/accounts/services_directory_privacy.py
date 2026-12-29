"""What the plain employee list (GET /employees/) may carry about each person.

That list feeds the employee pickers across the app. It used to return the whole onboarding profile (addresses, birth date, ESI
number, disability ...) to everyone holding employees.view, although no screen reads it from there. The profile now follows
the same permissions as the directory's own fields (services_directory_base)."""
from __future__ import annotations

from apps.accounts.models import User
from apps.accounts.services_directory_base import RECORDS, SENSITIVE
from core.permissions import has_perm

_SENSITIVE_PROFILE_KEYS = frozenset({
    'esi_number', 'name_as_per_aadhar', 'is_disabled', 'disability_type', 'disability_percentage', 'disability_certificate_number', 'passport_expiry',
})


def without_restricted_data(viewer: User, rows: list[dict]) -> list[dict]:
    """The rows with every profile value, document and uploaded file `viewer` may not see taken out."""
    can_open_records, can_see_numbers = has_perm(viewer, RECORDS), has_perm(viewer, SENSITIVE)
    if can_open_records and can_see_numbers:
        return rows
    for row in rows:
        row['profile'] = {
            key: value for key, value in (row.get('profile') or {}).items()
            if (can_see_numbers if key in _SENSITIVE_PROFILE_KEYS else can_open_records)
        }
        if not can_open_records:
            row['documents'], row['custom_file_fields'] = [], []
    return rows
