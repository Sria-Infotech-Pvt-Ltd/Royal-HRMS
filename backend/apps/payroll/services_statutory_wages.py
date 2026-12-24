"""Statutory wages: the wage base PF, EPS, EDLI, ESI (from the Labour Codes) and the gratuity provision are worked out on.

From 21 November 2025 (the Labour Codes) "wages" means all remuneration except the listed exclusions (house rent
allowance, conveyance, overtime, commission, bonus, sums paid to defray special expenses, ...). When the excluded
payments exceed half of all remuneration, the part above half is added back to wages. Each salary component says which
side it is on (SalaryComponent.wage_treatment); a component that was never classified falls back to the usual treatment
for its name, which HR can change on the component.

Before 21 November 2025 the company code's legacy PF basis applies (basic only, or basic plus every allowance except
HRA), so recalculating an old unreleased period does not change its rules.

Assumptions a chartered accountant must confirm (listed in the final report and in SKILL.md):
  * "All remuneration" for the 50% test is the month's earnings (gross pay). Employer PF/pension contributions, gratuity
    and statutory bonus are not added to it: they are not paid in the month and would make the test circular.
  * ESI contributions use the same statutory wages from 21 November 2025 (for Basic, HRA and Special Allowance that is
    Basic + Special Allowance, as in the Frappe HR salary structure); before that date they stay on gross pay. ESI
    coverage (the 21,000 ceiling) is still decided on the full-month gross.
"""
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

LABOUR_CODES_IN_FORCE = date(2025, 11, 21)
EXCLUSION_LIMIT = Decimal('0.50')

WAGES = 'wages'
EXCLUDED = 'excluded'
WAGE_TREATMENT_CHOICES = [
    (WAGES, 'Part of statutory wages'),
    (EXCLUDED, 'Excluded allowance (counts toward the 50% limit)'),
]

# The usual treatment of a component that was never classified, by its name. Anything not listed is remuneration that is
# part of wages, which is what the definition says ("all remuneration ... but does not include ...").
_EXCLUDED_BY_NAME = frozenset({
    'hra', 'house rent allowance', 'conveyance', 'conveyance allowance', 'overtime', 'overtime allowance',
    'commission', 'bonus', 'statutory bonus', 'leave travel allowance', 'lta',
})

DEFINITION_LABOUR_CODES = 'labour_codes'
DEFINITION_LEGACY_BASIC = 'legacy_basic_only'
DEFINITION_LEGACY_ALLOWANCES = 'legacy_basic_plus_allowances'


def default_wage_treatment(name: str) -> str:
    return EXCLUDED if (name or '').strip().casefold() in _EXCLUDED_BY_NAME else WAGES


def wage_treatment_of(component) -> str:
    """The component's own classification, or the usual one for its name when it was never set."""
    explicit = getattr(component, 'wage_treatment', '') or ''
    return explicit if explicit in (WAGES, EXCLUDED) else default_wage_treatment(getattr(component, 'name', ''))


@dataclass
class EarningLine:
    name: str
    amount: Decimal
    treatment: str
    is_basic: bool = False
    is_da: bool = False
    is_hra: bool = False


@dataclass
class StatutoryWages:
    definition: str
    total_remuneration: Decimal
    included: Decimal
    excluded: Decimal
    excluded_limit: Decimal
    add_back: Decimal
    wages: Decimal
    basic_and_da: Decimal
    lines: list = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            'definition': self.definition,
            'total_remuneration': _money(self.total_remuneration),
            'included': _money(self.included),
            'excluded': _money(self.excluded),
            'excluded_limit': _money(self.excluded_limit),
            'add_back': _money(self.add_back),
            'statutory_wages': _money(self.wages),
            'components': self.lines,
        }


def _money(amount: Decimal) -> str:
    return str(Decimal(amount).quantize(Decimal('0.01')))


def statutory_wages(lines: list[EarningLine], as_of: date, legacy_basis: str = '') -> StatutoryWages:
    """Statutory wages for one month's earnings `lines`, under the definition in force on `as_of`."""
    total = sum((line.amount for line in lines), Decimal('0'))
    basic_and_da = sum((line.amount for line in lines if line.is_basic or line.is_da), Decimal('0'))
    described = [
        {'name': line.name, 'amount': _money(line.amount), 'treatment': line.treatment} for line in lines
    ]
    if as_of < LABOUR_CODES_IN_FORCE:
        return _legacy_wages(lines, total, basic_and_da, legacy_basis, described)

    included = sum((line.amount for line in lines if line.treatment == WAGES), Decimal('0'))
    excluded = total - included
    limit = total * EXCLUSION_LIMIT
    add_back = max(Decimal('0'), excluded - limit)
    return StatutoryWages(
        definition=DEFINITION_LABOUR_CODES, total_remuneration=total, included=included, excluded=excluded,
        excluded_limit=limit, add_back=add_back, wages=included + add_back, basic_and_da=basic_and_da, lines=described,
    )


def _legacy_wages(lines, total, basic_and_da, legacy_basis, described) -> StatutoryWages:
    from apps.payroll.models import BranchPayrollConfig

    if legacy_basis == BranchPayrollConfig.PF_WAGE_BASIC_PLUS_ALLOWANCES:
        wages = sum((line.amount for line in lines if not line.is_hra), Decimal('0'))
        definition = DEFINITION_LEGACY_ALLOWANCES
    else:
        wages = sum((line.amount for line in lines if line.is_basic), Decimal('0'))
        definition = DEFINITION_LEGACY_BASIC
    return StatutoryWages(
        definition=definition, total_remuneration=total, included=wages, excluded=total - wages,
        excluded_limit=Decimal('0'), add_back=Decimal('0'), wages=wages, basic_and_da=basic_and_da, lines=described,
    )


def gratuity_wages(wages: StatutoryWages, as_of: date) -> Decimal:
    """The base of the monthly gratuity provision: statutory wages under the Labour Codes, basic plus DA before them."""
    return wages.wages if as_of >= LABOUR_CODES_IN_FORCE else wages.basic_and_da


def esi_wages(wages: StatutoryWages, gross: Decimal, as_of: date) -> Decimal:
    """The base of the ESI contributions: statutory wages under the Labour Codes, gross pay before them."""
    return wages.wages if as_of >= LABOUR_CODES_IN_FORCE else gross
