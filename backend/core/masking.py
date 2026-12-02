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
