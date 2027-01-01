"""The payroll calculation engine: one employee, one period, from CTC to net pay.

    monthly CTC      = annual CTC / 12;  monthly fixed CTC = (annual CTC - annual variable pay) / 12
    monthly fixed CTC = gross earnings (as in Frappe HR: employer contributions are paid on top, never out of CTC)
    gross earnings   = basic + HRA + DA + every other earning (services_ctc_earnings)
    employee deductions = employee PF + VPF + employee ESI + PT + TDS + employee LWF + other authorized deductions
    net pay          = gross earnings - employee deductions + net adjustments
Employer contributions (EPF, EPS, ESI, LWF, gratuity provision) are a company cost on top of CTC and are never deducted
from net pay. ESI is worked out on the ESI wages (services_statutory_wages.esi_wages).

CompanyPolicy (which contributions are paid out of CTC) is fixed at EMPLOYER_COSTS_ON_TOP; the switches that once
changed it were removed (Payroll Configuration and the company code PF override). The pool solver below still accepts a
policy, so with nothing included it converges at once: the earnings pool is the CTC. Amounts are Decimal throughout;
earnings round to paise, PF/EPS to the nearest rupee, ESI up to the next rupee.

This is the only place pay is calculated: the payroll run (engine/legacy.py), the CTC preview and payslips all use it.
"""
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP, Decimal

from apps.payroll.services_ctc_earnings import resolve_earnings
from apps.payroll.services_pf_calculation import PfSettings, calculate_pf, money, round_rupee
from apps.payroll.services_statutory_wages import EarningLine, esi_wages, gratuity_wages, statutory_wages

ZERO = Decimal('0')
PAISA = Decimal('0.01')
RECONCILIATION_TOLERANCE = Decimal('1.00')   # per month: rupee rounding of PF / ESI
# .2: employer contributions always on top of CTC; ESI on ESI wages. .3: EPS on the separate EPS wage ceiling.
CALCULATION_VERSION = '2026.12.3'
_MAX_ITERATIONS = 60
_CONVERGED = Decimal('0.0001')


def to_paise(amount) -> Decimal:
    return Decimal(amount).quantize(PAISA, rounding=ROUND_HALF_UP)


def _dec(value) -> Decimal:
    return Decimal(str(value))


def esi_round(amount) -> Decimal:
    """ESI contributions are rounded up to the next rupee."""
    return Decimal(amount).quantize(Decimal('1'), rounding=ROUND_CEILING)


@dataclass(frozen=True)
class CompanyPolicy:
    """Which employer contributions are paid out of CTC. Always none (EMPLOYER_COSTS_ON_TOP), as in Frappe HR."""

    employer_pf: bool = False
    employer_esi: bool = False
    gratuity: bool = False
    edli_admin: bool = False

    def as_dict(self) -> dict:
        return {
            'employer_pf': self.employer_pf, 'employer_esi': self.employer_esi,
            'gratuity': self.gratuity, 'edli_admin': self.edli_admin,
        }


EMPLOYER_COSTS_ON_TOP = CompanyPolicy()


@dataclass
class EngineInputs:
    annual_ctc: Decimal
    annual_variable_pay: Decimal
    components: list
    policy: CompanyPolicy
    pf: PfSettings
    period_start: date
    period_end: date
    employed_start: date
    employed_end: date
    statutory: object = None
    gratuity_rate: Decimal = Decimal('4.81')
    overrides: dict | None = None
    salary_effective_from: date = date.min
    is_metro: bool = False
    legacy_pf_basis: str = ''
    esi_covered_earlier: bool = False
    total_working_days: int = 26

    @property
    def monthly_ctc(self) -> Decimal:
        return Decimal(self.annual_ctc) / 12

    @property
    def monthly_fixed_ctc(self) -> Decimal:
        return (Decimal(self.annual_ctc) - Decimal(self.annual_variable_pay or 0)) / 12

    @property
    def period_days(self) -> int:
        return (self.period_end - self.period_start).days + 1

    @property
    def proration(self) -> Decimal:
        if self.employed_end < self.employed_start:
            return ZERO
        return Decimal((self.employed_end - self.employed_start).days + 1) / Decimal(self.period_days)


@dataclass
class EmployerCosts:
    pf: object
    esi_employer: Decimal
    esi_employee: Decimal
    esi_note: str
    gratuity: Decimal
    wages: object
    esi_wage: Decimal = ZERO   # the base of the ESI contributions (services_statutory_wages.esi_wages)

    def included(self, policy: CompanyPolicy) -> Decimal:
        total = ZERO
        if policy.employer_pf:
            total += self.pf.employer_total
        if policy.employer_esi:
            total += self.esi_employer
        if policy.gratuity:
            total += self.gratuity
        if policy.edli_admin:
            total += self.pf.edli + self.pf.admin
        return total


def earning_lines(resolved) -> list[EarningLine]:
    return [
        EarningLine(line.name, line.amount, line.treatment, line.is_basic, line.is_da, line.is_hra)
        for line in resolved.earnings
    ]


def employer_costs(resolved, inputs: EngineInputs, *, full_month: bool) -> EmployerCosts:
    """Statutory contributions on `resolved` earnings. full_month: the CTC solve (the whole period employed, no
    proration); otherwise the actual period, with the employed window."""
    wages = statutory_wages(earning_lines(resolved), inputs.period_end, inputs.legacy_pf_basis)
    start, end = (inputs.period_start, inputs.period_end) if full_month else (inputs.employed_start, inputs.employed_end)
    factor = Decimal('1') if full_month else inputs.proration
    full_month_wages = wages.wages if full_month else (wages.wages / factor if factor else ZERO)
    pf = calculate_pf(full_month_wages, inputs.period_start, inputs.period_end, start, end, inputs.pf)
    esi_wage = esi_wages(wages, resolved.gross, inputs.period_end)
    esi_employer, esi_employee, esi_note = _esi(esi_wage, resolved.gross / factor if factor else ZERO, inputs)
    gratuity = round_rupee(gratuity_wages(wages, inputs.period_end) * Decimal(inputs.gratuity_rate) / 100)
    return EmployerCosts(pf, esi_employer, esi_employee, esi_note, gratuity, wages, esi_wage)


