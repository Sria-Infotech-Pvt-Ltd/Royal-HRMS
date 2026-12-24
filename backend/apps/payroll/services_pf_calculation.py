"""EPF, EPS, VPF, EDLI and EPF admin charges for one employee and one payroll period.

    contribution base = sum over the period's rule segments of min(segment PF wages, segment ceiling)
    employee PF       = base x employee rate          employer total PF = base x employer rate (= employee PF at 12%)
    pensionable wages = min(PF wages, EPS wage ceiling, base)
    employer EPS      = pensionable wages x EPS rate  employer EPF      = employer total PF - employer EPS

Segment PF wages are the month's statutory wages times the days employed in the segment over the days in the period; a
segment's ceiling is the monthly ceiling times the segment's days over the days in the period. An ordinary month is one
segment (a mid-month joiner's wages are prorated, the ceiling is not). September 2026 is two: 1-16 September at the
Rs 15,000 ceiling and 17-30 September at Rs 25,000, each on a 30-day basis, consolidated into one monthly figure.
The EPS wage ceiling is a separate dated setting (services_pf_rules.DEFAULT_EPS_WAGE_CEILINGS, 15,000 by default), not the
PF ceiling: 16,000 of PF wages gives EPS 8.33% of 15,000 = 1,250 and EPF 1,920 - 1,250 = 670.

Employer EPS is carved out of the employer's total, never added on top. Contributions are rounded to the nearest rupee.
A zero result always carries the reason (`zero_reason` / `zero_message`).
"""
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from apps.payroll.services_pf_rules import DEFAULT_EPS_WAGE_CEILINGS, eps_ceiling_on, overlap_days, rule_segments

ZERO = Decimal('0')
SUPERANNUATION_AGE = 58

BASIS_STATUTORY = 'statutory'
BASIS_HIGHER_WAGES = 'higher_wages'

MEMBER = 'member'
EXCLUDED_EMPLOYEE = 'excluded'

EPS_ELIGIBLE = 'eligible'
EPS_INELIGIBLE_WAGES = 'ineligible_wages'
EPS_INELIGIBLE_OTHER = 'ineligible_other'


def round_rupee(amount: Decimal) -> Decimal:
    return Decimal(amount).quantize(Decimal('1'), rounding=ROUND_HALF_UP)


def money(amount: Decimal) -> str:
    return str(Decimal(amount).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))


@dataclass
class PfSettings:
    """Everything the calculation needs, already resolved from the system defaults, the company, the company code and
    the employee (services_pf_config)."""

    applicable: bool = True
    exemption_reason: str = ''
    employee_rate: Decimal = Decimal('12.00')
    employer_rate: Decimal = Decimal('12.00')
    contribution_basis: str = BASIS_STATUTORY
    higher_wage_ceiling: Decimal | None = None
    eps_rate: Decimal = Decimal('8.33')
    eps_wage_ceilings: tuple = DEFAULT_EPS_WAGE_CEILINGS   # ((effective_from, ceiling), ...), oldest first
    edli_rate: Decimal = Decimal('0.50')
    admin_rate: Decimal = Decimal('0.50')
    vpf_rate: Decimal = ZERO
    membership: str = MEMBER
    eps_status: str = EPS_ELIGIBLE
    eps_on_higher_wages: bool = False
    date_of_joining: date | None = None
    date_of_birth: date | None = None
    sources: dict = field(default_factory=dict)


@dataclass
class PfResult:
    contribution_base: Decimal = ZERO
    eps_wages: Decimal = ZERO
    edli_wages: Decimal = ZERO
    employee_pf: Decimal = ZERO
    vpf: Decimal = ZERO
    employer_total: Decimal = ZERO
    employer_eps: Decimal = ZERO
    employer_epf: Decimal = ZERO
    edli: Decimal = ZERO
    admin: Decimal = ZERO
    zero_reason: str = ''
    zero_message: str = ''
    notes: list = field(default_factory=list)
    segments: list = field(default_factory=list)

    def as_dict(self, settings: PfSettings, full_month_pf_wages: Decimal) -> dict:
        return {
            'pf_wages': money(full_month_pf_wages),
            'contribution_basis': settings.contribution_basis,
            'employee_rate': str(settings.employee_rate),
            'employer_rate': str(settings.employer_rate),
            'eps_rate': str(settings.eps_rate),
            'vpf_rate': str(settings.vpf_rate),
            'membership': settings.membership,
            'eps_status': settings.eps_status,
            'contribution_base': money(self.contribution_base),
            'eps_wages': money(self.eps_wages),
            'edli_wages': money(self.edli_wages),
            'segments': self.segments,
            'zero_reason': self.zero_reason,
            'zero_message': self.zero_message,
            'notes': self.notes,
            'sources': settings.sources,
        }


def _age_on(born: date, day: date) -> int:
    return day.year - born.year - ((day.month, day.day) < (born.month, born.day))


def _eps_applies(settings: PfSettings, segment, full_month_wages: Decimal) -> tuple[bool, str]:
    """Whether employer EPS is due in this segment, and why not when it is not."""
    if settings.date_of_birth and _age_on(settings.date_of_birth, segment.start) >= SUPERANNUATION_AGE:
        return False, 'EPS stops at age 58: the whole employer share goes to EPF.'
    if settings.eps_status == EPS_ELIGIBLE:
        return True, ''
    if settings.eps_status == EPS_INELIGIBLE_WAGES:
        joined = settings.date_of_joining
        # A pension ceiling raised after the employee joined is a new test date: wages within the new ceiling bring them
        # into EPS from the day it took effect (EPFO, September 2026).
        ceiling_from, ceiling = eps_ceiling_on(segment.start, settings.eps_wage_ceilings)
        if joined and ceiling_from > joined and full_month_wages <= ceiling:
            return True, ''
        return False, 'Not an EPS member: joined with wages above the pension ceiling.'
    return False, 'Not an EPS member (employee setting).'


