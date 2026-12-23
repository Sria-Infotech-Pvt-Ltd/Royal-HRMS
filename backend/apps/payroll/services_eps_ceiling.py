"""The EPS (pension) wage ceiling: a dated company setting, separate from the PF wage ceiling (services_pf_rules).

Payroll uses the revision in force on each day (services_pf_calculation). A new ceiling may only start after the last
released payroll (released payslips are never recalculated); only a settings administrator may change it
(views/settings.py); every change is audited, and marks unreleased draft payslips outdated (signals_outdated).
"""
from datetime import date
from decimal import Decimal, InvalidOperation

from apps.accounts.models import AuditLog
from apps.payroll.models_pf_config import EpsWageCeilingRevision
from apps.payroll.services_pf_rules import DEFAULT_EPS_WAGE_CEILINGS, eps_ceiling_on

CEILING_FIELD, FROM_FIELD = 'eps_wage_ceiling', 'eps_wage_ceiling_from'
_MAX_CEILING = Decimal('99999999.99')


class EpsCeilingRefused(Exception):
    def __init__(self, field: str, message: str):
        super().__init__(message)
        self.field = field


def eps_wage_ceilings() -> tuple:
    """((effective_from, ceiling), ...), oldest first; the statutory defaults when none is stored."""
    rows = tuple(EpsWageCeilingRevision.objects.order_by('effective_from').values_list('effective_from', 'wage_ceiling'))
    return rows or DEFAULT_EPS_WAGE_CEILINGS


def latest_eps_ceiling() -> dict:
    """The newest revision (it may start in the future), as Payroll Configuration shows and edits it."""
    effective_from, ceiling = eps_wage_ceilings()[-1]
    return {CEILING_FIELD: str(ceiling), FROM_FIELD: effective_from.isoformat()}


def requested_change(data) -> tuple | None:
    """(ceiling, effective_from) when the request changes the newest revision; None when it leaves it as it is."""
    if CEILING_FIELD not in data and FROM_FIELD not in data:
        return None
    latest = latest_eps_ceiling()
    ceiling = _ceiling(data.get(CEILING_FIELD, latest[CEILING_FIELD]))
    effective_from = _date(data.get(FROM_FIELD, latest[FROM_FIELD]))
    if ceiling == Decimal(latest[CEILING_FIELD]) and effective_from.isoformat() == latest[FROM_FIELD]:
        return None
    return ceiling, effective_from


def _ceiling(value) -> Decimal:
    try:
        ceiling = Decimal(str(value).strip())
    except (InvalidOperation, ValueError):
        raise EpsCeilingRefused(CEILING_FIELD, 'Enter the EPS wage ceiling in rupees.') from None
    if not ceiling.is_finite() or ceiling <= 0 or ceiling > _MAX_CEILING:
        raise EpsCeilingRefused(CEILING_FIELD, 'The EPS wage ceiling must be an amount above zero.')
    return ceiling.quantize(Decimal('0.01'))


def _date(value) -> date:
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        raise EpsCeilingRefused(FROM_FIELD, 'Give the date the EPS wage ceiling applies from.') from None


def save_eps_ceiling(ceiling: Decimal, effective_from: date, *, user, ip_address) -> None:
    """Adds (or corrects) the revision starting on `effective_from` and audits it. Call inside a transaction."""
    from apps.payroll.services_salary_structure import last_released_payroll_end

    released = last_released_payroll_end()
    if released and effective_from <= released:
        raise EpsCeilingRefused(
            FROM_FIELD, f'Payroll up to {released:%d %b %Y} has been released and is never recalculated. '
                        'Date the new EPS wage ceiling after it.',
        )
    before = eps_ceiling_on(effective_from, eps_wage_ceilings())[1]
    EpsWageCeilingRevision.objects.update_or_create(
        effective_from=effective_from, defaults={'wage_ceiling': ceiling, 'created_by': user},
    )
    AuditLog.objects.create(
        user=user, action='payroll_eps_wage_ceiling_changed', module='payroll', object_id=effective_from.isoformat(),
        changes={'effective_from': effective_from.isoformat(), 'before': str(before), 'after': str(ceiling)},
        ip_address=ip_address,
    )
