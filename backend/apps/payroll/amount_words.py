"""Net pay in words, Indian style (thousand, lakh, crore), e.g. 1234567.50 -> "Rupees Twelve Lakh Thirty Four Thousand Five
Hundred Sixty Seven and Fifty Paise Only". Pure function, no Django."""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

_ONES = ['', 'One', 'Two', 'Three', 'Four', 'Five', 'Six', 'Seven', 'Eight', 'Nine', 'Ten', 'Eleven', 'Twelve', 'Thirteen',
         'Fourteen', 'Fifteen', 'Sixteen', 'Seventeen', 'Eighteen', 'Nineteen']
_TENS = ['', '', 'Twenty', 'Thirty', 'Forty', 'Fifty', 'Sixty', 'Seventy', 'Eighty', 'Ninety']


def _below_hundred(number: int) -> str:
    if number < 20:
        return _ONES[number]
    return (_TENS[number // 10] + (' ' + _ONES[number % 10] if number % 10 else '')).strip()


def _below_thousand(number: int) -> str:
    hundreds, rest = divmod(number, 100)
    parts = [f'{_ONES[hundreds]} Hundred'] if hundreds else []
    if rest:
        parts.append(_below_hundred(rest))
    return ' '.join(parts)


def integer_in_words(number: int) -> str:
    if number == 0:
        return 'Zero'
    parts = []
    crore, number = divmod(number, 10_000_000)
    lakh, number = divmod(number, 100_000)
    thousand, number = divmod(number, 1000)
    if crore:
        parts.append(f'{integer_in_words(crore)} Crore')
    if lakh:
        parts.append(f'{_below_hundred(lakh)} Lakh')
    if thousand:
        parts.append(f'{_below_hundred(thousand)} Thousand')
    if number:
        parts.append(_below_thousand(number))
    return ' '.join(parts)


def amount_in_words(amount: Decimal, currency: str = 'Rupees', minor: str = 'Paise') -> str:
    amount = Decimal(str(amount)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    sign = 'Minus ' if amount < 0 else ''
    whole, fraction = divmod(abs(amount), 1)
    paise = int((fraction * 100).to_integral_value())
    text = f'{sign}{currency} {integer_in_words(int(whole))}'
    if paise:
        text += f' and {_below_hundred(paise)} {minor}'
    return text + ' Only'
