"""The immutable-by-convention working state shared by the per-date summary builders."""
from __future__ import annotations

from dataclasses import dataclass

from .eligibility import NormalizedTimeline
from .grading import NormalizedEvent
from .ingest import Classified, Partition
from .pairing import PairingResult
from .types import CalculationInput


@dataclass(frozen=True)
class OpenPresenceRaw:
    """The still-open presence as of ``calculation_as_of_ms`` (capped at an eligibility boundary when one lies ahead)."""

    event: NormalizedEvent
    ends_at_ms: int | None
    cap_ms: int


@dataclass(frozen=True)
class OpenOutsideRaw:
    """Known-outside since the last closing check-out, until ``calculation_as_of_ms``."""

    event: NormalizedEvent
    cap_ms: int


@dataclass(frozen=True)
class CalculationState:
    """Everything the per-date builders read. Built once by the engine."""

    calculation_input: CalculationInput
    timeline: NormalizedTimeline | None
    as_of_ms: int
    partition: Partition
    classified: Classified
    pairing: PairingResult
    open_presence: OpenPresenceRaw | None
    open_outside: OpenOutsideRaw | None
    has_admin: bool
    verified_from_by_date: dict[str, int] | None  # None = AIRA adaptation off (reference behaviour)

    @property
    def timezone(self) -> str:
        return self.calculation_input.timezone
