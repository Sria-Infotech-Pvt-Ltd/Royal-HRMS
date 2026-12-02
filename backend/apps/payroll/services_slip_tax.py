"""
Income tax for a salary slip (India, shadow mode): the year is projected, the annual tax worked out from the Income Tax Slab data, and
this month's share set against what was already deducted. The result is the slip's tax component amount and a "tax computation sheet"
stored on the slip (payroll.view and the employee themselves may read it).

Projection (all taxable earnings of the financial year):
  previous employer income + earned so far in this company (earlier slips of the year) + this month's recurring pay x the months left
  (this one included) + one-off amounts of this month.
Exemptions (old regime only): the employee's declared amounts, capped by each section's limit, until the proof cut-off of the year;
after it only APPROVED proofs count. Previous employer tax and tax deducted on earlier slips are taken off the annual tax, and the rest
is spread over the months left; the last month therefore takes the exact remainder. A one-off flagged "deduct the full tax on the
payroll date" pays its extra tax in that month only; otherwise its tax is spread like the rest.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal

from apps.accounts.utils import get_company_financial_year_config
from apps.payroll.models import EmployeeTaxDeclaration, TaxProofSubmission, TaxSection, TaxYearConfig
from apps.payroll.models_salary_slip import AdditionalSalary, SalarySlip
from apps.payroll.models_tax_declaration import TaxDeclarationWindow
from apps.payroll.models_tax_previous import PreviousEmployerIncome
from apps.payroll.services_opening_balance import opening_for
from apps.payroll.services_salary_masters import MastersError
from apps.payroll.services_tax_declaration import map_declared_investments
from apps.payroll.tax_calc import TaxRules, annual_tax, monthly_tax

ZERO = Decimal('0')
CENT = Decimal('0.01')


def _money(value) -> str:
    return str(Decimal(value).quantize(CENT, rounding=ROUND_HALF_UP))


@dataclass(frozen=True)
class YearPosition:
    financial_year_start: int
    start_date: date
    months_left: int                 # including the month of the slip


def year_position(period_end: date) -> YearPosition:
    start_month = datetime.strptime(get_company_financial_year_config()['financial_year_start_month'], '%B').month
    year = period_end.year if period_end.month >= start_month else period_end.year - 1
    return YearPosition(year, date(year, start_month, 1), 12 - ((period_end.month - start_month) % 12))


def rules_from(config: TaxYearConfig) -> TaxRules:
    slabs = tuple((Decimal(str(row['start'])), None if row.get('end') is None else Decimal(str(row['end'])), Decimal(str(row['rate'])))
                  for row in config.slabs)
    charges = [Decimal(str(item.get('percent_of_tax', 0))) for item in (config.other_charges or [])]
    cess = sum(charges, ZERO) if charges else config.cess_rate * 100
    bands = tuple(sorted((Decimal(str(item['from'])), Decimal(str(item['rate']))) for item in (config.surcharge_bands or [])))
    return TaxRules(
        slabs=slabs, standard_deduction=config.standard_deduction, rebate_threshold=config.rebate_threshold, rebate_max=config.rebate_max,
        rebate_marginal_relief=config.rebate_marginal_relief, surcharge_bands=bands,
        surcharge_marginal_relief=config.surcharge_marginal_relief, cess_percent=cess,
    )


def tax_config(regime: str, fy_start: int) -> TaxYearConfig:
    config = TaxYearConfig.objects.filter(regime__code=regime, financial_year_start__lte=fy_start, is_active=True).order_by('-financial_year_start').first()
    if config is None:
        raise MastersError(f'No income tax slab is set up for the {regime} regime for FY {fy_start}-{str(fy_start + 1)[2:]}. Add one under Income tax slabs.')
    return config


def regime_for(employee, fy_start: int) -> str:
    declaration = EmployeeTaxDeclaration.objects.filter(employee=employee, financial_year_start=fy_start).first()
    return declaration.tax_regime if declaration else EmployeeTaxDeclaration.REGIME_NEW


def _caps() -> dict:
    return {section.code: section.cap_amount for section in TaxSection.objects.filter(is_active=True)}


def exemptions_for(employee, fy_start: int, regime: str, as_of: date) -> tuple:
    """({section: amount}, basis) where basis is 'declared' or 'approved_proofs'. Empty under the new regime."""
    if regime != EmployeeTaxDeclaration.REGIME_OLD:
        return {}, 'none'
    declaration = EmployeeTaxDeclaration.objects.filter(employee=employee, financial_year_start=fy_start).first()
    if declaration is None:
        return {}, 'declared'
    window = TaxDeclarationWindow.objects.filter(financial_year_start=fy_start, legal_entity__isnull=True, is_active=True).first()
    after_cutoff = window is not None and as_of > window.proof_open_to
    if after_cutoff:
        amounts = {proof.section_code: proof.approved_amount or ZERO
                   for proof in TaxProofSubmission.objects.filter(declaration=declaration, status=TaxProofSubmission.STATUS_APPROVED)}
    else:
        amounts = dict(map_declared_investments(declaration.declared_investments)['matched'])
    caps = _caps()
    capped = {code: (min(amount, caps[code]) if caps.get(code) is not None else amount) for code, amount in amounts.items() if amount > 0}
    return capped, ('approved_proofs' if after_cutoff else 'declared')


def _earlier_slips(employee, position: YearPosition, start: date, cutover: date | None = None):
    """The year's earlier slips. With approved opening balances, months before the cut-over come from them, so those slips are not counted twice."""
    first = max(position.start_date, cutover) if cutover else position.start_date
    return SalarySlip.objects.filter(employee=employee, period_start__gte=first, period_end__lt=start).exclude(status=SalarySlip.STATUS_CANCELLED)


