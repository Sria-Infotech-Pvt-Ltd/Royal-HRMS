"""Office-local calendar helpers (port of ``local_time.ts``) built on ``zoneinfo``. Pure and deterministic."""
from __future__ import annotations

import re
from datetime import date as calendar_date
from datetime import datetime, timedelta, timezone as utc_timezone
from functools import lru_cache
from zoneinfo import ZoneInfo

from .types import CalculationInputError

_DATE_PATTERN = re.compile(r'[0-9]{4}-[0-9]{2}-[0-9]{2}')
_MILLISECONDS_PER_HOUR = 3_600_000


@lru_cache(maxsize=None)
def _zone(timezone_name: str) -> ZoneInfo:
    """The cached zone for an IANA name; an unknown name is an input error."""
    try:
        return ZoneInfo(timezone_name)
    except (KeyError, ValueError, OSError) as error:  # ZoneInfoNotFoundError is a KeyError
        raise CalculationInputError('INVALID_TIMEZONE', f'Unknown timezone "{timezone_name}".') from error


def assert_timezone(timezone_name: object) -> None:
    """Raise ``CalculationInputError('INVALID_TIMEZONE')`` unless the value is a known IANA zone name."""
    if not isinstance(timezone_name, str) or len(timezone_name) == 0:
        raise CalculationInputError('INVALID_TIMEZONE', 'A timezone is required.')
    _zone(timezone_name)


def local_date_of(instant_ms: int, timezone_name: str) -> str:
    """The office-local calendar date (``YYYY-MM-DD``) of an instant."""
    zone = _zone(timezone_name)
    try:
        moment = datetime.fromtimestamp(instant_ms // 1000, tz=zone)
    except (OverflowError, ValueError, OSError) as error:
        raise CalculationInputError('INVALID_DATES', 'The instant is outside the supported calendar range.') from error
    return f'{moment.year:04d}-{moment.month:02d}-{moment.day:02d}'


def is_valid_date(value: object) -> bool:
    """True for a real calendar date written exactly ``YYYY-MM-DD``."""
    if not isinstance(value, str) or _DATE_PATTERN.fullmatch(value) is None:
        return False
    year, month, day = (int(part) for part in value.split('-'))
    try:
        calendar_date(year, month, day)
    except ValueError:
        return False
    return True


def next_date(value: str) -> str:
    """The calendar date after ``value`` (``YYYY-MM-DD``)."""
    year, month, day = (int(part) for part in value.split('-'))
    following = calendar_date(year, month, day) + timedelta(days=1)
    return f'{following.year:04d}-{following.month:02d}-{following.day:02d}'


@lru_cache(maxsize=None)
def day_start_ms(value: str, timezone_name: str) -> int:
    """The first instant of a local date: the smallest instant whose local date is >= ``value`` (handles DST and odd offsets)."""
    year, month, day = (int(part) for part in value.split('-'))
    centre = int(datetime(year, month, day, tzinfo=utc_timezone.utc).timestamp()) * 1000
    low = (centre - 36 * _MILLISECONDS_PER_HOUR) // 1000
    high = (centre + 36 * _MILLISECONDS_PER_HOUR) // 1000
    while low < high:
        middle = (low + high) // 2
        if local_date_of(middle * 1000, timezone_name) >= value:
            high = middle
        else:
            low = middle + 1
    return low * 1000


def day_bounds(value: str, timezone_name: str) -> tuple[int, int]:
    """``(start_ms, end_ms)`` of a local date; the end is the start of the next local date."""
    return day_start_ms(value, timezone_name), day_start_ms(next_date(value), timezone_name)
