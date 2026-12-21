"""Checks a salary structure's formulas before a component change is saved, so a structure the engine
(services_ctc_earnings) cannot calculate is refused at the settings screen instead of failing in a payroll run.

Refused: a percentage of Basic (or Basic + DA) when the structure has no Basic, or when the component is itself Basic
or DA, or when Basic is the balancing component or a percentage of Gross (each of these is circular or unresolvable); more
than one balancing component; percentages of CTC adding up to more than 100%, or to exactly 100% with no balancing
component while employer contributions are paid out of CTC (nothing would be left for them); percentages of Gross adding up
to 100% or more with no balancing component."""
from decimal import Decimal

from apps.payroll.models import SalaryComponent
from apps.payroll.services_salary_structure import structure_component_configurations

_BASIC_NAMES = frozenset({'basic'})
_DA_NAMES = frozenset({'da', 'dearness allowance'})
_NEEDS_BASIC = (SalaryComponent.CALC_PCT_BASIC, SalaryComponent.CALC_PCT_BASIC_DA, SalaryComponent.CALC_METRO_HRA)


def _key(config) -> str:
    return str(config.get('name', '')).strip().casefold()


def _is_basic(config) -> bool:
    return _key(config) in _BASIC_NAMES or str(config.get('code') or '').casefold() == 'basic'


def _is_da(config) -> bool:
    return _key(config) in _DA_NAMES or str(config.get('code') or '').casefold() == 'da'


def formula_error(configs) -> str | None:
    """The first problem with these component configurations (dicts), or None."""
    earnings = [
        c for c in configs
        if c.get('is_active', True) and c.get('component_type') != SalaryComponent.TYPE_DEDUCTION
    ]
    basic = next((c for c in earnings if _is_basic(c)), None)
    balancing = [c for c in earnings if c.get('calculation_type') == SalaryComponent.CALC_BALANCE_CTC]
    if len(balancing) > 1:
        names = ', '.join(f'"{c["name"]}"' for c in balancing)
        return f'Only one component can balance earnings to CTC; {names} all do. Change all but one.'
    for config in earnings:
        if config.get('calculation_type') not in _NEEDS_BASIC:
            continue
        if _is_basic(config) or (_is_da(config) and config['calculation_type'] == SalaryComponent.CALC_PCT_BASIC_DA):
            return f'"{config["name"]}" cannot be calculated from itself (circular formula).'
        if basic is None:
            return f'"{config["name"]}" is a percentage of Basic, but the structure has no active Basic component.'
        if basic.get('calculation_type') in _NEEDS_BASIC + (SalaryComponent.CALC_BALANCE_CTC, SalaryComponent.CALC_PCT_GROSS):
            return (f'"{config["name"]}" depends on Basic, and Basic depends on the other components '
                    '(circular formula). Make Basic a percentage of CTC or a fixed amount.')
    return _percentage_error(earnings, has_balance=bool(balancing))


def _total(earnings, calculation_type) -> Decimal:
    return sum(
        (Decimal(str(c.get('value', 0))) for c in earnings if c.get('calculation_type') == calculation_type), Decimal('0'),
    )


def _percentage_error(earnings, *, has_balance: bool) -> str | None:
    pct_ctc = _total(earnings, SalaryComponent.CALC_PCT_CTC)
    if pct_ctc > 100:
        return f'Percentages of CTC add up to {pct_ctc}%; they cannot exceed 100%.'
    if pct_ctc == 100 and not has_balance and _contributions_paid_from_ctc():
        return ('Percentages of CTC add up to 100%, which leaves nothing for the employer contributions paid out of CTC '
                '(PF, ESI, gratuity). Make one component, usually Special Allowance, "Balances earnings to CTC".')
    pct_gross = _total(earnings, SalaryComponent.CALC_PCT_GROSS)
    if pct_gross >= 100 and not has_balance:
        return (f'Percentages of Gross add up to {pct_gross}%. Without a component that balances earnings to CTC they must '
                'stay below 100%.')
    return None


def _contributions_paid_from_ctc() -> bool:
    """True when the company's CTC policy pays any employer contribution out of CTC (Payroll Run Settings)."""
    from apps.payroll.models import PayrollSettings

    settings = PayrollSettings.objects.first()
    if settings is None:
        return True   # the defaults include employer PF, ESI and gratuity in CTC
    return any(getattr(settings, flag, False) for flag in (
        'ctc_includes_employer_pf', 'ctc_includes_employer_esi', 'ctc_includes_gratuity', 'ctc_includes_edli_admin',
    ))


def structure_error_with(structure, effective_from, *, component_id=None, new_config=None) -> str | None:
    """The structure's formulas as they would stand on `effective_from` after this change (new_config replaces the
    component `component_id`, or is added when component_id is None)."""
    configs = [
        config for config in structure_component_configurations(structure, as_of=effective_from)
        if component_id is None or config['id'] != str(component_id)
    ]
    if new_config is not None:
        configs.append(dict(new_config))
    return formula_error(configs)
