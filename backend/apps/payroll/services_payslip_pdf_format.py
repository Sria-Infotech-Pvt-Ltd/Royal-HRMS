"""Text formatting for the payslip PDF: rupee amounts in Indian digit grouping, the amount in words, dates in the company's
configured format, day counts and masked identifiers.

Pure functions. Nothing here reads the database or recalculates a payroll figure: each one only changes how a stored value is
written on the page.
"""
import re
from decimal import ROUND_HALF_UP, Decimal

PAISE = Decimal('0.01')
RUPEE_SIGN = '₹'

# Company.date_format choices, as strftime patterns. An unknown value falls back to the app's default (DD-MM-YYYY).
_DATE_PATTERNS = {
    'DD-MM-YYYY': '%d-%m-%Y',
    'MM-DD-YYYY': '%m-%d-%Y',
    'YYYY-MM-DD': '%Y-%m-%d',
    'DD/MM/YYYY': '%d/%m/%Y',
}
DEFAULT_DATE_FORMAT = 'DD-MM-YYYY'


def to_amount(value) -> Decimal:
    """A stored amount as a Decimal at paise precision. Columns are already stored at 2 decimals; the JSON component maps
    (other_earnings / other_deductions) hold floats, which are read through str() so 1234.5 stays 1234.50, not a binary
    approximation."""
    return Decimal(str(value if value is not None else 0)).quantize(PAISE, rounding=ROUND_HALF_UP)


def _group_indian(whole: int) -> str:
    """12345678 -> '1,23,45,678': the last three digits, then groups of two (lakh, crore)."""
    digits = str(whole)
    if len(digits) <= 3:
        return digits
    head, tail = digits[:-3], digits[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    if head:
        groups.insert(0, head)
    return ','.join(groups) + ',' + tail


def format_inr(value, *, with_symbol: bool = True) -> str:
    """'₹1,23,456.78' (or '1,23,456.78' for a table column whose heading already says ₹). Negative amounts keep their sign."""
    amount = to_amount(value)
    whole = int(abs(amount))
    paise = int((abs(amount) - whole) * 100)
    text = f'{_group_indian(whole)}.{paise:02d}'
    if with_symbol:
        text = f'{RUPEE_SIGN}{text}'
    return f'-{text}' if amount < 0 else text


# ─── Amount in words, Indian numbering ───────────────────────────────────────

_ONES = [
    '', 'One', 'Two', 'Three', 'Four', 'Five', 'Six', 'Seven', 'Eight', 'Nine',
    'Ten', 'Eleven', 'Twelve', 'Thirteen', 'Fourteen', 'Fifteen', 'Sixteen',
    'Seventeen', 'Eighteen', 'Nineteen',
]
_TENS = ['', '', 'Twenty', 'Thirty', 'Forty', 'Fifty', 'Sixty', 'Seventy', 'Eighty', 'Ninety']


def _below_hundred(number: int) -> str:
    if number < 20:
        return _ONES[number]
    return _TENS[number // 10] + (f'-{_ONES[number % 10]}' if number % 10 else '')


def _below_thousand(number: int) -> str:
    parts = []
    if number >= 100:
        parts.append(f'{_ONES[number // 100]} Hundred')
        number %= 100
    if number:
        parts.append(_below_hundred(number))
    return ' '.join(parts)


def _whole_number_words(number: int) -> str:
    """Crore / lakh / thousand / hundred. A crore count of 100 or more is itself written in Indian numbering."""
    crore, rest = divmod(number, 10_000_000)
    lakh, rest = divmod(rest, 100_000)
    thousand, rest = divmod(rest, 1_000)
    groups = []
    if crore:
        groups.append(f'{_whole_number_words(crore)} Crore')
    if lakh:
        groups.append(f'{_below_hundred(lakh)} Lakh')
    if thousand:
        groups.append(f'{_below_hundred(thousand)} Thousand')
    if rest:
        groups.append(_below_thousand(rest))
    return ' '.join(groups)


def amount_in_words(value) -> str:
    """'Rupees One Lakh Twenty-Eight Thousand Four Hundred Fifty and Fifty Paise Only', from the same stored amount that is
    printed in figures, so the two can never disagree. Paise are written out instead of being dropped."""
    amount = to_amount(value)
    rupees = int(abs(amount))
    paise = int((abs(amount) - rupees) * 100)
    text = f'Rupees {_whole_number_words(rupees) or "Zero"}'
    if paise:
        text += f' and {_below_hundred(paise)} Paise'
    text += ' Only'
    return f'Minus {text}' if amount < 0 else text


# ─── Dates, days and identifiers ─────────────────────────────────────────────

def format_date(value, date_format: str = DEFAULT_DATE_FORMAT) -> str:
    if not value:
        return ''
    return value.strftime(_DATE_PATTERNS.get(date_format, _DATE_PATTERNS[DEFAULT_DATE_FORMAT]))


def format_long_date(value) -> str:
    """'30 October 2026': unambiguous whatever the company's numeric date format, for the payslip's header."""
    return f'{value.day} {value:%B %Y}' if value else ''


def format_days(value) -> str:
    """26 -> '26', 1.5 -> '1.5': attendance days as people write them, without trailing zeros."""
    days = Decimal(str(value if value is not None else 0))
    if days == days.to_integral_value():
        return str(int(days))
    return f'{days.normalize():f}'


def format_day_count(value) -> str:
    """26 -> '26.00', 1.5 -> '1.50': paid and loss-of-pay days, which can be fractional, always to two decimals."""
    return f'{Decimal(str(value if value is not None else 0)).quantize(PAISE, rounding=ROUND_HALF_UP):f}'


def mask_identifier(value, visible: int = 4) -> str:
    """'XXXX1234': only the last four characters of a bank account or PAN. The X prefix has a fixed length, so the mask
    does not reveal how long the number is. A value of four characters or fewer is not shown at all."""
    text = re.sub(r'\s+', '', str(value or ''))
    if len(text) <= visible:
        return ''
    return 'XXXX' + text[-visible:]
