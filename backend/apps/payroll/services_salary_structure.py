from datetime import date
from decimal import Decimal
from types import SimpleNamespace

from django.contrib.auth import get_user_model
from django.db.models import Max, Min, Q
from django.utils.text import slugify

from apps.payroll.models import (
    BranchPayrollConfig,
    EmployeeSalaryConfig,
    PayrollCycle,
    PayrollSettings,
    SalaryComponent,
    SalaryComponentRevision,
    SalaryStructure,
)


# The revision migration 0039 gave every component that existed then: "in force since forever".
BASELINE_EFFECTIVE_FROM = date(1900, 1, 1)

# The payroll engine (engine/legacy.py) finds these components by name. Renamed, Basic would no longer be Basic: HRA,
# PF and the CTC balance would all be computed without it.
ENGINE_NAMED_COMPONENTS = frozenset({'basic', 'hra', 'da', 'dearness allowance', 'special allowance'})


def next_pay_cycle_start(today=None):
    today = today or date.today()
    settings = PayrollSettings.objects.first()
    start_day = settings.cycle_start_day if settings else 1

    year, month = today.year, today.month
    candidate = date(year, month, min(start_day, _days_in_month(year, month)))
    if candidate <= today:
        if month == 12:
            year, month = year + 1, 1
        else:
            month += 1
        candidate = date(year, month, min(start_day, _days_in_month(year, month)))
    return candidate


# Payslips of these cycles were sent to employees (or paid). They are never recalculated.
RELEASED_CYCLE_STATUSES = (PayrollCycle.STATUS_QUERY_WINDOW_OPEN, PayrollCycle.STATUS_PAID, PayrollCycle.STATUS_CLOSED)


def last_released_payroll_end():
    """The last day of payroll whose payslips were sent to employees or paid; None when none was released yet.
    A structure change may still be dated before it: issued payslips are frozen, so such a date only changes payroll
    not released yet (once recomputed). The settings page warns about it."""
    return PayrollCycle.objects.filter(status__in=RELEASED_CYCLE_STATUSES).aggregate(last=Max('cycle_end'))['last']


def _days_in_month(year, month):
    if month == 12:
        return 31
    return (date(year, month + 1, 1) - date(year, month, 1)).days


def component_configuration(component, as_of=None, include_future=False):
    revisions = list(component.revisions.order_by('-effective_from', '-created_at')[:1]) if include_future else list(
        component.revisions.filter(effective_from__lte=as_of or date.today())
        .order_by('-effective_from', '-created_at')[:1]
    )
    revision = revisions[0] if revisions else None
    return _configuration_from_revision(component, revision)


def _configuration_from_revision(component, revision):
    if revision is None:
        if component.revisions.exists():
            return None
        configuration = _component_fields(component)
        effective_from = component.created_at.date()
        reset_override = False
    else:
        configuration = revision.configuration
        effective_from = revision.effective_from
        reset_override = revision.reset_override

    return {
        'id': str(component.pk),
        **configuration,
        'effective_from': effective_from.isoformat(),
        'reset_override': reset_override,
        'created_at': component.created_at,
        'updated_at': component.updated_at,
    }


def structure_component_configurations(structure, as_of=None, include_future=False):
    components = list(structure.components.all())
    component_ids = [component.pk for component in components]
    revisions = SalaryComponentRevision.objects.filter(component_id__in=component_ids)
    if not include_future:
        revisions = revisions.filter(effective_from__lte=as_of or date.today())
    latest_by_component = {}
    for revision in revisions.order_by('component_id', '-effective_from', '-created_at'):
        latest_by_component.setdefault(revision.component_id, revision)
    revisions_exist = set(
        SalaryComponentRevision.objects.filter(component_id__in=component_ids)
        .values_list('component_id', flat=True)
    )
    configs = []
    for component in components:
        revision = latest_by_component.get(component.pk)
        if revision is None and component.pk in revisions_exist:
            continue
        config = _configuration_from_revision(component, revision)
        if config is not None:
            configs.append(config)
    return sorted(configs, key=lambda item: (item['order'], item['name'].casefold()))


def effective_components(structure, as_of):
    components = []
    for config in structure_component_configurations(structure, as_of):
        if not config['is_active']:
            continue
        components.append(SimpleNamespace(
            **{
                **config,
                'value': Decimal(str(config['value'])),
                'effective_from': date.fromisoformat(config['effective_from']),
                'reset_override': config['reset_override'],
            },
        ))
    return components


def first_component_start_after(structure, as_of):
    """The earliest date after `as_of` on which one of the structure's components takes effect, or None. Explains why a
    structure has nothing in effect on `as_of`: its components were dated later (a new component defaults to the next
    pay cycle)."""
    return SalaryComponentRevision.objects.filter(
        component__structure=structure, effective_from__gt=as_of,
    ).aggregate(first=Min('effective_from'))['first']


