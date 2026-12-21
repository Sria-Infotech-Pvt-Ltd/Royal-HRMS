"""Builds the engine's inputs (services_ctc_breakdown.EngineInputs) from the stored configuration: the employee's CTC
record, the structure's components in effect, the company code override in force, the employee's PF settings and the
company's CTC policy. Used by the payroll run and by the CTC preview, so both calculate exactly the same way."""
import calendar
from datetime import date, timedelta
from decimal import Decimal

from apps.payroll.services_ctc_breakdown import CompanyPolicy, EngineInputs
from apps.payroll.services_pf_config import resolve_pf_settings
from apps.payroll.services_pf_rules import rule_on


def month_bounds(day: date) -> tuple[date, date]:
    return day.replace(day=1), day.replace(day=calendar.monthrange(day.year, day.month)[1])


def employed_window_from_factor(period_start: date, period_end: date, factor: Decimal) -> tuple[date, date]:
    """An employed window equivalent to a proration factor (callers that only know the factor)."""
    days = (period_end - period_start).days + 1
    if factor >= 1:
        return period_start, period_end
    employed = int((Decimal(days) * Decimal(factor)).to_integral_value())
    return period_start, period_start + timedelta(days=employed - 1)


def company_policy(payroll_settings, employer_pf_in_ctc: bool) -> CompanyPolicy:
    if payroll_settings is None:
        return CompanyPolicy(employer_pf=employer_pf_in_ctc)
    return CompanyPolicy(
        employer_pf=employer_pf_in_ctc,
        employer_esi=payroll_settings.ctc_includes_employer_esi,
        gratuity=payroll_settings.ctc_includes_gratuity,
        edli_admin=payroll_settings.ctc_includes_edli_admin,
    )


def _sanitised(pf, as_of, notes):
    """A carried-over override that the statutory rules no longer allow is not applied (validation refuses new ones)."""
    from apps.payroll.services_pf_rules import ALLOWED_PF_RATES, STANDARD_PF_RATE

    for attr in ('employee_rate', 'employer_rate'):
        if getattr(pf, attr) not in ALLOWED_PF_RATES:
            notes.append(f'Company code {attr.replace("_", " ")} of {getattr(pf, attr)}% is not a statutory rate: '
                         f'{STANDARD_PF_RATE}% used. Correct the company code configuration.')
            setattr(pf, attr, STANDARD_PF_RATE)
            pf.sources[attr] = 'system_default'
    ceiling = rule_on(as_of).wage_ceiling
    if pf.higher_wage_ceiling is not None and pf.higher_wage_ceiling < ceiling:
        notes.append(f'Higher-wage cap {pf.higher_wage_ceiling} is below the statutory ceiling {ceiling}: the statutory '
                     'ceiling is used.')
        pf.higher_wage_ceiling = ceiling
    return pf


def build_engine_inputs(*, salary_config, components, branch_config, statutory, payroll_settings,
                        period_start: date, period_end: date, employed_start: date, employed_end: date,
                        employee=None, employee_pf_settings=None, is_metro=False, esi_covered_earlier=False,
                        total_working_days=26):
    """(EngineInputs, pf_meta). pf_meta carries the configuration sources for calculation_details."""
    pf, employer_pf_in_ctc, meta = resolve_pf_settings(
        branch_config=branch_config, payroll_settings=payroll_settings, as_of=period_end,
        employee=employee, employee_settings=employee_pf_settings,
    )
    notes = []
    pf = _sanitised(pf, period_end, notes)
    meta['configuration_notes'] = notes
    gratuity_rate = Decimal(str(payroll_settings.gratuity_rate)) if payroll_settings is not None else Decimal('4.81')
    inputs = EngineInputs(
        annual_ctc=Decimal(str(salary_config.annual_ctc)),
        annual_variable_pay=Decimal(str(getattr(salary_config, 'annual_variable_pay', 0) or 0)),
        components=list(components),
        policy=company_policy(payroll_settings, employer_pf_in_ctc),
        pf=pf,
        period_start=period_start, period_end=period_end,
        employed_start=employed_start, employed_end=employed_end,
        statutory=statutory,
        gratuity_rate=gratuity_rate,
        overrides=getattr(salary_config, 'earnings_override', None) or {},
        salary_effective_from=getattr(salary_config, 'effective_from', None) or date.min,
        is_metro=is_metro,
        legacy_pf_basis=getattr(branch_config, 'pf_wage_basis', '') if branch_config is not None else '',
        esi_covered_earlier=esi_covered_earlier,
        total_working_days=total_working_days,
    )
    return inputs, meta
