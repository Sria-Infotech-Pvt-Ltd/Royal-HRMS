"""
Finds the known details in the text of an identity or bank document. Only values that are printed in the document are returned, and only
when they pass the check of their own format, so a misread character is left out instead of being filled in wrongly.
"""
from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable
from datetime import date

PAN = re.compile(r'\b[A-Z]{3}[ABCFGHJLPT][A-Z]\d{4}[A-Z]\b')
AADHAAR = re.compile(r'(?<![\dXx])([2-9]\d{3})[ -]?(\d{4})[ -]?(\d{4})(?![ -]?\d)')   # a 16-digit virtual ID is not an Aadhaar number
IFSC = re.compile(r'\b[A-Z]{4}0[A-Z0-9]{6}\b')
PASSPORT = re.compile(r'\b[A-PR-WYZ][1-9]\d{6}\b')
ACCOUNT = re.compile(r'(?:a\s*/?\s*c|account)\s*(?:no|number|num)?\b[\s.:-]*(\d{9,18})\b', re.IGNORECASE)
EMAIL = re.compile(r'[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}')
MOBILE = re.compile(r'(?<!\d)(?:\+?91[ -]?)?([6-9]\d{9})(?!\d)')
PIN_CODE = re.compile(r'(?:pin\s*code|pin)\s*[:-]?\s*(\d{6})\b', re.IGNORECASE)
DATE = re.compile(r'\b(\d{1,2})[-/. ](\d{1,2})[-/. ](\d{4})\b')
MRZ_SECOND = re.compile(r'\b([A-Z][0-9]{7})<\d?[A-Z0-9<]{3}(\d{6})\d[MFX<](\d{6})\d')   # the country can come out as "1ND"
_DATE_LABEL = re.compile(r'date\s*of|\bdob\b', re.IGNORECASE)
_NAME = re.compile(r"[A-Za-z][A-Za-z .']{2,60}")
_NOT_A_NAME = re.compile(
    r'\b(government|govt|india|income|tax|department|permanent|account|number|card|signature|father|mother|husband|name|birth|dob|male|'
    r'female|address|authority|republic|passport|bank|branch|aadhaar|identity|enrol?ment|cancelled|payee|bearer|rupees)\b', re.IGNORECASE)

_D = ((0, 1, 2, 3, 4, 5, 6, 7, 8, 9), (1, 2, 3, 4, 0, 6, 7, 8, 9, 5), (2, 3, 4, 0, 1, 7, 8, 9, 5, 6), (3, 4, 0, 1, 2, 8, 9, 5, 6, 7),
      (4, 0, 1, 2, 3, 9, 5, 6, 7, 8), (5, 9, 8, 7, 6, 0, 4, 3, 2, 1), (6, 5, 9, 8, 7, 1, 0, 4, 3, 2), (7, 6, 5, 9, 8, 2, 1, 0, 4, 3),
      (8, 7, 6, 5, 9, 3, 2, 1, 0, 4), (9, 8, 7, 6, 5, 4, 3, 2, 1, 0))
_P = ((0, 1, 2, 3, 4, 5, 6, 7, 8, 9), (1, 5, 7, 6, 2, 8, 3, 0, 9, 4), (5, 8, 0, 3, 7, 9, 6, 1, 4, 2), (8, 9, 1, 6, 0, 4, 3, 5, 2, 7),
      (9, 4, 5, 3, 1, 2, 6, 8, 7, 0), (4, 2, 8, 6, 5, 7, 3, 9, 0, 1), (2, 7, 9, 3, 8, 0, 6, 4, 1, 5), (7, 0, 4, 6, 9, 1, 3, 2, 5, 8))


def is_aadhaar(digits: str) -> bool:
    """The last digit of an Aadhaar number is a check digit (Verhoeff), so a misread digit is noticed."""
    check = 0
    for index, digit in enumerate(reversed(digits)):
        check = _D[check][_P[index % 8][int(digit)]]
    return len(digits) == 12 and check == 0


def _iso(day: str, month: str, year: str) -> str:
    try:
        return date(int(year), int(month), int(day)).isoformat()
    except ValueError:
        return ''


def _mrz_date(digits: str, *, is_past: bool) -> str:
    """YYMMDD of a passport's machine-readable line. A birth date lies in the past, an expiry date does not go back a century."""
    year = 2000 + int(digits[:2])
    if is_past and year > date.today().year:
        year -= 100
    return _iso(digits[4:6], digits[2:4], str(year))