def incomplete_structure_reason(structure, as_of) -> str | None:
    """Which components of the structure only start after `as_of`, as a sentence, or None when all have started. Pay
    calculated on that date leaves them out: HRA dated the 1st and Basic dated the 2nd would pay HRA alone."""
    first_by_component = {}
    revisions = SalaryComponentRevision.objects.filter(component__structure=structure).select_related('component')
    for revision in revisions.order_by('effective_from', 'created_at'):
        first_by_component.setdefault(revision.component_id, revision)
    later = [
        f'{revision.configuration["name"]} starts on {revision.effective_from:%d %b %Y}'
        for revision in first_by_component.values()
        if revision.effective_from > as_of and revision.configuration.get('is_active', True)
    ]
    return f'{structure.name} is not complete on {as_of:%d %b %Y}: {", ".join(later)}' if later else None


def leaves_ctc_unpaid(payslip_fields) -> bool:
    """True when a calculated payslip pays out less than the monthly CTC it was calculated from."""
    ctc = payslip_fields['calculation_details']['ctc']
    return not ctc['reconciled'] and Decimal(ctc['difference']) > 0


def component_fields(component):
    return _component_fields(component)


def _component_fields(component):
    return {
        'code': component.code,
        'name': component.name,
        'component_type': component.component_type,
        'calculation_type': component.calculation_type,
        'value': str(component.value),
        'is_taxable': component.is_taxable,
        'is_active': component.is_active,
        'order': component.order,
        'wage_treatment': component.wage_treatment,
    }


def ensure_baseline_revision(component):
    """Give a component that has no revisions (the seed commands create them that way) the baseline revision every
    other component has. Call it before scheduling a change: a component whose only revision lies in the future is
    treated as not existing yet, so without the baseline it would drop out of payroll until the change takes effect."""
    if component.revisions.exists():
        return
    SalaryComponentRevision.objects.create(
        component=component,
        effective_from=BASELINE_EFFECTIVE_FROM,
        configuration=_component_fields(component),
    )


def remove_superseded_revisions(component, effective_from, replaces_effective_from, keep_current_settings=False):
    """An edit sets the component from `effective_from` onward in place of its change dated `replaces_effective_from`.
    Changes dated after the new date would override the edit, so they are removed. When the edit moves to a later date,
    the replaced change is removed too (the component then starts on the new date), unless `keep_current_settings`
    keeps it in effect until then. The baseline revision always stays. Returns what was removed (date and settings),
    oldest first, for the audit log."""
    removal = Q(effective_from__gt=effective_from)
    if replaces_effective_from < effective_from and not keep_current_settings:
        removal |= Q(effective_from=replaces_effective_from)
    superseded = component.revisions.filter(removal).exclude(effective_from=BASELINE_EFFECTIVE_FROM)
    removed = [
        {'effective_from': revision.effective_from, 'configuration': revision.configuration}
        for revision in superseded.order_by('effective_from')
    ]
    superseded.delete()
    return removed


def component_name_in_use(structure, name, exclude_pk=None):
    """True when another component of the structure has this name, now, in a scheduled change, or as its stored name."""
    wanted = name.strip().casefold()
    configured = {
        config['name'].casefold()
        for config in structure_component_configurations(structure, include_future=True)
        if config['id'] != str(exclude_pk)
    }
    stored = {
        stored_name.casefold()
        for stored_name in structure.components.exclude(pk=exclude_pk).values_list('name', flat=True)
    }
    return wanted in configured or wanted in stored


def create_component_code(structure, name):
    base = slugify(name).replace('-', '_').upper().strip('_') or 'COMPONENT'
    base = base[:40]
    candidate = base
    suffix = 2
    while structure.components.filter(code=candidate).exists():
        ending = f'_{suffix}'
        candidate = f'{base[:40 - len(ending)]}{ending}'
        suffix += 1
    return candidate


def affected_employee_count(structure):
    User = get_user_model()
    explicitly_assigned = EmployeeSalaryConfig.objects.filter(
        employee__is_active=True, employee__login_disabled=False,
        salary_structure=structure,
        is_active=True,
    )
    branch_names = list(
        BranchPayrollConfig.objects.filter(salary_structure=structure)
        .values_list('branch__branch_name', flat=True)
    )
    fallback = EmployeeSalaryConfig.objects.filter(
        is_active=True,
        salary_structure__isnull=True,
        employee__is_active=True, employee__login_disabled=False,
        employee__branch__in=branch_names,
    )
    if structure.is_default:
        branches_with_override = BranchPayrollConfig.objects.exclude(
            salary_structure__isnull=True,
        ).values_list('branch__branch_name', flat=True)
        fallback = fallback | EmployeeSalaryConfig.objects.filter(
            is_active=True,
            salary_structure__isnull=True,
            employee__is_active=True, employee__login_disabled=False,
        ).exclude(employee__branch__in=branches_with_override)
    assigned_ids = explicitly_assigned.values_list('employee_id', flat=True)
    fallback_ids = fallback.values_list('employee_id', flat=True)
    return User.objects.filter(pk__in=assigned_ids.union(fallback_ids)).distinct().count()
