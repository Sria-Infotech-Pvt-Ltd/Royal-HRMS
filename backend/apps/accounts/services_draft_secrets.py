"""
The identity and account numbers inside a hire draft (HireAction.draft_data).

They are stored encrypted, sent to the screen only in their hidden form ("••••234F", "XXXX XXXX 9012"), and a hidden form that comes
back is never stored: it means "unchanged". The full number is returned only by the reveal action, which is written to the audit log.
"""
from __future__ import annotations

from apps.accounts.services_employment_defaults import with_default_terms
from apps.accounts.services_statutory_rules import HIDDEN_TEXT_REFUSED
from core.encrypted_fields import open_text, seal_text
from core.masking import is_masked, mask_aadhaar, mask_last_four

_SEALED = 'enc:'
_MASKS = {
    'pan_number': mask_last_four, 'aadhaar_number': mask_aadhaar, 'passport_number': mask_last_four, 'uan_number': mask_last_four,
    'account_number': mask_last_four,
}
SECRET_FIELDS = frozenset(_MASKS)
# A number that is not complete yet is not shown again: its last four characters would not be the real ones.
_COMPLETE_LENGTH = {'pan_number': 10, 'aadhaar_number': 12, 'uan_number': 12}


def _opened(value):
    if isinstance(value, str) and value.startswith(_SEALED):
        return open_text(value[len(_SEALED):]) or ''
    return value   # a draft from before the numbers were encrypted


def open_draft(draft: dict | None) -> dict:
    """The draft with its real numbers, for the server only."""
    return {field: _opened(value) if field in SECRET_FIELDS else value for field, value in (draft or {}).items()}


def seal_draft(data: dict) -> dict:
    """The values as they are stored: numbers encrypted, everything else unchanged."""
    return {
        field: f'{_SEALED}{seal_text(str(value))}' if field in SECRET_FIELDS and value not in (None, '') else value
        for field, value in data.items()
    }


def masked_value(field: str, value) -> str:
    text = str(value or '').strip()
    return _MASKS[field](text) if len(text) >= _COMPLETE_LENGTH.get(field, 1) else ''


def shown_draft(draft: dict | None) -> dict:
    """The draft as the wizard may see it: default terms filled in, numbers hidden."""
    opened = with_default_terms(open_draft(draft))
    return {field: masked_value(field, value) if field in SECRET_FIELDS else value for field, value in opened.items()}


def drop_hidden_numbers(data: dict, draft: dict | None) -> tuple[dict, dict[str, str]]:
    """(values to store, {field: message}). A number sent back in the hidden form the screen was given is unchanged and left out;
    any other hidden text is refused, so a real number is never overwritten by its mask."""
    kept, refused = dict(data), {}
    stored = open_draft(draft)
    for field in SECRET_FIELDS & set(data):
        if is_masked(data[field]):
            kept.pop(field)
            if data[field] != masked_value(field, stored.get(field)):
                refused[field] = HIDDEN_TEXT_REFUSED
    return kept, refused
