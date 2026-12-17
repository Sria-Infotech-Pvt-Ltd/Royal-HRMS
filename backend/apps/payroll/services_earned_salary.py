"""
Monthly vs earned salary components (Phase 2).

Two branch-wise proration methods (BranchPayrollConfig.proration_method):

  gross_lop (default, existing branches) — pay is the monthly gross less one LOP
      line and one not-employed line, exactly as before. The earned amount per
      component is shown for reference only: the same reduction spread across
      the components in proportion to their monthly amounts (to the paisa, so
      the earned amounts add up exactly to monthly gross - LOP - not employed).

  component_earned — each component is paid for the pay days:
      Earned = Monthly x Pay Days / Month Calculation Days
      (components with "reduce for LOP" off are paid in full), rounded per the
      branch's earned_rounding. Earned Gross = sum of the earned components.
      There is no LOP / not-employed deduction line — the proration is already
      in the earned amounts, so it is never deducted twice.

Month Calculation Days and Pay Days come from the branch's existing Salary Days
Basis (calendar days / fixed 30 / working days) — no separate day setting.
Pure functions: nothing here reads or writes the database.
"""
from __future__ import annotations

from decimal import ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP, Decimal

from apps.payroll.models import BranchPayrollConfig, SalaryComponent

ZERO = Decimal('0')
CENT = Decimal('0.01')
_NAMED_ROLES = (SalaryComponent.ROLE_BASIC, SalaryComponent.ROLE_HRA, SalaryComponent.ROLE_SPECIAL_ALLOWANCE)


def paise(value) -> Decimal:
    return Decimal(str(value or 0)).quantize(CENT, rounding=ROUND_HALF_UP)


def round_earned(value: Decimal, rounding: str) -> Decimal:
    """One earned component under the branch rounding (always to paise at least)."""
    rule = {
        BranchPayrollConfig.ROUND_NEAREST: ROUND_HALF_UP,
        BranchPayrollConfig.ROUND_UP: ROUND_CEILING,
        BranchPayrollConfig.ROUND_DOWN: ROUND_FLOOR,
    }.get(rounding)
    if rule is None:
        return paise(value)
    return Decimal(value).quantize(Decimal('1'), rounding=rule).quantize(CENT)


def monthly_rows(specs) -> list[dict]:
    """Earning components with their monthly amount (after calculate()), in order.
    Mirrors calculate()'s Breakdown: one Basic / HRA / Special Allowance (the last
    one wins), other earnings by name."""
    rows: dict = {}
    for s in sorted(specs, key=lambda s: s.order):
        if not s.is_enabled or s.is_deduction:
            continue
        key = s.role if s.role in _NAMED_ROLES else f'name:{s.name}'
        if key in rows and s.role not in _NAMED_ROLES:
            rows[key]['monthly'] += paise(s.amount)
            continue
        rows[key] = {'name': s.name, 'role': s.role, 'monthly': paise(s.amount),
                     'prorate': getattr(s, 'prorate', True) is not False}
    return [r for r in rows.values() if r['monthly'] != 0 or r['role'] == SalaryComponent.ROLE_BASIC]


def component_earned(rows, pay_days, month_days, rounding) -> list[dict]:
    """component_earned method: Earned = Monthly x Pay Days / Month Calculation Days."""
    pay_days, month_days = Decimal(str(pay_days)), Decimal(str(month_days or 0))
    fraction = (max(pay_days, ZERO) / month_days) if month_days else Decimal('1')
    fraction = min(fraction, Decimal('1'))
    out = []
    for r in rows:
        earned = r['monthly'] if not r['prorate'] else round_earned(r['monthly'] * fraction, rounding)
        out.append({**r, 'earned': earned})
    return out


def allocated_earned(rows, reduction) -> list[dict]:
    """gross_lop method (reference only): spread `reduction` (LOP + not employed, as
    deducted) across the components in proportion, to the paisa; the earned amounts
    add up exactly to monthly - reduction. Any paisa remainder goes to the largest."""
    total = sum((r['monthly'] for r in rows), ZERO)
    reduction = min(paise(reduction), total) if total > 0 else ZERO
    if not rows:
        return []
    if total <= 0 or reduction == 0:
        return [{**r, 'earned': r['monthly']} for r in rows]
    out = [{**r, 'earned': paise(r['monthly'] - reduction * r['monthly'] / total)} for r in rows]
    diff = (total - reduction) - sum((r['earned'] for r in out), ZERO)
    if diff:
        largest = max(range(len(out)), key=lambda i: out[i]['monthly'])
        out[largest]['earned'] += diff
    return out


def as_json(rows) -> list[dict]:
    return [{'name': r['name'], 'role': r['role'], 'monthly': str(r['monthly']), 'earned': str(r['earned']),
             'prorate': r['prorate']} for r in rows]
