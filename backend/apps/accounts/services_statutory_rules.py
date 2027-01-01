"""
Format rules of the optional and mandatory statutory numbers, in one place for the employee record and the hire wizard. An empty value is
always acceptable here: which numbers are mandatory is decided by the form.
"""
from __future__ import annotations

import re
from collections.abc import Mapping

from core.masking import is_masked

# [0-9], not \d: \d also takes the digits of other scripts, which no bank or government office accepts.
_RULES = {
    'aadhaar_number': (re.compile(r'[0-9]{12}'), 'Aadhaar must be exactly 12 digits.'),
    'uan_number': (re.compile(r'[0-9]{12}'), 'UAN must be 12 digits'),
    'esi_number': (re.compile(r'[0-9]{10}'), 'ESI number must be exactly 10 digits.'),
    'passport_number': (re.compile(r'[A-Za-z0-9]{6,9}'), 'Enter a valid passport number (6 to 9 letters and digits).'),
    'account_number': (re.compile(r'[0-9]{9,18}'), 'Account number must be between 9 and 18 digits.'),
}
HIDDEN_TEXT_REFUSED = 'This is the hidden form of the number. Type the full number to change it.'
EXPIRY_BEFORE_ISSUE = 'Passport expiry must be after the issue date.'


def number_problem(field: str, value) -> str | None:
    """Why this number cannot be stored, or None."""
    text = str(value or '').strip()
    if not text:
        return None
    if is_masked(text):
        return HIDDEN_TEXT_REFUSED
    pattern, message = _RULES[field]
    return None if pattern.fullmatch(text) else message


def passport_dates_problem(issued, expires) -> str | None:
    """Both dates as 'YYYY-MM-DD' text or date objects; checked only when both are known."""
    return EXPIRY_BEFORE_ISSUE if issued and expires and str(expires) <= str(issued) else None


def statutory_problems(values: Mapping) -> dict[str, str]:
    found = {field: number_problem(field, values.get(field)) for field in _RULES}
    found['passport_expiry'] = passport_dates_problem(values.get('passport_issue_date'), values.get('passport_expiry'))
    return {field: message for field, message in found.items() if message}
