"""Classification of the server's validation flags (port of ``flags.ts``).

NOT all flags are equal: informational flags describe delivery, undermining flags reduce confidence in WHEN or WHERE the
event happened or whether the employee was eligible. An unknown flag is undermining (fail safe).
"""
from __future__ import annotations

from typing import Sequence

INFORMATIONAL = 'INFORMATIONAL'
UNDERMINING = 'UNDERMINING'

_KNOWN_FLAG_CLASSES: dict[str, str] = {
    'LATE_DELIVERY': INFORMATIONAL,  # offline delivery says nothing about the detection itself
    'CLOCK_AHEAD': UNDERMINING,  # the detection TIME is doubtful
    'UNVERIFIED_OFFICE_VERSION': UNDERMINING,
    'STALE_OFFICE_VERSION': UNDERMINING,
    'LOCATION_INCONSISTENT': UNDERMINING,
    'LOW_ACCURACY': UNDERMINING,
    'UNVERIFIED_EMPLOYEE_ELIGIBILITY': UNDERMINING,
    'ELIGIBILITY_TRANSITION_NEARBY': UNDERMINING,
    'LATE_UPLOAD_AFTER_DEVICE_REVOCATION': UNDERMINING,
}

KNOWN_FLAGS: tuple[str, ...] = tuple(_KNOWN_FLAG_CLASSES)

# Flags whose ONLY cause is the detection timestamp: an administrator time correction resolves them for the EFFECTIVE event.
TIMESTAMP_FLAGS: tuple[str, ...] = ('CLOCK_AHEAD', 'ELIGIBILITY_TRANSITION_NEARBY', 'UNVERIFIED_EMPLOYEE_ELIGIBILITY')


def classify_flag(flag: str) -> str:
    """Return ``INFORMATIONAL`` or ``UNDERMINING`` for a validation flag; any unknown flag is ``UNDERMINING``."""
    return _KNOWN_FLAG_CLASSES.get(flag, UNDERMINING)


def verdict_after_time_correction(status: str, flags: Sequence[str]) -> dict[str, object]:
    """The validation verdict of an event after its timestamp was corrected.

    Timestamp-caused flags are dropped, everything else is unchanged. A FLAGGED event whose every remaining flag is informational
    (and from which at least one flag was dropped) becomes ACCEPTED again. Returns
    ``{'validation_status': str, 'validation_flags': list[str]}``.
    """
    remaining = [flag for flag in flags if flag not in TIMESTAMP_FLAGS]
    still_flagged = any(flag != 'LATE_DELIVERY' for flag in remaining)
    becomes_accepted = status == 'FLAGGED' and not still_flagged and len(remaining) < len(flags)
    return {
        'validation_status': 'ACCEPTED' if becomes_accepted else status,
        'validation_flags': remaining,
    }
