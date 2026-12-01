"""
The salary slip calculation (spec section C, steps 4-9), as pure code: no Django, no database. The Django side
(services_salary_slip.py) gathers the inputs (assignments, working days, payment days, additional salary) and stores the result.

Order of work for one employee and one period:
  1. For each SEGMENT (an assignment's share of the period; two when the salary changed mid-period), build the formula context:
     the slip's base values (base, variable, payment_days of that segment, total_working_days of the whole period) plus the
     whitelisted employee fields, then evaluate the structure rows in order (earnings first, then deductions):
       * a false condition makes the component 0;
       * amount = formula, or the fixed amount;
       * a component that depends on payment days is scaled by segment payment days / total working days;
       * the component's own rounding is applied; the result is stored under its abbreviation for later rows.
     A prorated component is ADDED across segments (each segment pays its own days); a fixed, non-prorated component is taken
     from the LAST segment only (the salary in force at the end of the period), so a fixed allowance is never paid twice.
     A component that DEPENDS ON OTHER COMPONENTS (PF = BASIC * 0.12, HRA = BASIC * 0.4) is not summed or copied from one
     segment: it is calculated once, on the COMBINED amounts earned across every segment of the period (PF on the combined
     BASIC), using the last segment's structure and base values.
  2. Additional salary is merged: added to the component's amount, or replacing it when "overwrite" is set.
  3. The income-tax component takes the amount the tax projection supplies (Phase 4; 0 until then).
  4. Plug-in deductions (loan repayments ...) are added.
  5. Totals: gross = non-statistical earnings, deductions = non-statistical deductions, net = gross - deductions, rounded
     per the net-pay rounding setting, and net pay in words.

A formula that cannot be evaluated (divides by zero, unknown name ...) fails the slip with one message per component, naming
the employee code, the component and the formula, never an amount.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP, Decimal

from apps.payroll.amount_words import amount_in_words
from apps.payroll.formula_engine import (
    FormulaError, ROUNDING_MODES, evaluate_amount, evaluate_condition, referenced_names, round_component,
)

CENT = Decimal('0.01')
ZERO = Decimal('0')


@dataclass(frozen=True)
class ComponentSpec:
    abbreviation: str
    label: str
    group: str                       # 'earning' or 'deduction'
    formula: str = ''
    condition: str = ''
    fixed_amount: Decimal | None = None
    depends_on_payment_days: bool = False
    is_statistical: bool = False
    is_tax_component: bool = False
    is_taxable: bool = True
    rounding_mode: str = 'none'
    rounding_step: Decimal = Decimal('1')


@dataclass(frozen=True)
class Segment:
    start: object
    end: object
    base: Decimal
    variable: Decimal
    payment_days: Decimal
    rows: tuple                      # ComponentSpec, in evaluation order
    structure_code: str = ''


@dataclass(frozen=True)
class AdditionalItem:
    abbreviation: str
    label: str
    group: str
    amount: Decimal
    overwrite: bool = False
    is_statistical: bool = False
    is_taxable: bool = True


@dataclass(frozen=True)
class SlipInput:
    employee_code: str
    total_working_days: Decimal
    employee_fields: dict
    segments: tuple
    additional: tuple = ()
    extra_deductions: tuple = ()     # AdditionalItem rows from plug-ins (loan repayments ...), always added
    tax_amount: Decimal | None = None
    rounding: str = 'half_up'
    net_pay_rounding: str = 'nearest'


@dataclass
class SlipLine:
    abbreviation: str
    label: str
    group: str
    amount: Decimal = ZERO
    default_amount: Decimal = ZERO
    additional_amount: Decimal = ZERO
    is_statistical: bool = False
    is_taxable: bool = True


@dataclass
class SlipResult:
    lines: list = field(default_factory=list)
    gross_pay: Decimal = ZERO
    total_deduction: Decimal = ZERO
    net_pay: Decimal = ZERO
    rounded_total: Decimal = ZERO
    net_pay_in_words: str = ''


class SlipCalculationError(Exception):
    def __init__(self, problems: list):
        self.problems = problems
        super().__init__('; '.join(problems))


def failure_message(employee_code: str, row: ComponentSpec, part: str, source: str, problem: str) -> str:
    return f'{employee_code}: {row.label} ({row.abbreviation}) {part} "{source}" - {problem}'


def _segment_amounts(slip: SlipInput, segment: Segment, problems: list) -> list:
    """(row, amount, default_amount) for every row of one segment, in order."""
    context = {**slip.employee_fields, 'base': segment.base, 'variable': segment.variable,
               'payment_days': segment.payment_days, 'total_working_days': slip.total_working_days}
    results = []
    for row in segment.rows:
        amount = default = ZERO
        try:
            if row.is_tax_component or not evaluate_condition(row.condition, context, slip.rounding):
                amount = ZERO
            else:
                default = evaluate_amount(row.formula, context, slip.rounding) if row.formula else (row.fixed_amount or ZERO)
                amount = default
                if row.depends_on_payment_days:
                    amount = amount * segment.payment_days / slip.total_working_days
                amount = round_component(amount, row.rounding_mode, row.rounding_step, slip.rounding)
        except FormulaError as exc:
            part, source = ('condition', row.condition) if row.condition and _fails(row.condition, context, slip.rounding) else ('formula', row.formula)
            problems.append(failure_message(slip.employee_code, row, part, source, exc.message))
        context[row.abbreviation] = amount
        results.append((row, amount, default))
    return results


def _fails(condition: str, context: dict, rounding: str) -> bool:
    try:
        evaluate_condition(condition, context, rounding)
        return False
    except FormulaError:
        return True


def _collect_lines(slip: SlipInput, problems: list) -> dict:
    lines: dict[str, SlipLine] = {}
    for index, segment in enumerate(slip.segments):
        is_last = index == len(slip.segments) - 1
        for row, amount, default in _segment_amounts(slip, segment, problems):
            line = lines.setdefault(row.abbreviation, SlipLine(row.abbreviation, row.label, row.group, is_statistical=row.is_statistical, is_taxable=row.is_taxable))
            if row.depends_on_payment_days:
                line.amount += amount
            elif is_last:
                line.amount = amount
            if is_last:
                line.default_amount = default
    if len(slip.segments) > 1:
        _recalculate_dependents(slip, lines, problems)
    return lines


def _depends_on_components(row: ComponentSpec, names: set) -> bool:
    """True when the row's formula or condition reads another component of the same structure (BASIC, HRA ...)."""
    try:
        used = referenced_names(row.formula) | referenced_names(row.condition)
    except FormulaError:
        return False                  # a broken formula is reported when it is evaluated, not here
    return bool(used & (names - {row.abbreviation}))