def _zero(reason: str, message: str) -> PfResult:
    return PfResult(zero_reason=reason, zero_message=message)


def calculate_pf(full_month_pf_wages: Decimal, period_start: date, period_end: date,
                 employed_start: date, employed_end: date, settings: PfSettings) -> PfResult:
    """PF for one period. `full_month_pf_wages` is the full month's statutory wages, before proration."""
    wages = Decimal(full_month_pf_wages)
    if not settings.applicable:
        return _zero('company_code_exempt', settings.exemption_reason or 'PF does not apply to this company code.')
    if wages <= 0:
        return _zero('no_pf_wages', 'No PF wages this month.')
    if employed_end < employed_start:
        return _zero('no_employed_days', 'Not employed during this period.')

    period_days = Decimal((period_end - period_start).days + 1)
    result = PfResult()
    excluded_message = ''
    for segment in rule_segments(period_start, period_end):
        excluded_message = _add_segment(result, segment, wages, period_days, employed_start, employed_end, settings) \
            or excluded_message
    if len(result.segments) > 1:
        result.notes.append('This period spans a statutory ceiling change: each part uses its own ceiling.')
    if result.contribution_base <= 0:
        if excluded_message:
            return _with_zero(result, 'excluded_employee', excluded_message)
        return _with_zero(result, 'no_employed_days', 'Not employed during this period.')
    _apply_rates(result, settings)
    return result


def _with_zero(result: PfResult, reason: str, message: str) -> PfResult:
    result.zero_reason, result.zero_message = reason, message
    result.contribution_base = result.eps_wages = result.edli_wages = ZERO
    return result


def _add_segment(result, segment, wages, period_days, employed_start, employed_end, settings) -> str:
    """Adds one segment's wages to `result`; returns the exclusion message when the employee is not covered in it."""
    days = overlap_days(segment, employed_start, employed_end)
    share = Decimal(segment.days) / period_days
    row = {
        'from': segment.start.isoformat(), 'to': segment.end.isoformat(), 'days_employed': days,
        'wage_ceiling': str(segment.rule.wage_ceiling),
        'pension_wage_ceiling': str(eps_ceiling_on(segment.start, settings.eps_wage_ceilings)[1]),
        'rule_effective_from': segment.rule.effective_from.isoformat(), 'rule_source': segment.rule.source,
    }
    result.segments.append(row)
    if days == 0:
        row.update(covered=False, pf_wages='0.00', contribution_base='0.00', eps_wages='0.00')
        return ''
    segment_wages = wages * Decimal(days) / period_days
    covered = settings.membership == MEMBER or wages <= segment.rule.wage_ceiling
    if not covered:
        row.update(covered=False, pf_wages=money(segment_wages), contribution_base='0.00', eps_wages='0.00')
        return (
            f'Not a PF member: PF wages {money(wages)} exceed the {segment.rule.wage_ceiling} ceiling '
            '(excluded employee).'
        )
    base = _segment_base(segment_wages, segment, share, settings)
    eps_due, eps_note = _eps_applies(settings, segment, wages)
    eps = ZERO
    if eps_due:
        eps = base if (settings.eps_on_higher_wages and settings.contribution_basis == BASIS_HIGHER_WAGES) else \
            min(segment_wages, _pension_cap(segment, period_days, settings), base)
    elif eps_note and eps_note not in result.notes:
        result.notes.append(eps_note)
    edli = min(segment_wages, segment.rule.edli_wage_ceiling * share)
    result.contribution_base += base
    result.eps_wages += eps
    result.edli_wages += edli
    row.update(covered=True, pf_wages=money(segment_wages), contribution_base=money(base), eps_wages=money(eps))
    return ''


def _pension_cap(segment, period_days: Decimal, settings: PfSettings) -> Decimal:
    """The EPS wage ceiling over `segment`, weighted by days like the PF ceiling: a ceiling change inside the segment
    splits it (with no change: the monthly ceiling x the segment's days / the period's days)."""
    ceilings = settings.eps_wage_ceilings
    changes = [day for day, _ in ceilings or DEFAULT_EPS_WAGE_CEILINGS if segment.start < day <= segment.end]
    starts = [segment.start, *changes]
    ends = [day - timedelta(days=1) for day in changes] + [segment.end]
    total = sum(
        (eps_ceiling_on(start, ceilings)[1] * Decimal((end - start).days + 1) for start, end in zip(starts, ends)), ZERO,
    )
    return total / period_days


def _segment_base(segment_wages, segment, share, settings) -> Decimal:
    if settings.contribution_basis == BASIS_HIGHER_WAGES:
        if settings.higher_wage_ceiling:
            return min(segment_wages, settings.higher_wage_ceiling * share)
        return segment_wages
    return min(segment_wages, segment.rule.wage_ceiling * share)


def _apply_rates(result: PfResult, settings: PfSettings) -> None:
    base = result.contribution_base
    result.employee_pf = round_rupee(base * settings.employee_rate / 100)
    result.vpf = round_rupee(base * settings.vpf_rate / 100) if settings.vpf_rate else ZERO
    result.employer_total = round_rupee(base * settings.employer_rate / 100)
    result.employer_eps = min(round_rupee(result.eps_wages * settings.eps_rate / 100), result.employer_total)
    result.employer_epf = result.employer_total - result.employer_eps
    result.edli = round_rupee(result.edli_wages * settings.edli_rate / 100)
    result.admin = round_rupee(base * settings.admin_rate / 100)
