"""Effective-dated EPF / EPS / EDLI statutory rules.

A payroll period is calculated with the rules in force on each of its days, never with one value for every period: a
period that straddles a change (September 2026) is split into segments, one per rule, and each segment uses its own
ceilings (services_pf_calculation). Changing a rule never touches payslips already calculated: they keep the figures
they were calculated with (EmployeePayslip.calculation_details records the rule used).

Every value below is statutory data. The list in .claude/skills/india-payroll-statutory/SKILL.md names each one with its
source; a practising chartered accountant must confirm them before go-live (CLAUDE.md house rules 1 and 4).
"""
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

STANDARD_PF_RATE = Decimal('12.00')
# Establishments notified under the EPF scheme's reduced-rate provision (fewer than 20 employees, or a notified industry)
# contribute 10%. Any other rate is refused (services_pf_config).
REDUCED_PF_RATE = Decimal('10.00')
ALLOWED_PF_RATES = (STANDARD_PF_RATE, REDUCED_PF_RATE)


@dataclass(frozen=True)
class PfStatutoryRule:
    """One period of the statutory EPF and EDLI wage ceilings. The EPS rate, EDLI rate and admin charge come from
    PayrollSettings (company-wide, already configurable); the ceilings are the effective-dated part. The EPS (pension) wage
    ceiling is a separate dated company setting (DEFAULT_EPS_WAGE_CEILINGS below, EpsWageCeilingRevision)."""

    effective_from: date
    wage_ceiling: Decimal          # EPF contribution and coverage ceiling, per month
    edli_wage_ceiling: Decimal     # EDLI wages, per month
    source: str

    def as_dict(self) -> dict:
        return {
            'effective_from': self.effective_from.isoformat(),
            'wage_ceiling': str(self.wage_ceiling),
            'edli_wage_ceiling': str(self.edli_wage_ceiling),
            'source': self.source,
        }


# Oldest first. The first rule also covers any earlier date (payroll is not calculated for periods before it).
PF_STATUTORY_RULES = (
    PfStatutoryRule(
        effective_from=date(2001, 6, 1),
        wage_ceiling=Decimal('6500.00'), edli_wage_ceiling=Decimal('6500.00'),
        source='EPF ceiling Rs 6,500 from 1 June 2001 (TO VERIFY with a chartered accountant)',
    ),
    PfStatutoryRule(
        effective_from=date(2014, 9, 1),
        wage_ceiling=Decimal('15000.00'), edli_wage_ceiling=Decimal('15000.00'),
        source='EPF ceiling Rs 15,000 from 1 September 2014 (TO VERIFY with a chartered accountant)',
    ),
    PfStatutoryRule(
        effective_from=date(2026, 9, 17),
        wage_ceiling=Decimal('25000.00'), edli_wage_ceiling=Decimal('25000.00'),
        source=(
            'S.O. 5109(E) dated 17 September 2026 under the Code on Social Security, 2020: ceiling Rs 25,000 from '
            '17 September 2026 (secondary sources; confirm against the gazette and EPFO circular)'
        ),
    ),
)


# The EPS (pension) wage ceiling, kept separate from the PF wage ceiling: EPS = min(PF wages, EPS ceiling) x EPS rate.
# It is a dated company setting (Payroll Configuration; EpsWageCeilingRevision, seeded with these values by migration
# 0055); these defaults apply where nothing is stored. Raising the PF cap to Rs 25,000 (17 Sep 2026) does not change it
# (company decision, 22 Dec 2026; TO VERIFY with a chartered accountant). (effective_from, ceiling), oldest first.
DEFAULT_EPS_WAGE_CEILINGS = (
    (date(2001, 6, 1), Decimal('6500.00')),
    (date(2014, 9, 1), Decimal('15000.00')),
)


def eps_ceiling_on(day: date, ceilings=None) -> tuple:
    """(effective_from, ceiling) of the EPS wage ceiling in force on `day`; the first one also covers earlier dates."""
    ceilings = ceilings or DEFAULT_EPS_WAGE_CEILINGS
    current = ceilings[0]
    for entry in ceilings:
        if entry[0] <= day:
            current = entry
    return current


def rule_on(day: date) -> PfStatutoryRule:
    """The rule in force on `day`."""
    current = PF_STATUTORY_RULES[0]
    for rule in PF_STATUTORY_RULES:
        if rule.effective_from <= day:
            current = rule
    return current


@dataclass(frozen=True)
class RuleSegment:
    """A run of consecutive days of a payroll period that share one rule."""

    start: date
    end: date
    rule: PfStatutoryRule

    @property
    def days(self) -> int:
        return (self.end - self.start).days + 1


def rule_segments(period_start: date, period_end: date) -> list[RuleSegment]:
    """The payroll period split at every rule change inside it: one segment for an ordinary month, two for September 2026
    (1 to 16 September at Rs 15,000, 17 to 30 September at Rs 25,000)."""
    segments = []
    start = period_start
    for rule in PF_STATUTORY_RULES:
        if period_start < rule.effective_from <= period_end:
            segments.append(RuleSegment(start, rule.effective_from - timedelta(days=1), rule_on(start)))
            start = rule.effective_from
    segments.append(RuleSegment(start, period_end, rule_on(start)))
    return segments


def overlap_days(segment: RuleSegment, window_start: date, window_end: date) -> int:
    """Days of `segment` inside the employed window [window_start, window_end] (0 when they do not meet)."""
    first = max(segment.start, window_start)
    last = min(segment.end, window_end)
    return max(0, (last - first).days + 1)
