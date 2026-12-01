"""
Income tax arithmetic for the new payroll engine (India, shadow mode). Pure functions: no database, no Django.

Everything rate-related arrives in `TaxRules`, which is built from the Income Tax Slab record: nothing here knows a rate, a threshold
or a limit. Names are descriptive (rebate, standard deduction, surcharge, health and education cess) on purpose: the numbering of the
sections changed with the Income-tax Act, 2025, so the code does not depend on it. VERIFY every configured figure with a chartered
accountant before use; the demo slab is fictional.

Order for one year:
  income after exemptions  ->  minus the standard deduction  ->  slab tax  ->  rebate (up to its maximum, with marginal relief just
  above its threshold)  ->  surcharge by income band (with marginal relief)  ->  health and education cess  ->  whole rupees (half up).
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

ZERO = Decimal('0')
RUPEE = Decimal('1')
HUNDRED = Decimal('100')


@dataclass(frozen=True)
class TaxRules:
    slabs: tuple                                 # (start, end or None, rate as a fraction), ascending
    standard_deduction: Decimal = ZERO
    rebate_threshold: Decimal = ZERO             # rebate applies to taxable income up to this (0 = no rebate)
    rebate_max: Decimal | None = None            # most the rebate can take off (None = all the slab tax)
    rebate_marginal_relief: bool = True          # just above the threshold, tax is capped at the income above it
    surcharge_bands: tuple = ()                  # (taxable income from, rate as a fraction), ascending
    surcharge_marginal_relief: bool = True
    cess_percent: Decimal = ZERO                 # health and education cess, a percent of tax plus surcharge


@dataclass(frozen=True)
class TaxBreakdown:
    income: Decimal
    standard_deduction: Decimal
    taxable_income: Decimal
    slab_tax: Decimal
    rebate: Decimal
    surcharge: Decimal
    cess: Decimal
    total: Decimal


def _to_rupees(amount: Decimal) -> Decimal:
    return amount.quantize(RUPEE, rounding=ROUND_HALF_UP)


def slab_tax(taxable: Decimal, slabs: tuple) -> Decimal:
    tax = ZERO
    for start, end, rate in slabs:
        if taxable <= start:
            break
        band = min(taxable, end if end is not None else taxable) - start
        if band > 0:
            tax += band * rate
    return tax


def _after_rebate(taxable: Decimal, base_tax: Decimal, rules: TaxRules) -> Decimal:
    if rules.rebate_threshold <= 0:
        return base_tax
    if taxable <= rules.rebate_threshold:
        cap = base_tax if rules.rebate_max is None else min(base_tax, rules.rebate_max)
        return base_tax - cap
    if rules.rebate_marginal_relief:
        return min(base_tax, taxable - rules.rebate_threshold)
    return base_tax


def _tax_and_surcharge(taxable: Decimal, rules: TaxRules, bands: tuple) -> tuple:
    """(tax after rebate, surcharge) for `taxable`, using only the surcharge `bands` given (the lower ones, when working out marginal relief)."""
    tax = _after_rebate(taxable, slab_tax(taxable, rules.slabs), rules)
    applicable = [band for band in bands if band[0] <= taxable]
    if not applicable:
        return tax, ZERO
    start, rate = applicable[-1]
    total = tax + tax * rate
    if rules.surcharge_marginal_relief:
        lower = tuple(band for band in bands if band[0] < start)
        at_start_tax, at_start_surcharge = _tax_and_surcharge(start, rules, lower)
        total = min(total, at_start_tax + at_start_surcharge + (taxable - start))      # never more than the extra income itself
    return tax, total - tax


def annual_tax(income_after_exemptions: Decimal, rules: TaxRules) -> TaxBreakdown:
    """The year's tax on an income that already has the employee's exemptions taken off (the standard deduction is taken off here)."""
    income = max(ZERO, income_after_exemptions)
    taxable = max(ZERO, income - rules.standard_deduction)
    base = slab_tax(taxable, rules.slabs)
    tax, surcharge = _tax_and_surcharge(taxable, rules, rules.surcharge_bands)
    cess = (tax + surcharge) * rules.cess_percent / HUNDRED
    return TaxBreakdown(income=income, standard_deduction=min(income, rules.standard_deduction), taxable_income=taxable, slab_tax=base,
                        rebate=base - tax, surcharge=surcharge, cess=cess, total=_to_rupees(tax + surcharge + cess))


def monthly_tax(annual_total: Decimal, already_deducted: Decimal, months_left: int) -> Decimal:
    """What is still to be deducted, spread over the months left (this one included). The last month takes the exact remainder, so the
    year adds up to the annual tax. Never below 0 (a refund is not handled here)."""
    remaining = max(ZERO, annual_total - already_deducted)
    return _to_rupees(remaining / max(1, months_left))
