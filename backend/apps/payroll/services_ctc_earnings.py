"""A salary structure's monthly earnings.

Two amounts drive it: the monthly fixed CTC, and the "earnings pool", which is that CTC less the employer contributions the
company pays out of CTC (services_ctc_breakdown solves for it). Components are worked out in dependency order whatever
their display order:
  1. % of CTC (of the monthly fixed CTC itself: 40% of a 30,000 CTC is 12,000), fixed monthly and fixed annual (/12);
  2. % of Basic and metro HRA, once Basic is known;
  3. % of Basic + DA, once DA is known;
  4. % of Gross: with a balancing component the gross is the whole pool; without one it is the other earnings grossed up
     (gross = other earnings / (1 - total % of Gross));
  5. balancing components share what is left of the pool. A negative remainder is an error, never a negative amount.
Only a balancing component absorbs the employer contributions included in CTC: without one, a structure whose earnings
already use the whole CTC over-allocates it, which services_payroll_issues reports as an error.
An override recorded for the employee (EmployeeSalaryConfig.earnings_override) replaces a component's amount.
"""
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from apps.payroll.models import SalaryComponent
from apps.payroll.services_statutory_wages import EXCLUDED, wage_treatment_of

ZERO = Decimal('0')
_BASIC_NAMES = frozenset({'basic'})
_DA_NAMES = frozenset({'da', 'dearness allowance'})
_LEGACY_OVERRIDE_KEYS = {
    'basic': 'basic', 'dearness allowance': 'da', 'da': 'da', 'hra': 'hra', 'conveyance allowance': 'conv',
    'medical allowance': 'med', 'leave travel allowance': 'lta',
}
_INDEPENDENT = (SalaryComponent.CALC_PCT_CTC, SalaryComponent.CALC_FIXED, SalaryComponent.CALC_FIXED_ANNUAL)
_NEEDS_BASIC = (SalaryComponent.CALC_PCT_BASIC, SalaryComponent.CALC_METRO_HRA)
_NEEDS_BASIC_DA = (SalaryComponent.CALC_PCT_BASIC_DA,)


@dataclass
class ResolvedLine:
    name: str
    code: str
    amount: Decimal
    component_type: str
    calculation_type: str
    treatment: str
    is_taxable: bool
    order: int
    is_balance: bool = False

    @property
    def key(self) -> str:
        return self.name.strip().casefold()

    @property
    def is_basic(self) -> bool:
        return self.key in _BASIC_NAMES or (self.code or '').casefold() == 'basic'

    @property
    def is_da(self) -> bool:
        return self.key in _DA_NAMES or (self.code or '').casefold() == 'da'

    @property
    def is_hra(self) -> bool:
        return self.key == 'hra'

    @property
    def is_deduction(self) -> bool:
        return self.component_type == SalaryComponent.TYPE_DEDUCTION


@dataclass
class ResolvedEarnings:
    earnings: list = field(default_factory=list)
    deductions: list = field(default_factory=list)
    issues: list = field(default_factory=list)
    has_balance: bool = False

    @property
    def gross(self) -> Decimal:
        return sum((line.amount for line in self.earnings), ZERO)


def _line(component) -> ResolvedLine:
    return ResolvedLine(
        name=component.name, code=getattr(component, 'code', '') or '', amount=ZERO,
        component_type=component.component_type, calculation_type=component.calculation_type,
        treatment=wage_treatment_of(component), is_taxable=getattr(component, 'is_taxable', True),
        order=getattr(component, 'order', 0) or 0,
        is_balance=component.calculation_type == SalaryComponent.CALC_BALANCE_CTC,
    )


def _override(component, overrides: dict, salary_effective_from: date):
    """The employee's recorded override for this component, unless the component was reset after it was recorded."""
    if not overrides:
        return None
    key = None
    for candidate in (str(getattr(component, 'id', '')), getattr(component, 'code', None)):
        if candidate and candidate in overrides:
            key = candidate
            break
    if key is None:
        key = _LEGACY_OVERRIDE_KEYS.get(component.name.strip().casefold())
        if key not in overrides:
            return None
    reset_date = getattr(component, 'effective_from', None)
    if getattr(component, 'reset_override', False) and reset_date and salary_effective_from < reset_date:
        return None
    return Decimal(str(overrides[key]))


def _formula(component, ctc: Decimal, basic: Decimal, da: Decimal, is_metro: bool) -> Decimal:
    value = Decimal(str(component.value))
    calc = component.calculation_type
    if calc == SalaryComponent.CALC_PCT_CTC:
        return ctc * value / 100
    if calc == SalaryComponent.CALC_FIXED_ANNUAL:
        return value / 12
    if calc == SalaryComponent.CALC_PCT_BASIC:
        return basic * value / 100
    if calc == SalaryComponent.CALC_METRO_HRA:
        return basic * (Decimal('50') if is_metro else Decimal('40')) / 100
    if calc == SalaryComponent.CALC_PCT_BASIC_DA:
        return (basic + da) * value / 100
    return value


