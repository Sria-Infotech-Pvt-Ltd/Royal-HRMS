"""AIRA adaptation (NOT in the reference engine): daily face-verified activation.

For each local date the integration may supply the trusted server instant at which the employee's face verification activated
attendance for that day. Semantics, when ``verified_from_ms_by_date`` is supplied (even empty):

* would-be CONFIRMED presence before the activation instant, or on a date with no activation, is NOT confirmed; it is reported in
  ``pre_verification_observed_seconds`` instead (a date with presence but no activation also gets review reason
  ``NO_DAILY_VERIFICATION``);
* presence at/after the activation instant keeps its normal tier;
* a CONFIRMED outside interval counts as ``confirmed_break_seconds`` only if it starts at/after the activation instant, otherwise it
  is ``unconfirmed_outside_seconds``;
* ``first_verified_in_ms`` is the activation instant when the date has an activation and any presence at/after it.

With the mapping omitted (None) behaviour is exactly the reference's. The scalar ``verified_from_ms`` is shorthand for a mapping
holding that single instant under its own office-local date; the mapping, when present, wins. Nothing is ever fabricated.
"""
from __future__ import annotations

from .ingest import MAX_SUPPORTED_MS, is_plain_int
from .local_time import is_valid_date, local_date_of
from .types import CalculationInput, CalculationInputError


def _checked_instant(value: object) -> int:
    if not is_plain_int(value) or value <= 0 or value > MAX_SUPPORTED_MS:  # type: ignore[operator]
        raise CalculationInputError('INVALID_VERIFICATION', 'A verification instant must be a positive integer in milliseconds.')
    return value  # type: ignore[return-value]


def resolve_verified_from(calculation_input: CalculationInput) -> dict[str, int] | None:
    """The validated ``{local_date: activation_ms}`` mapping, or None when the adaptation is off."""
    mapping = calculation_input.verified_from_ms_by_date
    if mapping is not None:
        resolved: dict[str, int] = {}
        for key, value in mapping.items():
            if not is_valid_date(key):
                raise CalculationInputError('INVALID_VERIFICATION', f'"{key}" is not a valid YYYY-MM-DD date.')
            resolved[key] = _checked_instant(value)
        return resolved
    if calculation_input.verified_from_ms is None:
        return None
    instant = _checked_instant(calculation_input.verified_from_ms)
    return {local_date_of(instant, calculation_input.timezone): instant}


def split_confirmed_piece(
    piece_seconds: int, piece_start_ms: int, piece_end_ms: int, activation_ms: int | None,
) -> tuple[int, int]:
    """Split a would-be-confirmed presence piece ``[piece_start_ms, piece_end_ms)`` into ``(confirmed, pre_verification)`` seconds.

    ``piece_seconds`` is the reference's (floored) length of the piece; the two parts always sum to it. No activation = all pre.
    """
    if activation_ms is None:
        return 0, piece_seconds
    before_ms = max(0, min(piece_end_ms, activation_ms) - piece_start_ms)
    before = min(before_ms // 1000, piece_seconds)
    return piece_seconds - before, before