def _date_near(lines: list[str], label: str) -> str:
    """The date on the line of this label, or on one of the next lines. Labels that stand side by side are read as lines that follow
    each other with their dates after them, so the dates are taken in the order of the labels."""
    pattern = re.compile(label, re.IGNORECASE)
    for index, line in enumerate(lines):
        if not pattern.search(line):
            continue
        own = DATE.search(line[pattern.search(line).end():])
        if own:
            return _iso(*own.groups())
        place = 0
        while place < index and _DATE_LABEL.search(lines[index - place - 1]) and not DATE.search(lines[index - place - 1]):
            place += 1
        following = [match for later in lines[index + 1:index + 5] for match in DATE.finditer(later)]
        if len(following) > place:
            return _iso(*following[place].groups())
    return ''


def _as_name(line: str) -> str:
    text = re.sub(r'\s+', ' ', line).strip(' .:-')
    return text if _NAME.fullmatch(text) and not _NOT_A_NAME.search(text) else ''


def _value_after(lines: list[str], label: str, accept: Callable[[str], str]) -> str:
    """What follows a label on its own line ("Name: Esha") or on the next one."""
    pattern = re.compile(label, re.IGNORECASE)
    for index, line in enumerate(lines):
        found = pattern.search(line)
        if found:
            for candidate in (line[found.end():], *lines[index + 1:index + 2]):
                value = accept(candidate)
                if value:
                    return value
    return ''


def _first(pattern: re.Pattern, text: str) -> str:
    found = pattern.search(text)
    return found.group(found.lastindex or 0) if found else ''


def _pan_card(lines: list[str], text: str) -> dict:
    return {'pan_number': _first(PAN, text), 'full_name': _value_after(lines, r'^\W*name\b', _as_name), 'date_of_birth': _date_near(lines, r'birth|\bdob\b')}


def _aadhaar_number(text: str) -> str:
    return next((''.join(found) for found in AADHAAR.findall(text) if is_aadhaar(''.join(found))), '')


def _aadhaar_card(lines: list[str], text: str) -> dict:
    """The holder's name has no label: it is the line above the date of birth."""
    birth = next((index for index, line in enumerate(lines) if re.search(r'\bDOB\b|birth', line, re.IGNORECASE)), None)
    above = reversed(lines[max(0, birth - 3):birth]) if birth is not None else ()
    gender = re.search(r'\b(female|male|transgender)\b', text, re.IGNORECASE)
    return {
        'aadhaar_number': _aadhaar_number(text), 'name_as_per_aadhar': next((name for name in map(_as_name, above) if name), ''),
        'date_of_birth': _date_near(lines, r'\bDOB\b|birth'), 'gender': {'transgender': 'other'}.get(gender.group(1).lower(), gender.group(1).lower()) if gender else '',
    }


def _passport(lines: list[str], text: str) -> dict:
    line = MRZ_SECOND.search(text.replace(' ', ''))
    issue = _date_near(lines, r'date\s*of\s*issue')
    return {
        'passport_number': line.group(1) if line else _first(PASSPORT, text),
        'date_of_birth': _mrz_date(line.group(2), is_past=True) if line else _date_near(lines, r'birth'),
        'passport_expiry': _mrz_date(line.group(3), is_past=False) if line else _date_near(lines, r'expiry'),
        'passport_issue_date': issue, 'passport_place_of_issue': _value_after(lines, r'place\s*of\s*issue', _as_name).title(),
        'passport_country_of_issue': 'India' if re.search(r'republic\s*of\s*india|P<IND', text, re.IGNORECASE) else '',
    }


def _bank_document(lines: list[str], text: str) -> dict:
    return {'account_number': _first(ACCOUNT, text.replace('\n', ' ')), 'ifsc_code': _first(IFSC, text)}


def _any_document(lines: list[str], text: str) -> dict:
    """An offer letter, a CV or an unknown card: every number that can be recognised by its own format."""
    pan, aadhaar = _pan_card(lines, text), _aadhaar_number(text)
    return {**pan, 'aadhaar_number': aadhaar, 'email': _first(EMAIL, text), 'phone': _first(MOBILE, text), 'current_pin_code': _first(PIN_CODE, text)}


# Which documents can be read, and what is looked for in each. The keys are the document types of the employee's document list.
READERS: dict[str, Callable[[list[str], str], dict]] = {
    'pan_card': _pan_card, 'aadhaar_card': _aadhaar_card, 'passport_photo': _passport, 'passport': _passport,
    'bank_passbook': _bank_document, 'cancelled_cheque': _bank_document, 'other': _any_document,
}


def _cleaned(lines: list[str]) -> list[str]:
    return [line for line in (unicodedata.normalize('NFKC', raw).strip() for raw in lines) if line]


def find_fields(lines: list[str], document_type: str) -> dict[str, str]:
    """{field: value} of what this document shows. An unknown type is searched for everything."""
    readable = _cleaned(lines)
    found = READERS.get(document_type, _any_document)(readable, '\n'.join(readable))
    return {field: value for field, value in found.items() if value}