def _esi(esi_wage: Decimal, full_month_gross: Decimal, inputs: EngineInputs):
    """(employer, employee, note). Coverage is decided on the full-month gross; the contributions are on the ESI wages."""
    statutory = inputs.statutory
    if statutory is None:
        return ZERO, ZERO, 'No statutory configuration for this company code\'s state.'
    if not statutory.esi_applicable:
        return ZERO, ZERO, f'ESI is switched off for {statutory.state.name}.'
    ceiling = _dec(statutory.esi_wage_ceiling)
    if full_month_gross > ceiling and not inputs.esi_covered_earlier:
        return ZERO, ZERO, f'Gross {money(full_month_gross)} is above the ESI ceiling of {money(ceiling)}.'
    employer = esi_round(esi_wage * _dec(statutory.esi_employer_rate) / 100)
    days_paid = max(Decimal('1'), Decimal(inputs.total_working_days))
    if esi_wage / days_paid > _dec(statutory.esi_daily_wage_exemption_threshold):
        return employer, esi_round(esi_wage * _dec(statutory.esi_employee_rate) / 100), ''
    return employer, ZERO, 'Daily wage at or below the ESI exemption limit: no employee share (employer share due).'


def solve_earnings_pool(inputs: EngineInputs):
    """(pool, resolved earnings, full-month employer costs) such that pool + included contributions = fixed CTC."""
    ctc = inputs.monthly_fixed_ctc
    pool = ctc
    resolved = costs = None
    for _ in range(_MAX_ITERATIONS):
        resolved = _resolve(inputs, pool)
        costs = employer_costs(resolved, inputs, full_month=True)
        new_pool = max(ZERO, ctc - costs.included(inputs.policy))
        if abs(new_pool - pool) <= _CONVERGED:
            pool = new_pool
            break
        pool = new_pool
    resolved = _resolve(inputs, pool)
    _round_lines(resolved)
    costs = employer_costs(resolved, inputs, full_month=True)
    if resolved.has_balance:
        resolved, costs = _absorb_residual(inputs, resolved, costs)
    return pool, resolved, costs


def _resolve(inputs: EngineInputs, pool: Decimal):
    return resolve_earnings(
        inputs.components, pool, ctc=inputs.monthly_fixed_ctc, overrides=inputs.overrides,
        salary_effective_from=inputs.salary_effective_from,
        is_metro=inputs.is_metro,
    )


def unrounded_earnings(inputs: EngineInputs) -> dict[str, Decimal]:
    """A full month's earnings by component name, before rounding to paise: for annual figures (services_ctc_preview)."""
    return {line.name: line.amount for line in _resolve(inputs, inputs.monthly_fixed_ctc).earnings}


def _round_lines(resolved) -> None:
    for line in resolved.earnings + resolved.deductions:
        line.amount = to_paise(line.amount)


def _absorb_residual(inputs, resolved, costs):
    """Sets the balancing component, to the paisa, so earnings + included contributions equal the fixed CTC.

    The contributions are rounded to the rupee, so they move in steps as the balance moves, and nudging the balance by the
    residual can overshoot and oscillate. Instead the balance is the largest amount at which earnings + contributions do
    not exceed the CTC, found by bisection over paise. At most a rupee's step stays unallocated, inside the tolerance."""
    balances = [line for line in resolved.earnings if line.is_balance]
    others = resolved.gross - sum((line.amount for line in balances), ZERO)
    # The monthly CTC as shown, to the paisa: 11,00,000 / 12 = 91,666.666... balances to 91,666.67, not one paisa short.
    target = to_paise(inputs.monthly_fixed_ctc)

    def total_at(paise: int):
        _set_balance(balances, Decimal(paise) / 100)
        found = employer_costs(resolved, inputs, full_month=True)
        return others + Decimal(paise) / 100 + found.included(inputs.policy), found

    low, high = 0, int((max(ZERO, target - others) * 100).to_integral_value(rounding=ROUND_FLOOR))
    while low < high:
        middle = (low + high + 1) // 2
        if total_at(middle)[0] <= target:
            low = middle
        else:
            high = middle - 1
    return resolved, total_at(low)[1]


def _set_balance(balances, total: Decimal) -> None:
    """Shares `total` between the balancing components to the paisa (the first takes any odd paisa)."""
    share = (total / len(balances)).quantize(Decimal('0.01'), rounding=ROUND_FLOOR)
    for line in balances:
        line.amount = share
    balances[0].amount += total - share * len(balances)


def reconciliation(inputs: EngineInputs, resolved, costs) -> dict:
    included = costs.included(inputs.policy)
    monthly_fixed = to_paise(inputs.monthly_fixed_ctc)   # the monthly CTC as shown and balanced to
    difference = monthly_fixed - resolved.gross - included
    return {
        'monthly_fixed_ctc': money(monthly_fixed),
        'gross_earnings': money(resolved.gross),
        'included_employer_contributions': money(included),
        'difference': money(difference),
        'reconciled': abs(difference) <= RECONCILIATION_TOLERANCE,
    }
