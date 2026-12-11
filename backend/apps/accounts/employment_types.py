"""Canonical employment types and tolerant matching of free-text input (imports, API clients)."""
from __future__ import annotations

import re

from django.db.models import Q

from apps.accounts.models import User

# Alias (lower-case, letters only) -> canonical User.EMPLOYMENT_TYPE_* value.
_ALIASES = {
    'permanent': User.EMPLOYMENT_TYPE_PERMANENT, 'fulltime': User.EMPLOYMENT_TYPE_PERMANENT,
    'regular': User.EMPLOYMENT_TYPE_PERMANENT, 'employee': User.EMPLOYMENT_TYPE_PERMANENT,
    'contract': User.EMPLOYMENT_TYPE_CONTRACT, 'contractor': User.EMPLOYMENT_TYPE_CONTRACT,
    'contractual': User.EMPLOYMENT_TYPE_CONTRACT, 'fixedterm': User.EMPLOYMENT_TYPE_CONTRACT,
    'freelancer': User.EMPLOYMENT_TYPE_FREELANCER, 'freelance': User.EMPLOYMENT_TYPE_FREELANCER,
    'consultant': User.EMPLOYMENT_TYPE_CONSULTANT, 'consulting': User.EMPLOYMENT_TYPE_CONSULTANT,
    'parttime': User.EMPLOYMENT_TYPE_PART_TIME,
    'temporary': User.EMPLOYMENT_TYPE_TEMPORARY, 'temp': User.EMPLOYMENT_TYPE_TEMPORARY,
    'intern': User.EMPLOYMENT_TYPE_INTERN, 'internship': User.EMPLOYMENT_TYPE_INTERN,
    'trainee': User.EMPLOYMENT_TYPE_INTERN,
}

VALID_EMPLOYMENT_TYPES = [value for value, _label in User.EMPLOYMENT_TYPE_CHOICES]


def normalize_employment_type(raw: object) -> str | None:
    """Return the canonical employment type for `raw` ("full time", "PERMANENT", "Part time"...), or None."""
    key = re.sub(r'[^a-z]', '', str(raw or '').lower())
    return _ALIASES.get(key)


def invalid_employment_type_message() -> str:
    return f'Employment type must be one of: {", ".join(VALID_EMPLOYMENT_TYPES)}.'


# The Employee Directory's Employee Type filter (?employee_type=): one employment type, or this value for the employees with none.
UNASSIGNED_EMPLOYMENT_TYPE = 'unassigned'
EMPLOYMENT_TYPE_FILTER_VALUES = [*VALID_EMPLOYMENT_TYPES, UNASSIGNED_EMPLOYMENT_TYPE]


def employment_type_filter_q(value: str) -> Q | None:
    """The employees of one employment type (an exact canonical value: every write path stores one), or for 'unassigned' those
    whose type is blank or not a recognised one, so every employee is reachable through exactly one choice. None for any other
    value, which the caller refuses."""
    if value == UNASSIGNED_EMPLOYMENT_TYPE:
        return ~Q(employee_type__in=VALID_EMPLOYMENT_TYPES)
    if value in VALID_EMPLOYMENT_TYPES:
        return Q(employee_type=value)
    return None


def invalid_employment_type_filter_message() -> str:
    return f'employee_type must be one of: {", ".join(EMPLOYMENT_TYPE_FILTER_VALUES)}.'