def _recalculate_dependents(slip: SlipInput, lines: dict, problems: list) -> None:
    """Mid-period revision: calculate the components that depend on other components on the COMBINED amounts of the period.

    Independent components are already combined (prorated ones added up, the others from the last segment). Walking the last
    segment's rows in order, each dependent row is evaluated against those combined amounts (and the dependents before it), so
    PF follows the combined BASIC instead of the last assignment's. A single-segment slip never comes here: nothing differs.
    """
    last = slip.segments[-1]
    names = {row.abbreviation for row in last.rows}
    if not any(_depends_on_components(row, names) for row in last.rows):
        return
    paid_days = sum((segment.payment_days for segment in slip.segments), ZERO)
    context = {**slip.employee_fields, 'base': last.base, 'variable': last.variable,
               'payment_days': paid_days, 'total_working_days': slip.total_working_days}
    for row in last.rows:
        line = lines[row.abbreviation]
        if _depends_on_components(row, names):
            amount = default = ZERO
            try:
                if not row.is_tax_component and evaluate_condition(row.condition, context, slip.rounding):
                    default = evaluate_amount(row.formula, context, slip.rounding) if row.formula else (row.fixed_amount or ZERO)
                    amount = default
                    if row.depends_on_payment_days:
                        amount = amount * paid_days / slip.total_working_days
                    amount = round_component(amount, row.rounding_mode, row.rounding_step, slip.rounding)
            except FormulaError as exc:
                part, source = ('condition', row.condition) if row.condition and _fails(row.condition, context, slip.rounding) else ('formula', row.formula)
                problems.append(failure_message(slip.employee_code, row, part, source, exc.message))
            line.amount, line.default_amount = amount, default
        context[row.abbreviation] = line.amount


def _merge(lines: dict, items, *, allow_overwrite: bool) -> None:
    for item in items:
        line = lines.setdefault(item.abbreviation, SlipLine(item.abbreviation, item.label, item.group, is_statistical=item.is_statistical, is_taxable=item.is_taxable))
        if allow_overwrite and item.overwrite:
            line.amount = item.amount
            line.additional_amount = item.amount
        else:
            line.amount += item.amount
            line.additional_amount += item.amount


def _round_net(net: Decimal, mode: str, rounding: str) -> Decimal:
    if mode == 'none':
        return net.quantize(CENT, rounding=ROUND_HALF_UP)
    method = {'up': ROUND_CEILING, 'down': ROUND_FLOOR}.get(mode, ROUNDING_MODES.get(rounding, ROUND_HALF_UP))
    return net.quantize(Decimal('1'), rounding=method)


def calculate(slip: SlipInput) -> SlipResult:
    if slip.total_working_days <= 0:
        raise SlipCalculationError([f'{slip.employee_code}: the period has no working days.'])
    problems: list = []
    lines = _collect_lines(slip, problems)
    if problems:
        raise SlipCalculationError(problems)
    _merge(lines, slip.additional, allow_overwrite=True)
    if slip.tax_amount is not None:
        for line in lines.values():
            if any(row.is_tax_component and row.abbreviation == line.abbreviation for s in slip.segments for row in s.rows):
                line.amount = slip.tax_amount
    _merge(lines, slip.extra_deductions, allow_overwrite=False)
    result = SlipResult(lines=list(lines.values()))
    for line in result.lines:
        line.amount = line.amount.quantize(CENT, rounding=ROUND_HALF_UP)
        line.default_amount = line.default_amount.quantize(CENT, rounding=ROUND_HALF_UP)
        line.additional_amount = line.additional_amount.quantize(CENT, rounding=ROUND_HALF_UP)
    counted = [line for line in result.lines if not line.is_statistical]
    result.gross_pay = sum((line.amount for line in counted if line.group == 'earning'), ZERO)
    result.total_deduction = sum((line.amount for line in counted if line.group == 'deduction'), ZERO)
    result.net_pay = result.gross_pay - result.total_deduction
    result.rounded_total = _round_net(result.net_pay, slip.net_pay_rounding, slip.rounding)
    result.net_pay_in_words = amount_in_words(result.rounded_total)
    return result
