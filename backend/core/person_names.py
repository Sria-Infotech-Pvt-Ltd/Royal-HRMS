"""People's names follow one convention everywhere: each word starts with a capital letter, then small letters.

    "RAVI KUMAR" / "ravi kumar" / "  ravi   kumar " -> "Ravi Kumar"
    "d'souza" -> "D'Souza", "mary-jane" -> "Mary-Jane", "k.ravi" -> "K.Ravi"

Applied when a record is saved (pre_save) to every field in PERSON_NAME_FIELDS, so every way in (screens, the API, imports,
the admin site) gets the same result. Left alone on purpose:
- names that must match a document exactly: name as per Aadhaar, bank account holder, name on an ID document;
- names recorded at a point in time: click-to-accept signatures, password-change history, interviewer name on feedback,
  salary-transfer rows.

A word typed in mixed case ("McDonald", "DSouza") is kept as typed, short words with no vowel ("KV", "SRK") are initials and
stay in capitals, a short word typed in capitals inside a name that is not all capitals ("Ravi AK") is kept, and scripts
with no capital letters (Hindi, Telugu, ...) are unchanged.
"""
import re

from django.apps import apps
from django.db.models.signals import pre_save

# Model label -> the fields on it that hold a person's name.
PERSON_NAME_FIELDS: dict[str, tuple[str, ...]] = {
    'accounts.User':                     ('full_name',),
    'accounts.EmployeeProfile':          ('middle_name', 'display_name', 'father_name', 'mother_name', 'emergency_name'),
    'accounts.FamilyMember':             ('name', 'first_name', 'last_name'),
    'accounts.EmergencyContact':         ('name',),
    'accounts.CompanyDirector':          ('name',),
    'accounts.Company':                  ('signatory_full_name',),
    'platform_core.AuthorisedSignatory': ('full_name',),
    'recruitment.Candidate':             ('name',),
    'recruitment.CandidateProfile':      ('name',),
}

# Words with one fixed written form: salutations, common short forms, Roman numerals.
_FIXED_WORDS = {word.lower(): word for word in ('Mr', 'Mrs', 'Ms', 'Dr', 'Md', 'Mohd', 'Jr', 'Sr', 'II', 'III', 'IV')}
_VOWELS = frozenset('aeiou')
_MAX_INITIALS_LENGTH = 3
# Split a word at hyphens, apostrophes and full stops, keeping them, so each part gets its own capital letter.
_PART_SEPARATORS = re.compile(r"([-'.’])")


def format_person_name(value):
    """Return the name with each word capitalised; anything that is not a string comes back unchanged."""
    if not isinstance(value, str):
        return value
    # Typed with Caps Lock on: every word gets formatted. Otherwise a short word in capitals ("Ravi AK") was meant that way.
    is_all_caps = any(char.isupper() for char in value) and not any(char.islower() for char in value)
    return ' '.join(_format_word(word, keep_short_capitals=not is_all_caps) for word in value.split())


def _format_word(word: str, keep_short_capitals: bool) -> str:
    has_upper = any(char.isupper() for char in word)
    has_lower = any(char.islower() for char in word)
    if has_upper == has_lower:
        # Either no letters with a case (digits, Indian scripts) or typed deliberately in mixed case ("McDonald").
        return word
    bare = word.rstrip('.')
    fixed = _FIXED_WORDS.get(bare.lower())
    if fixed:
        return fixed + word[len(bare):]
    if _is_initials(bare) or (keep_short_capitals and has_upper and _is_short(bare)):
        return word.upper()
    return ''.join(part[:1].upper() + part[1:].lower() for part in _PART_SEPARATORS.split(word))


def _is_initials(bare: str) -> bool:
    """'KV', 'srk', 'K.V' are initials: up to three letters, no vowel, nothing but letters and full stops."""
    return _is_short(bare) and not _VOWELS.intersection(bare.lower())


def _is_short(bare: str) -> bool:
    """Up to three letters, nothing but letters and full stops."""
    letters = bare.replace('.', '')
    return 0 < len(letters) <= _MAX_INITIALS_LENGTH and letters.isalpha()


def _format_name_fields(sender, instance, raw=False, update_fields=None, **kwargs):
    if raw:  # loading fixtures: keep the data exactly as stored
        return
    for field in PERSON_NAME_FIELDS.get(sender._meta.label, ()):
        if update_fields is not None and field not in update_fields:
            continue
        value = getattr(instance, field, None)
        formatted = format_person_name(value)
        if formatted != value:
            setattr(instance, field, formatted)


def connect_person_name_formatting() -> None:
    """Called once from AccountsConfig.ready(), when every app's models are loaded."""
    for label in PERSON_NAME_FIELDS:
        pre_save.connect(_format_name_fields, sender=apps.get_model(label), dispatch_uid=f'person-name-format:{label}')
