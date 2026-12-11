"""Deterministic ordering and the pairing state machine (section 3-5 of ``engine.ts``)."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Mapping

from .eligibility import NormalizedTimeline, Segment, segments
from .grading import NormalizedEvent, min_grade, tier_of
from .types import IntervalRecord, IntervalTier, OfficeVersionGeometry


@dataclass
class Interval:
    """A constructed interval plus its eligibility segments (kept internal)."""

    kind: str  # PRESENCE | OUTSIDE
    start_ms: int
    end_ms: int
    start_event_id: str
    end_event_id: str
    tier: IntervalTier
    spans_eligibility_gap: bool
    segs: list[Segment] = field(default_factory=list)

    def to_record(self) -> IntervalRecord:
        """The public, segment-free view."""
        return IntervalRecord(
            self.kind, self.start_ms, self.end_ms, self.start_event_id, self.end_event_id, self.tier, self.spans_eligibility_gap,
        )


@dataclass
class PairingResult:
    intervals: list[Interval] = field(default_factory=list)
    unmatched_in: list[NormalizedEvent] = field(default_factory=list)
    unmatched_out: list[NormalizedEvent] = field(default_factory=list)
    repeated_in: list[NormalizedEvent] = field(default_factory=list)
    repeated_out: list[NormalizedEvent] = field(default_factory=list)
    ambiguous: list[NormalizedEvent] = field(default_factory=list)
    open_event: NormalizedEvent | None = None
    last_out: NormalizedEvent | None = None  # set ONLY by a check-out that closed an interval


def group_by_instant(considered: list[NormalizedEvent]) -> list[list[NormalizedEvent]]:
    """Sort IN PLACE by (time, id) (later per-date selections rely on this order) and group events that share an instant."""
    considered.sort(key=lambda event: (event.t, event.id))
    groups: list[list[NormalizedEvent]] = []
    for event in considered:
        if groups and groups[-1][0].t == event.t:
            groups[-1].append(event)
        else:
            groups.append([event])
    return groups


def make_compatibility_check(
    office_versions: Mapping[int, OfficeVersionGeometry] | None,
) -> Callable[[NormalizedEvent, NormalizedEvent], bool]:
    """Two events are compatible when same version, or both versions are known with identical geometry."""

    def compatible(first: NormalizedEvent, second: NormalizedEvent) -> bool:
        if first.version == second.version:
            return True
        if not office_versions:
            return False
        geometry_a = office_versions.get(first.version)
        geometry_b = office_versions.get(second.version)
        return (
            geometry_a is not None and geometry_b is not None
            and geometry_a.latitude == geometry_b.latitude and geometry_a.longitude == geometry_b.longitude
            and geometry_a.radius_meters == geometry_b.radius_meters
        )

    return compatible


class _Pairer:
    """The pairing state machine. One instance per calculation."""

    def __init__(self, timeline: NormalizedTimeline | None, compatible: Callable[[NormalizedEvent, NormalizedEvent], bool]) -> None:
        self.timeline = timeline
        self.compatible = compatible
        self.result = PairingResult()

    def _abandon_open(self) -> None:
        if self.result.open_event is not None:
            self.result.unmatched_in.append(self.result.open_event)
            self.result.open_event = None

    def _add_interval(self, kind: str, start: NormalizedEvent, end: NormalizedEvent) -> None:
        segs = segments(self.timeline, start.t, end.t)
        has_gap = any(seg.state != 'ACTIVE' for seg in segs)
        tier: IntervalTier = 'ADMIN' if start.admin or end.admin else tier_of(min_grade(start.grade, end.grade))
        if kind == 'OUTSIDE' and has_gap:
            tier = 'UNVERIFIED'  # a break straddling an eligibility change is never confirmed
        self.result.intervals.append(Interval(kind, start.t, end.t, start.id, end.id, tier, has_gap, segs))

    def _handle_check_in(self, first: NormalizedEvent) -> None:
        result = self.result
        if result.open_event is not None:
            # Repeated check-in (conservative policy): the earlier entry is NOT bridged; the interval starts at the LATER entry.
            result.repeated_in.append(first)
            result.unmatched_in.append(result.open_event)
            result.open_event = first
            return
        if result.last_out is not None and self.compatible(result.last_out, first):
            self._add_interval('OUTSIDE', result.last_out, first)
        result.last_out = None
        result.open_event = first

    def _handle_check_out(self, first: NormalizedEvent) -> None:
        result = self.result
        if result.open_event is not None and self.compatible(result.open_event, first):
            self._add_interval('PRESENCE', result.open_event, first)
            result.open_event = None
            result.last_out = first
            return
        self._abandon_open()  # an incompatible exit cannot close it
        result.unmatched_out.append(first)
        if result.last_out is not None:
            result.repeated_out.append(first)
        result.last_out = None

    def handle_group(self, group: list[NormalizedEvent]) -> None:
        """Process the events of one instant."""
        if len({event.type for event in group}) > 1:
            # Same instant, opposite transitions: the real order cannot be inferred. Nothing is paired through it.
            self.result.ambiguous.extend(group)
            self._abandon_open()
            self.result.last_out = None
            return
        first = group[0]
        for extra in group[1:]:  # same type, same instant
            (self.result.repeated_in if extra.type == 'CHECK_IN' else self.result.repeated_out).append(extra)
        if first.type == 'CHECK_IN':
            self._handle_check_in(first)
        else:
            self._handle_check_out(first)


def pair_events(
    groups: list[list[NormalizedEvent]],
    timeline: NormalizedTimeline | None,
    compatible: Callable[[NormalizedEvent, NormalizedEvent], bool],
) -> PairingResult:
    """Run the pairing state machine over the equal-timestamp groups (already in deterministic order)."""
    pairer = _Pairer(timeline, compatible)
    for group in groups:
        pairer.handle_group(group)
    return pairer.result
