"""Eligibility timeline helpers (port of ``eligibility_timeline.ts``)."""
from __future__ import annotations

import math
from dataclasses import dataclass

from .types import EligibilityState, EligibilityTimeline, EligibilityTransition


@dataclass
class Segment:
    """A contiguous stretch of one eligibility state, ``[start_ms, end_ms)``."""

    start_ms: int
    end_ms: int
    state: EligibilityState


@dataclass(frozen=True)
class NormalizedTimeline:
    provenance: str
    transitions: tuple[EligibilityTransition, ...]


def _is_finite_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def normalize_timeline(timeline: EligibilityTimeline | None) -> NormalizedTimeline | None:
    """A sorted copy, or None when the input cannot be trusted (it is then treated as ABSENT: everything UNKNOWN)."""
    if timeline is None or timeline.provenance not in ('PROVISIONED', 'BASELINE'):
        return None
    transitions = timeline.transitions
    if not isinstance(transitions, (list, tuple)) or len(transitions) == 0:
        return None
    for item in transitions:
        if not isinstance(item, EligibilityTransition):
            return None
        if not _is_finite_number(item.effective_at_ms) or not isinstance(item.is_active, bool):
            return None
    # sorted() is stable: equal instants keep their given order (later = newer), exactly like the reference.
    ordered = sorted(transitions, key=lambda item: item.effective_at_ms)
    return NormalizedTimeline(timeline.provenance, tuple(ordered))


def state_at(timeline: NormalizedTimeline | None, instant_ms: int) -> EligibilityState:
    """The eligibility state at an instant. A transition is effective from its timestamp, inclusive."""
    if timeline is None:
        return 'UNKNOWN'
    items = timeline.transitions
    if instant_ms < items[0].effective_at_ms:
        return 'INACTIVE' if timeline.provenance == 'PROVISIONED' else 'UNKNOWN'
    low, high = 0, len(items) - 1
    while low < high:
        middle = (low + high + 1) >> 1
        if items[middle].effective_at_ms <= instant_ms:
            low = middle
        else:
            high = middle - 1
    return 'ACTIVE' if items[low].is_active else 'INACTIVE'


def segments(timeline: NormalizedTimeline | None, from_ms: int, to_ms: int) -> list[Segment]:
    """Contiguous eligibility segments covering ``[from_ms, to_ms)``, in order."""
    if to_ms <= from_ms:
        return []
    if timeline is None:
        return [Segment(from_ms, to_ms, 'UNKNOWN')]
    cuts = sorted({item.effective_at_ms for item in timeline.transitions if from_ms < item.effective_at_ms < to_ms})
    points = [from_ms, *cuts, to_ms]
    output: list[Segment] = []
    for index in range(len(points) - 1):
        state = state_at(timeline, points[index])
        if output and output[-1].state == state:
            output[-1].end_ms = points[index + 1]
        else:
            output.append(Segment(points[index], points[index + 1], state))
    return output