def resolve_earnings(components, pool: Decimal, *, ctc: Decimal, overrides=None, salary_effective_from=date.min,
                     is_metro=False) -> ResolvedEarnings:
    result = ResolvedEarnings()
    lines = {id(component): _line(component) for component in components}
    known = {'basic': ZERO, 'da': ZERO}
    _check_basic_from_gross(components, lines, result)
    for stage in (_INDEPENDENT, _NEEDS_BASIC, _NEEDS_BASIC_DA):
        for component in components:
            line = lines[id(component)]
            if component.calculation_type not in stage:
                continue
            if stage is not _INDEPENDENT and (line.is_basic or (line.is_da and stage is _NEEDS_BASIC_DA)):
                result.issues.append(_circular(line))
                continue
            amount = _formula(component, ctc, known['basic'], known['da'], is_metro)
            override = _override(component, overrides, salary_effective_from)
            line.amount = override if override is not None else amount
            if line.is_basic and not line.is_deduction:
                known['basic'] = line.amount
            elif line.is_da and not line.is_deduction:
                known['da'] = line.amount
    _resolve_pct_gross(components, lines, pool, result, overrides, salary_effective_from)
    _resolve_balance(components, lines, pool, result)
    _resolve_deductions_of_gross(components, lines, overrides, salary_effective_from)
    for component in components:
        line = lines[id(component)]
        (result.deductions if line.is_deduction else result.earnings).append(line)
    return result


def _check_basic_from_gross(components, lines, result) -> None:
    """Basic (or DA) as a % of Gross while other components are a % of Basic: each needs the other first."""
    needs_basic = any(c.calculation_type in _NEEDS_BASIC + _NEEDS_BASIC_DA for c in components)
    for component in components:
        line = lines[id(component)]
        if needs_basic and component.calculation_type == SalaryComponent.CALC_PCT_GROSS and (line.is_basic or line.is_da):
            result.issues.append(_circular(line))


def _resolve_pct_gross(components, lines, pool, result, overrides, salary_effective_from) -> None:
    """Earnings that are a % of Gross (deductions of that kind wait for the final gross, see below)."""
    pending = []
    for component in components:
        line = lines[id(component)]
        if component.calculation_type != SalaryComponent.CALC_PCT_GROSS or line.is_deduction:
            continue
        override = _override(component, overrides, salary_effective_from)
        if override is not None:
            line.amount = override
        else:
            pending.append((component, line))
    if not pending:
        return
    share = sum((Decimal(str(component.value)) for component, _ in pending), ZERO)
    if any(line.is_balance and not line.is_deduction for line in lines.values()):
        gross = pool
    elif share >= 100:
        result.issues.append({
            'code': 'percent_of_gross_too_high', 'severity': 'error',
            'message': f'Percentages of Gross add up to {share}%. Without a component that balances earnings to CTC '
                       'they must stay below 100%.',
        })
        gross = ZERO
    else:
        others = sum((
            line.amount for line in lines.values()
            if not line.is_deduction and not line.is_balance and all(line is not p for _, p in pending)
        ), ZERO)
        gross = others * 100 / (100 - share)
    for component, line in pending:
        line.amount = gross * Decimal(str(component.value)) / 100


def _resolve_deductions_of_gross(components, lines, overrides, salary_effective_from) -> None:
    gross = sum((line.amount for line in lines.values() if not line.is_deduction), ZERO)
    for component in components:
        line = lines[id(component)]
        if component.calculation_type == SalaryComponent.CALC_PCT_GROSS and line.is_deduction:
            override = _override(component, overrides, salary_effective_from)
            line.amount = override if override is not None else gross * Decimal(str(component.value)) / 100


def _resolve_balance(components, lines, pool, result) -> None:
    balance = [lines[id(c)] for c in components if c.calculation_type == SalaryComponent.CALC_BALANCE_CTC]
    if not balance:
        return
    result.has_balance = True
    allocated = sum(
        (line.amount for line in lines.values() if not line.is_deduction and not line.is_balance), ZERO,
    )
    remainder = pool - allocated
    if remainder < 0:
        result.issues.append({
            'code': 'negative_balancing', 'severity': 'error',
            'message': (
                f'The other components already exceed the CTC available for earnings by {(-remainder):.2f}: '
                f'"{balance[0].name}" cannot be negative. Lower a fixed or percentage component, or raise the CTC.'
            ),
        })
        remainder = ZERO
    share = remainder / len(balance)
    for line in balance:
        line.amount = share


def _circular(line: ResolvedLine) -> dict:
    return {
        'code': 'circular_formula', 'severity': 'error',
        'message': f'"{line.name}" is calculated from itself ({line.calculation_type}). Change its calculation type.',
    }


def excluded_total(lines) -> Decimal:
    return sum((line.amount for line in lines if line.treatment == EXCLUDED), ZERO)
