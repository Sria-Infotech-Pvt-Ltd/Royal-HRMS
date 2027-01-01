"""Masking for values shown on screen: enough to recognise the person, never the full address."""


def mask_email(address: str) -> str:
    """'rahul.sharma@example.com' -> 'r***@example.com'; blank stays blank."""
    local, separator, domain = (address or '').partition('@')
    if not separator or not local:
        return ''
    return f'{local[0]}***@{domain}'


def mask_account(number: str) -> str:
    """'123456789012' -> '********9012': only the last four digits of a bank account number are ever shown on screen or in logs."""
    digits = (number or '').strip()
    if not digits:
        return ''
    return '*' * max(0, len(digits) - 4) + digits[-4:]


HIDDEN = '••••'
_MIN_LENGTH_FOR_LAST_FOUR = 6   # with less, the last four characters would be almost the whole number
_AADHAAR_LENGTH = 12


def mask_last_four(number: str) -> str:
    """'ABCDE1234F' -> '••••234F'; blank stays blank. For PAN, passport, UAN, PF and bank account numbers."""
    text = (number or '').strip()
    if not text:
        return ''
    return HIDDEN + text[-4:] if len(text) >= _MIN_LENGTH_FOR_LAST_FOUR else HIDDEN


def mask_aadhaar(number: str) -> str:
    """'123456789012' -> 'XXXX XXXX 9012'; blank stays blank."""
    digits = (number or '').strip()
    if not digits:
        return ''
    return f'XXXX XXXX {digits[-4:]}' if len(digits) >= _AADHAAR_LENGTH else 'XXXX XXXX XXXX'


def is_masked(value) -> bool:
    """True for a number in its hidden form. Such a text is only for the screen and must never be stored as the number."""
    text = str(value or '')
    return '•' in text or '*' in text or text.upper().startswith('XXXX')
