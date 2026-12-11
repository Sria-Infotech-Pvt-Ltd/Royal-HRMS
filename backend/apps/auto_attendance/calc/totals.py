"""Per-date duration totals from the constructed intervals (the first half of the per-date loop of ``engine.ts``).

Includes the AIRA daily-verification adaptation (see ``verification.py``); with ``verified_from_by_date`` None it is the reference.
"""
from __future__ import annotations

from dataclasses import dataclass

from .pairing import Interval
from .state import CalculationState
from .verification import split_confirmed_piece


@dataclass
class DateTotals:
    confirmed: int = 0
    observed: int = 0
    unverified: int = 0
    ineligible_presence: int = 0
    carried_confirmed: int = 0
    breaks: int = 0
    unconfirmed_outside: int = 0
    gaps: int = 0
    admin_presence: int = 0
    admin_break: int = 0
    pre_verification: int = 0
    touches: bool = False
    has_presence_after_activation: bool = False


@dataclass(frozen=True)
class DateFrame:
    """One local date: its bounds, its attendance window and (adaptation) its activation instant."""

    date: str
    start_ms: int
    end_ms: int
    window_start: int | None
    window_end: int | None
    activation_ms: int | None
    adaptation_on: bool

    def overlap(self, first_ms: int, second_ms: int) -> int:
        """Milliseconds of ``[first_ms, second_ms)`` lying inside this date."""
        return max(0, min(second_ms, self.end_ms) - max(first_ms, self.start_ms))

    def overlap_window(self, first_ms: int, second_ms: int) -> int:
        """Milliseconds of ``[first_ms, second_ms)`` lying inside the attendance window (0 for an empty window)."""
        if self.window_start is None or self.window_end is None or not self.window_start < self.window_end:
            return 0
        return max(0, min(second_ms, self.window_end) - max(first_ms, self.window_start))


def attendance_window(state: CalculationState, start_ms: int, end_ms: int) -> tuple[int | None, int | None]:
    """The date's ATTENDANCE WINDOW: earliest to latest moment of presence (any tier, completed or open) inside the date."""
    window_start: int | None = None
    window_end: int | None = None
    spans = [(iv.start_ms, iv.end_ms) for iv in state.pairing.intervals if iv.kind == 'PRESENCE']
    for first, second in spans:
        if max(0, min(second, end_ms) - max(first, start_ms)) > 0:
            lo, hi = max(first, start_ms), min(second, end_ms)
            window_start = lo if window_start is None else min(window_start, lo)
            window_end = hi if window_end is None else max(window_end, hi)
    open_presence = state.open_presence
    if open_presence is not None and open_presence.event.t < end_ms and open_presence.cap_ms > start_ms:
        lo, hi = max(open_presence.event.t, start_ms), min(open_presence.cap_ms, end_ms)
        window_start = lo if window_start is None else min(window_start, lo)
        window_end = hi if window_end is None else max(window_end, hi)
    return window_start, window_end


def _add_outside(totals: DateTotals, interval: Interval, frame: DateFrame) -> None:
    piece = frame.overlap_window(interval.start_ms, interval.end_ms) // 1000
    starts_after_activation = frame.activation_ms is not None and interval.start_ms >= frame.activation_ms
    if interval.tier == 'CONFIRMED' and not interval.spans_eligibility_gap:
        if not frame.adaptation_on or starts_after_activation:
            totals.breaks += piece
        else:
            totals.unconfirmed_outside += piece
    elif interval.tier == 'ADMIN' and not interval.spans_eligibility_gap:
        totals.breaks += piece
        totals.admin_break += piece
    else:
        totals.unconfirmed_outside += piece


def _add_confirmed(totals: DateTotals, interval: Interval, piece: int, bounds: tuple[int, int], frame: DateFrame) -> None:
    """Add a would-be-confirmed piece, diverting any not-yet-verified part (adaptation only)."""
    if frame.adaptation_on:
        confirmed, pre = split_confirmed_piece(piece, bounds[0], bounds[1], frame.activation_ms)
    else:
        confirmed, pre = piece, 0
    totals.confirmed += confirmed
    totals.pre_verification += pre
    if interval.start_ms < frame.start_ms:
        totals.carried_confirmed += confirmed


def _add_presence(totals: DateTotals, interval: Interval, frame: DateFrame) -> None:
    totals.touches = True
    if interval.spans_eligibility_gap:
        totals.gaps += 1
    after_gap = False
    for seg in interval.segs:
        piece = frame.overlap(seg.start_ms, seg.end_ms) // 1000
        if seg.state != 'ACTIVE':
            after_gap = True
        if frame.activation_ms is not None and seg.state != 'INACTIVE':
            if frame.overlap(max(seg.start_ms, frame.activation_ms), seg.end_ms) > 0:
                totals.has_presence_after_activation = True
        if piece == 0:
            continue
        if seg.state == 'INACTIVE':
            totals.ineligible_presence += piece
        elif seg.state == 'UNKNOWN' or after_gap:  # presence after a gap is not established by any event inside that period
            totals.unverified += piece
        elif interval.tier == 'ADMIN':
            totals.admin_presence += piece  # never added to verified presence
        elif interval.tier == 'CONFIRMED':
            bounds = (max(seg.start_ms, frame.start_ms), min(seg.end_ms, frame.end_ms))
            _add_confirmed(totals, interval, piece, bounds, frame)
        elif interval.tier == 'OBSERVED':
            totals.observed += piece
        else:
            totals.unverified += piece


def accumulate_totals(state: CalculationState, frame: DateFrame) -> DateTotals:
    """Sum every interval's contribution to one date."""
    totals = DateTotals()
    for interval in state.pairing.intervals:
        if interval.kind == 'OUTSIDE':
            _add_outside(totals, interval, frame)
        elif frame.overlap(interval.start_ms, interval.end_ms) > 0:
            _add_presence(totals, interval, frame)
    return totals