def _year_to_date(employee, position: YearPosition, start: date, cutover: date | None = None) -> tuple:
    earned = deducted = ZERO
    for slip in _earlier_slips(employee, position, start, cutover):
        sheet = slip.tax_sheet or {}
        earned += Decimal(sheet.get('taxable_earnings', '0'))
        deducted += Decimal(sheet.get('this_month_tax', '0'))
    return earned, deducted


def _slip_taxable(result, flagged_total: Decimal) -> tuple:
    """(recurring, one-off not flagged, one-off flagged) taxable earnings of the slip."""
    recurring = one_off = ZERO
    for line in result.lines:
        if line.group == 'earning' and line.is_taxable and not line.is_statistical:
            recurring += line.amount - line.additional_amount
            one_off += line.additional_amount
    flagged = min(flagged_total, one_off)
    return recurring, one_off - flagged, flagged


def _flagged_one_offs(employee, start: date, end: date) -> Decimal:
    rows = AdditionalSalary.objects.filter(
        employee=employee, status=AdditionalSalary.STATUS_SUBMITTED, payroll_date__range=(start, end),
        deduct_full_tax_on_selected_payroll_date=True, component__category='earning', component__is_taxable=True,
        component__is_statistical=False)
    return sum((row.amount for row in rows), ZERO)


def compute_tax_sheet(employee, start: date, end: date, result) -> dict:
    """The tax computation for the slip whose pay lines (without tax) are `result`. `this_month_tax` is the slip's tax line."""
    position = year_position(end)
    regime = regime_for(employee, position.financial_year_start)
    config = tax_config(regime, position.financial_year_start)
    rules = rules_from(config)
    recurring, one_off, flagged = _slip_taxable(result, _flagged_one_offs(employee, start, end))
    opening, batch = opening_for(employee, position.financial_year_start)
    earned, deducted = _year_to_date(employee, position, start, batch.cutover_month if batch else None)
    if opening:
        earned, deducted = earned + opening.taxable_earnings, deducted + opening.tds_deducted
    previous = PreviousEmployerIncome.objects.filter(employee=employee, financial_year_start=position.financial_year_start).first()
    if previous:
        prev_income, prev_tax = previous.income, previous.tax_deducted
    else:
        prev_income, prev_tax = (opening.previous_employer_income, opening.previous_employer_tax) if opening else (ZERO, ZERO)
    exemptions, basis = exemptions_for(employee, position.financial_year_start, regime, end)
    if not exemptions and opening and opening.exemptions > 0 and regime == EmployeeTaxDeclaration.REGIME_OLD:
        exemptions, basis = {'OPENING': opening.exemptions}, 'opening_balance'
    exempt_total = sum(exemptions.values(), ZERO)

    base_income = prev_income + earned + recurring * position.months_left + one_off
    without = annual_tax(base_income - exempt_total, rules)
    with_flagged = annual_tax(base_income + flagged - exempt_total, rules)
    already = deducted + prev_tax
    this_month = monthly_tax(without.total, already, position.months_left) + (with_flagged.total - without.total)
    shown = with_flagged
    return {
        'regime': regime, 'financial_year_start': position.financial_year_start, 'slab': config.name or str(config),
        'remaining_months': position.months_left, 'taxable_earnings': _money(recurring + one_off + flagged),
        'recurring_this_month': _money(recurring), 'one_off_spread': _money(one_off), 'one_off_full_tax': _money(flagged),
        'earned_so_far': _money(earned), 'previous_employer_income': _money(prev_income), 'previous_employer_tax': _money(prev_tax),
        'projected_income': _money(base_income + flagged), 'exemptions': {code: _money(amount) for code, amount in exemptions.items()},
        'exemptions_total': _money(exempt_total), 'exemption_basis': basis, 'standard_deduction': _money(shown.standard_deduction),
        'taxable_income': _money(shown.taxable_income), 'slab_tax': _money(shown.slab_tax), 'rebate': _money(shown.rebate),
        'surcharge': _money(shown.surcharge), 'cess': _money(shown.cess), 'annual_tax': _money(shown.total),
        'tax_already_deducted': _money(already), 'this_month_tax': _money(max(ZERO, this_month)),
        'opening_balance_used': opening is not None,
    }
