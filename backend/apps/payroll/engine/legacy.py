"""
The payroll run: selects the cycle's eligible employees, bulk-fetches their configuration and stores one payslip each.

Originally extracted from apps/payroll/views/shared.py (Phase 7A), which still re-exports these names.

December 2026: the payslip itself is calculated by the CTC and statutory engine (services_engine_inputs builds its
inputs, services_payroll_engine.calculate_payslip computes it), the same code the CTC preview runs. Monthly CTC is no
longer paid as gross: gross = monthly fixed CTC - the employer contributions the company's CTC policy includes. PF uses
the dated statutory ceiling, statutory wages and the EPS split; every zero carries its reason in calculation_details.
The shadow engine (services_shadow_engine, arrears and what-if) is a separate, older calculation and no longer matches
this one.

December 2026: pay no longer depends on attendance (services_payroll_method). A run is calculated from Salary Setup alone, with
no loss of pay and the configured working days; attendance is read only to find a deactivated account's last day when no
approved last working day exists (eligibility and proration, never a deduction).
"""
from core.access import excluded_from_payroll
import logging
from collections import defaultdict
from datetime import date
from decimal import Decimal

from django.db import transaction
from django.db.models import Q

from apps.payroll.models import (
    PayrollCycle,
    EmployeePayslip,
    SalaryStructure,
    StatutoryConfig,
    PayrollSettings,
    PayrollAdjustment,
    EmployeeTaxDeclaration,
    EmployeePFSettings,
)
from apps.accounts.models import User
from apps.attendance.models import AttendanceRecord
from apps.branch.models import Branch
from apps.payroll.services_salary_structure import (
    effective_components, first_component_start_after, incomplete_structure_reason, leaves_ctc_unpaid,
)
from apps.payroll.services_payroll_method import WITHOUT_ATTENDANCE, reset_attendance_based_drafts
from apps.payroll.services_salary_timeline import (
    record_in_force, salary_segments, salary_starts_after, timelines,
)
from apps.payroll.services_payroll_status import account_disabled_q, payroll_inactive_employee_ids

logger = logging.getLogger(__name__)


# Kept for older importers (ECR fallback for payslips calculated before pf_wage_base was stored, the shadow run): the
# live engine reads effective-dated ceilings from services_pf_rules instead.
_PF_DEFAULT_RATE = Decimal('12.00')
_PF_DEFAULT_CEILING = Decimal('15000.00')

# Every field the old per-employee update_or_create() used to set — reused
# as bulk_update's field list so re-processing an existing payslip touches
# exactly the same columns as before.
_PAYSLIP_FIELDS = [
    'salary_structure',
    'annual_ctc', 'monthly_ctc', 'basic', 'hra', 'special_allowance', 'other_earnings',
    'other_deductions',
    'reimbursements', 'bonus', 'gross_earnings', 'total_working_days', 'lop_days',
    'lop_deduction', 'pf_wage_base', 'pf_employee', 'pf_employer', 'esi_employee', 'esi_employer',
    'pt_deduction', 'lwf_employee', 'lwf_employer', 'income_tax', 'adjustments_earning',
    'adjustments_deduction', 'total_deductions', 'net_pay', 'status',
    'vpf_employee', 'pf_eps_employer', 'pf_epf_employer', 'edli_employer', 'pf_admin_employer', 'gratuity_provision',
    'employer_contributions_total', 'statutory_wages', 'calculation_details', 'calculation_version', 'is_outdated',
    'outdated_reason',
]


class PayrollAlreadyProcessing(Exception):
    """Cycle wasn't in STATUS_ATTENDANCE_APPROVED at claim time — either
    already processed, or a concurrent request already claimed it."""


def _esi_contribution_period(for_date: date) -> tuple:
    """
    ESIC's contribution periods are fixed halves of the financial year —
    April to September, and October to March — not calendar months.
    Returns (period_start, period_end) for whichever period `for_date`
    falls in. Used so ESI eligibility can be checked against "was this
    employee covered anywhere earlier in the current period", not just
    the current month in isolation (see _compute_employee_payslip).
    """
    if 4 <= for_date.month <= 9:
        return date(for_date.year, 4, 1), date(for_date.year, 9, 30)
    if for_date.month >= 10:
        return date(for_date.year, 10, 1), date(for_date.year + 1, 3, 31)
    return date(for_date.year - 1, 10, 1), date(for_date.year, 3, 31)


def _lwf_due_this_cycle(statutory, cycle_month) -> bool:
    """Whether the configured LWF amount should be charged in a cycle whose
    payroll month is `cycle_month` (1-12, cycle.cycle_start's month — the
    same "which month is this cycle" convention PayrollAdjustment.month
    already uses elsewhere in this module).

    monthly    -> every cycle.
    annual/halfyearly -> only in the configured due month(s); an empty
    lwf_due_months means "not charged" (Option A — never overcharges while
    a state's due month(s) haven't been configured yet).
    """
    if not statutory or not statutory.lwf_applicable:
        return False
    if statutory.lwf_frequency == StatutoryConfig.LWF_MONTHLY:
        return True
    return cycle_month in (statutory.lwf_due_months or [])


def _compute_employee_payslip(
    salary_config, components, branch_config, statutory, adjustments, structure,
    lop_days=Decimal('0'), total_working_days=26, cycle_month=None,
    esi_covered_earlier_this_period=False, proration_factor=Decimal('1'),
    is_metro=False, tax_regime='new', declared_investments=None, *,
    period=None, employed_window=None, employee=None, employee_pf_settings=None, payroll_settings=None,
    has_tax_declaration=None, salary_segments=None,
) -> dict:
    """One employee's payslip fields for one period, from the calculation engine (services_ctc_breakdown /
    services_payroll_engine): CTC policy, statutory wages, effective-dated PF/EPS, ESI, PT, LWF and TDS.

    period: (first day, last day) of the payroll period; employed_window: the days employed inside it (a mid-period
    joiner or leaver). Callers that pass only proration_factor / cycle_month (the demo seed commands) get the calendar
    month and an equivalent window. lop_days is accepted for older callers and ignored: pay does not depend on
    attendance (services_payroll_method). salary_segments: [(SalarySegment, components)] when the salary changed inside the
    period; salary_config is then the last of them."""
    from apps.payroll.services_engine_inputs import build_engine_inputs, employed_window_from_factor, month_bounds
    from apps.payroll.services_payroll_engine import PeriodExtras, calculate_payslip

    if period is None:
        today = date.today()
        period = month_bounds(date(today.year, cycle_month, 1) if cycle_month else today)
    if employed_window is None:
        employed_window = employed_window_from_factor(period[0], period[1], Decimal(proration_factor))
    if payroll_settings is None:
        payroll_settings = PayrollSettings.objects.first()

    def _inputs(config, its_components, window):
        return build_engine_inputs(
            salary_config=config, components=its_components, branch_config=branch_config, statutory=statutory,
            payroll_settings=payroll_settings, period_start=period[0], period_end=period[1],
            employed_start=window[0], employed_end=window[1], employee=employee,
            employee_pf_settings=employee_pf_settings, is_metro=is_metro,
            esi_covered_earlier=esi_covered_earlier_this_period, total_working_days=total_working_days,
        )

    inputs, pf_meta = _inputs(salary_config, components, employed_window)
    segments = [
        _inputs(segment.record, its_components, (segment.start, segment.end))[0]
        for segment, its_components in salary_segments or []
    ]
    extras = PeriodExtras(
        cycle_month=cycle_month, adjustments=list(adjustments), tax_regime=tax_regime,
        declared_investments=declared_investments,
        has_tax_declaration=bool(declared_investments) if has_tax_declaration is None else has_tax_declaration,
        pf_meta=pf_meta,
    )
    return calculate_payslip(
        inputs, extras, structure=structure, annual_ctc=salary_config.annual_ctc, segments=segments,
    )


def process_payroll_cycle(cycle: PayrollCycle, selected_employee_codes=None) -> dict:
    """
    Compute and persist payslips for every eligible employee in `cycle`,
    or (optionally) only a selected subset of them — see
    _run_payroll_processing()'s docstring for selected_employee_codes.

    Same formulas/business rules as the original ProcessPayrollView loop —
    only the data-fetching and write strategy changed (Phase 2 performance
    optimization):
      - salary configs / branches / adjustments are fetched in 3 bulk
        queries total instead of up to 3 queries PER employee.
      - salary-structure components and state statutory config are cached
        per distinct structure/state instead of re-queried per employee.
      - payslips are written via one bulk_create + one bulk_update instead
        of one update_or_create call per employee.
      - the cycle is claimed via a single conditional UPDATE (atomic
        compare-and-swap on status) so two concurrent "Process Payroll"
        clicks can't both run the heavy loop — the second fails fast.

    Returns {'created_count': int, 'skipped': list[str], 'stale_payslips_removed': int}
    (the last: draft payslips of an unfinished attendance-based run removed before
    it was calculated again, see services_payroll_method).

    Raises PayrollAlreadyProcessing if the cycle isn't in
    STATUS_ATTENDANCE_APPROVED at claim time.
    """
    is_reprocess = cycle.status == PayrollCycle.STATUS_PAYSLIPS_GENERATED
    revert_status = (
        PayrollCycle.STATUS_PAYSLIPS_GENERATED
        if is_reprocess
        else PayrollCycle.STATUS_ATTENDANCE_APPROVED
    )

    claimed = PayrollCycle.objects.filter(
        pk=cycle.pk,
        status__in=[PayrollCycle.STATUS_ATTENDANCE_APPROVED, PayrollCycle.STATUS_PAYSLIPS_GENERATED],
    ).update(status=PayrollCycle.STATUS_PROCESSING)
    if not claimed:
        raise PayrollAlreadyProcessing(
            'Cycle is not awaiting processing — it may already be processing or processed.'
        )
    cycle.status = PayrollCycle.STATUS_PROCESSING

    try:
        return _run_payroll_processing(cycle, selected_employee_codes=selected_employee_codes)
    except Exception:
        logger.error('process_payroll_cycle failed for cycle %s — reverting status.', cycle.pk, exc_info=True)
        PayrollCycle.objects.filter(
            pk=cycle.pk, status=PayrollCycle.STATUS_PROCESSING,
        ).update(status=revert_status)
        cycle.status = revert_status
        raise


def _eligible_employees_qs(cycle: PayrollCycle):
    """The exact employee population Process Payroll considers for `cycle`: _employed_in_cycle_qs() without the people whose
    account is disabled."""
    return _employed_in_cycle_qs(cycle).exclude(account_disabled_q(cycle.cycle_start, cycle.cycle_end))


def account_disabled_employees_qs(cycle: PayrollCycle):
    """The people this cycle would pay if their account were not disabled. Run Payroll names them, so nobody goes unpaid unseen."""
    return _employed_in_cycle_qs(cycle).filter(account_disabled_q(cycle.cycle_start, cycle.cycle_end))


def _employed_in_cycle_qs(cycle: PayrollCycle):
    """The employee population of `cycle`, disabled accounts included,
    before any optional employee-selection filter and before the
    per-employee salary-config eligibility check (that part still requires
    a bulk fetch, so it stays inside _run_payroll_processing). Shared by
    _run_payroll_processing() and CycleEligibleEmployeesView so the
    "who will this touch" preview the frontend shows can never drift from
    what actually gets processed."""
    # Phase 4 Task B.3 — was .exclude(role__name__in=['system_admin']);
    # payroll-exclusion is now an explicit role attribute.
    active_qs = (
        User.objects.filter(is_active=True)
        .exclude(employee_id='')
        .exclude(excluded_from_payroll())
        # Onboarding employees (not yet logged in / activated) have no
        # business being paid or processed yet — see User.onboarded_q().
        .filter(User.onboarded_q())
    )

    # Mid-cycle leavers: an employee deactivated before this cycle is
    # processed was previously excluded outright by is_active=True above —
    # meaning someone who worked part of the cycle and then left (or was
    # offboarded) got zero payslip for the days they did work, not a
    # prorated one. Included here via a real, grounded signal — they have
    # actual AttendanceRecord rows inside this cycle's date range, proving
    # they were genuinely employed for at least part of it — rather than a
    # dedicated "relieving date" field, which doesn't exist on User today.
    # This eligibility rule is kept as it was when payroll stopped depending on attendance: it decides only whether a
    # deactivated account is included, never what anyone is paid.
    leaver_ids = (
        AttendanceRecord.objects
        .filter(employee__is_active=False, date__range=(cycle.cycle_start, cycle.cycle_end))
        .exclude(employee__employee_id='')
        .exclude(excluded_from_payroll('employee__'))
        .values_list('employee_id', flat=True)
        .distinct()
    )
    leaver_qs = User.objects.filter(id__in=leaver_ids)

    employees_qs = (active_qs | leaver_qs)

    # Joining-date gate (added to the onboarding / bank-data gate above, which is unchanged): nobody joining after the cycle
    # ends is processed, and a blank joining date is never eligible (HR is asked to correct it, see services_lifecycle_status).
    # Joining on the first day or during the cycle stays eligible and is prorated in _run_payroll_processing.
    employees_qs = employees_qs.filter(date_of_joining__lte=cycle.cycle_end)

    # Leaving gate: an approved last working day BEFORE the cycle starts means nothing is owed for this cycle (a last working
    # day inside the cycle stays eligible and is prorated to that day in _run_payroll_processing). Accounts are not deactivated
    # automatically at the last working day, so without this a terminated employee would be paid every month.
    from apps.accounts.services_lifecycle_status import ended_separation_q

    employees_qs = employees_qs.exclude(ended_separation_q(as_of=cycle.cycle_start))

    # HR marked them inactive for payroll in Salary Setup: not calculated, and not reported as skipped either.
    employees_qs = employees_qs.exclude(pk__in=payroll_inactive_employee_ids())

    if cycle.branch:
        employees_qs = employees_qs.filter(branch=cycle.branch.branch_name)

    return employees_qs


def _proration_start(employee, cycle):
    """First day of the cycle this employee is employed. Joining on or before the cycle start means the whole cycle; joining
    mid-cycle means from the joining date; joining AFTER the cycle end gives a start past the end, so the employed window is
    empty and the proration factor is 0 (such people are also filtered out of _eligible_employees_qs)."""
    joined = employee.date_of_joining
    if joined and joined > cycle.cycle_start:
        return joined
    return cycle.cycle_start


def _approved_last_working_days(employee_ids) -> dict:
    """employee id -> the latest approved last working day of the CURRENT employment (one query for everyone in the cycle).
    A separation from before the employee's current joining date (a rehire) is history and is ignored, and a later approved
    separation (an extension) replaces an earlier one."""
    from django.db.models import F, Max

    from apps.hrms.models import SEP_APPROVED, SeparationRequest

    return dict(
        SeparationRequest.objects.filter(
            employee_id__in=employee_ids, status=SEP_APPROVED, proposed_last_working_day__gte=F('employee__date_of_joining'),
        ).values('employee_id').annotate(last_day=Max('proposed_last_working_day')).values_list('employee_id', 'last_day')
    )


def _proration_end(employee, cycle, effective_start, *, last_working_day=None, attendance_dates=()):
    """Last day of the cycle this employee is employed, never past the cycle end:
      * an approved last working day inside the cycle ends the window on that day (the days after are not paid), for an
        active or a deactivated account alike: it is the termination date, so attendance never shortens it;
      * a deactivated account with no approved last working day is bounded by its latest attendance date in the cycle, the
        only end-of-employment date on record for it (and falls back to effective_start, zero employed days, when it has none);
      * otherwise the whole cycle to its end."""
    if last_working_day is not None:
        return min(cycle.cycle_end, last_working_day)
    if not employee.is_active:
        return min(cycle.cycle_end, max(attendance_dates)) if attendance_dates else effective_start
    return cycle.cycle_end


def _proration_windows(employees, cycle, attendance_dates_by_emp, last_working_day_by_emp) -> tuple[dict, dict]:
    """employee id -> (first day employed, last day employed) in the cycle, and employee id -> fraction of the cycle worked.
    Joining mid-cycle starts the window at the joining date; an approved last working day inside the cycle ends it on that day;
    anyone with an empty window (joined after the cycle, or last day before it) gets 0. attendance_dates_by_emp holds only
    deactivated accounts without an approved last working day (_leaver_attendance_dates)."""
    total_days_in_cycle = (cycle.cycle_end - cycle.cycle_start).days + 1
    window_by_emp: dict = {}
    factor_by_emp: dict = {}
    for employee in employees:
        effective_start = _proration_start(employee, cycle)
        effective_end = _proration_end(
            employee, cycle, effective_start,
            last_working_day=last_working_day_by_emp.get(employee.id),
            attendance_dates=attendance_dates_by_emp.get(employee.id, ()),
        )
        window_by_emp[employee.id] = (effective_start, effective_end)
        if effective_end < effective_start or total_days_in_cycle <= 0:
            factor_by_emp[employee.id] = Decimal('0')
        else:
            factor_by_emp[employee.id] = Decimal((effective_end - effective_start).days + 1) / Decimal(total_days_in_cycle)
    return window_by_emp, factor_by_emp


def _leaver_attendance_dates(cycle: PayrollCycle, employees, last_working_day_by_emp) -> dict:
    """employee id -> attendance dates inside the cycle, only for deactivated accounts with no approved last working day: the
    one end-of-employment date on record for them (_proration_end). Statuses are never read and nothing here changes pay.
    Nobody else's attendance is queried; with no such account there is no attendance query at all."""
    employee_ids = [e.id for e in employees if not e.is_active and e.id not in last_working_day_by_emp]
    dates_by_emp: dict = defaultdict(list)
    if not employee_ids:
        return dates_by_emp
    for employee_id, record_date in AttendanceRecord.objects.filter(
        employee_id__in=employee_ids, date__range=(cycle.cycle_start, cycle.cycle_end),
    ).values_list('employee_id', 'date'):
        dates_by_emp[employee_id].append(record_date)
    return dates_by_emp


class CyclePayslips:
    """What _calculate_cycle worked out: nothing in it is stored."""

    def __init__(self):
        self.computed: dict = {}         # employee pk -> payslip fields
        self.skipped: list[str] = []
        self.skipped_ids: list = []      # their draft payslip from an earlier run of this cycle is removed on saving
        self.starts_later_ids: list = []   # first salary starts after this cycle: left out, not reported, no payslip kept


def _run_payroll_processing(cycle: PayrollCycle, selected_employee_codes=None) -> dict:
    """The actual fetch/compute/write work, split out of process_payroll_cycle()
    only so the claim-revert-on-failure logic above can wrap it cleanly.

    selected_employee_codes: optional collection of `employee_id` code
    strings. None (the default) preserves the original behavior exactly —
    every eligible employee is processed. When provided, it's intersected
    with the same eligible queryset below via a single extra .filter(),
    so it adds no additional queries and can never widen the population
    (an out-of-branch/inactive/system_admin code simply won't match and is
    silently excluded, same as if it had never been selected)."""
    employees_qs = _eligible_employees_qs(cycle)
    if selected_employee_codes is not None:
        employees_qs = employees_qs.filter(employee_id__in=selected_employee_codes)
    result = _calculate_cycle(cycle, list(employees_qs.select_related('profile')))
    return _store_cycle_payslips(cycle, result)


def _calculate_cycle(cycle: PayrollCycle, employees: list, *, salary_records=None) -> CyclePayslips:
    """Works out `employees`' payslips for `cycle` without storing anything. salary_records (employee pk -> records, oldest
    first) replaces the stored salary history: the salary impact preview calculates a period on a history not saved yet."""
    default_structure = SalaryStructure.objects.filter(is_default=True, is_active=True).first()
    payroll_settings = PayrollSettings.objects.first()
    default_working_days = payroll_settings.default_working_days_per_month if payroll_settings else 26

    employee_ids = [e.id for e in employees]

    # ── Bulk fetch: every employee's salary history up to the end of the cycle (services_salary_timeline) ──
    # The salary in force on each day of the cycle pays it, never simply the latest record: a later hike must not change,
    # or remove, the pay of earlier months.
    records_by_employee = salary_records if salary_records is not None else timelines(employee_ids, until=cycle.cycle_end)

    # Nobody is paid before their salary's own effective date. Those whose first salary starts after this cycle are simply
    # left out; only someone with no salary at all is reported as skipped (HR has to set one).
    salary_starts_later = salary_starts_after(
        [pk for pk in employee_ids if not records_by_employee.get(pk)], cycle.cycle_end,
    )

    # ── Bulk fetch: every branch referenced by these employees ─────────────
    # (was: Branch.objects.filter(branch_name=employee.branch).first() inside the loop)
    branch_names = {e.branch for e in employees}
    branch_by_name = {
        b.branch_name: b
        for b in Branch.objects.filter(branch_name__in=branch_names)
                                .select_related('state', 'payroll_config__salary_structure')
                                .prefetch_related('payroll_config__revisions')
    }

    # ── Bulk fetch: employee PF settings (membership, EPS, higher wages, VPF) and profiles (date of birth, PF cover) ──
    pf_settings_by_employee = {
        row.employee_id: row for row in EmployeePFSettings.objects.filter(employee_id__in=employee_ids)
    }

    # ── Bulk fetch: this month's one-time adjustments for all employees ────
    # (was: PayrollAdjustment.objects.filter(employee=employee, month=adj_month) inside the loop)
    adj_month = cycle.cycle_start.replace(day=1)
    adjustments_by_employee = defaultdict(list)
    for adj in PayrollAdjustment.objects.filter(employee_id__in=employee_ids, month=adj_month):
        adjustments_by_employee[adj.employee_id].append(adj)

    # ── Bulk fetch: this cycle's financial-year tax declaration per employee ──
    # India's FY runs Apr-Mar; an employee who never submitted a declaration
    # for this FY gets the same REGIME_NEW / no-declared-investments default
    # EmployeeTaxDeclaration.tax_regime itself defaults to — see
    # services_income_tax.estimate_monthly_tds.
    fy_start = cycle.cycle_start.year if cycle.cycle_start.month >= 4 else cycle.cycle_start.year - 1
    tax_declaration_by_employee = {
        d.employee_id: d
        for d in EmployeeTaxDeclaration.objects.filter(
            employee_id__in=employee_ids, financial_year_start=fy_start,
        )
    }

    # ── Bulk fetch: ESI coverage earlier in the current contribution period ──
    period_start, _period_end = _esi_contribution_period(cycle.cycle_start)
    esi_covered_earlier_ids = set(
        EmployeePayslip.objects
        .filter(
            employee_id__in=employee_ids,
            cycle__cycle_start__gte=period_start,
            cycle__cycle_start__lt=cycle.cycle_start,
            esi_employer__gt=0,
        )
        .values_list('employee_id', flat=True)
        .distinct()
    )

    # ── Join/leave-date proration ──────────────────────────────────────────
    # Every earning component is prorated by employed_days_in_cycle / total_days_in_cycle: a mid-cycle joiner from the joining
    # date, a leaver up to the approved last working day (or, for a deactivated account with none, its last attendance date).
    # That is the only use of dates here: pay does not depend on attendance, so there is no loss of pay and every employee has
    # the configured working days (services_payroll_method).
    last_working_day_by_emp = _approved_last_working_days(employee_ids)
    window_by_emp, proration_factor_by_emp = _proration_windows(
        employees, cycle, _leaver_attendance_dates(cycle, employees, last_working_day_by_emp), last_working_day_by_emp,
    )

    # ── Per-distinct-structure / per-distinct-state caches ──────────────────
    # (was: structure.components.filter(...) and StatutoryConfig.objects.filter(...)
    #  re-run for every employee even when many employees share a structure/state)
    components_cache: dict = {}
    statutory_cache: dict = {}

    def _components_for(structure):
        cache_key = (structure.id, cycle.cycle_start)
        if cache_key not in components_cache:
            components_cache[cache_key] = effective_components(structure, cycle.cycle_start)
        return components_cache[cache_key]

    def _statutory_for(state):
        if state is None:
            return None
        if state.id not in statutory_cache:
            statutory_cache[state.id] = StatutoryConfig.objects.filter(state=state).first()
        return statutory_cache[state.id]

    result = CyclePayslips()
    later_start_by_structure = {}   # structure id -> first later component date, for the skip reason
    incomplete_by_structure = {}    # structure id -> which of its components start after this cycle begins, or None

    def _skip(employee, reason):
        result.skipped.append(f'{employee.full_name} ({reason})')
        result.skipped_ids.append(employee.id)

    def _structure_for(salary_config, branch_config):
        # Resolve structure: employee override -> branch -> default
        if salary_config.salary_structure is not None:
            return salary_config.salary_structure
        if branch_config and branch_config.salary_structure:
            return branch_config.salary_structure
        return default_structure

    def _no_components_reason(structure):
        # Every component of the structure starts after this cycle (or is switched off): calculating would only
        # produce an all-zero payslip. Saying when they do start points HR at the Effective From date to correct.
        if structure.id not in later_start_by_structure:
            later_start_by_structure[structure.id] = first_component_start_after(structure, cycle.cycle_start)
        later_start = later_start_by_structure[structure.id]
        starts = f'; they take effect from {later_start.isoformat()}' if later_start else ''
        return f'{structure.name} has no salary components in effect on {cycle.cycle_start.isoformat()}{starts}'

    def _incomplete_reason(structure):
        if structure.id not in incomplete_by_structure:
            incomplete_by_structure[structure.id] = incomplete_structure_reason(structure, cycle.cycle_start)
        return incomplete_by_structure[structure.id]

    for employee in employees:
        records = records_by_employee.get(employee.id, [])
        window = window_by_emp.get(employee.id, (cycle.cycle_start, cycle.cycle_end))
        segments = salary_segments(records, *window)
        # No segment: nothing employed in this cycle (calculated as a zero payslip, as before) or no salary yet.
        salary_config = segments[-1].record if segments else record_in_force(records, cycle.cycle_end)
        if salary_config is None and employee.id in salary_starts_later:
            result.starts_later_ids.append(employee.id)
            continue
        if salary_config is None:
            _skip(employee, f'no CTC in effect by {cycle.cycle_end.isoformat()}')
            continue

        branch_obj = branch_by_name.get(employee.branch)
        branch_config = getattr(branch_obj, 'payroll_config', None) if branch_obj else None
        structure = _structure_for(salary_config, branch_config)
        segment_structures = [_structure_for(segment.record, branch_config) for segment in segments] or [structure]
        if any(item is None for item in segment_structures):
            _skip(employee, 'no salary structure')
            continue
        without_components = next((item for item in segment_structures if not _components_for(item)), None)
        if without_components is not None:
            _skip(employee, _no_components_reason(without_components))
            continue
        statutory = _statutory_for(branch_obj.state) if branch_obj else None

        tax_declaration = tax_declaration_by_employee.get(employee.id)
        payslip = _compute_employee_payslip(
            salary_config, _components_for(structure), branch_config, statutory,
            adjustments_by_employee.get(employee.id, []), structure,
            total_working_days=default_working_days,
            cycle_month=cycle.cycle_start.month,
            esi_covered_earlier_this_period=employee.id in esi_covered_earlier_ids,
            proration_factor=proration_factor_by_emp.get(employee.id, Decimal('1')),
            is_metro=branch_obj.is_metro if branch_obj else False,
            tax_regime=tax_declaration.tax_regime if tax_declaration else EmployeeTaxDeclaration.REGIME_NEW,
            declared_investments=tax_declaration.declared_investments if tax_declaration else None,
            period=(cycle.cycle_start, cycle.cycle_end),
            employed_window=window,
            employee=employee,
            employee_pf_settings=pf_settings_by_employee.get(employee.id),
            payroll_settings=payroll_settings,
            has_tax_declaration=tax_declaration is not None,
            salary_segments=[
                (segment, _components_for(its_structure))
                for segment, its_structure in zip(segments, segment_structures)
            ] if len(segments) > 1 else None,
        )
        # Part of the structure starts later and the rest does not add up to the CTC: a payslip would pay, say, HRA alone.
        incomplete = next(filter(None, map(_incomplete_reason, segment_structures)), None)
        if incomplete and leaves_ctc_unpaid(payslip):
            _skip(employee, incomplete)
            continue
        result.computed[employee.id] = payslip
    return result


def _store_cycle_payslips(cycle: PayrollCycle, result: CyclePayslips) -> dict:
    """Stores the calculated payslips (one per employee and cycle: a draft is updated, never duplicated)."""
    computed = result.computed
    # ── Write phase: bulk_create + bulk_update instead of update_or_create per employee ──
    with transaction.atomic():
        # An unfinished run calculated with attendance before payroll stopped depending on it loses those draft payslips first,
        # so no old loss of pay survives this recalculation (services_payroll_method).
        stale_payslips_removed = reset_attendance_based_drafts(cycle)
        # Someone marked inactive, disabled, skipped this time, or whose salary now starts after this (still unreleased) cycle keeps no
        # stale draft payslip from when it was first calculated. A payslip that arrears or a reversal already refer to is
        # left alone (those only exist for paid payroll).
        disabled = User.objects.filter(account_disabled_q(cycle.cycle_start, cycle.cycle_end)).values('pk')
        disabled_drafts = EmployeePayslip.objects.filter(
            cycle=cycle, employee_id__in=disabled, arrears_lines__isnull=True, reversal_entries__isnull=True,
        ).count()
        EmployeePayslip.objects.filter(
            Q(employee_id__in=payroll_inactive_employee_ids())
            | Q(employee_id__in=[*result.skipped_ids, *result.starts_later_ids])
            | Q(employee_id__in=disabled),
            cycle=cycle, arrears_lines__isnull=True, reversal_entries__isnull=True,
        ).delete()
        existing_by_employee = {
            p.employee_id: p
            for p in EmployeePayslip.objects.filter(cycle=cycle, employee_id__in=list(computed.keys()))
        }

        to_create = []
        to_update = []
        for employee_id, fields in computed.items():
            existing = existing_by_employee.get(employee_id)
            if existing is not None:
                for field, value in fields.items():
                    setattr(existing, field, value)
                to_update.append(existing)
            else:
                to_create.append(EmployeePayslip(cycle=cycle, employee_id=employee_id, **fields))

        if to_create:
            EmployeePayslip.objects.bulk_create(to_create, batch_size=500)
        if to_update:
            EmployeePayslip.objects.bulk_update(to_update, _PAYSLIP_FIELDS, batch_size=500)

        cycle.status = PayrollCycle.STATUS_PAYSLIPS_GENERATED
        cycle.payroll_method = WITHOUT_ATTENDANCE   # what the stored payslips now are: calculated without attendance
        cycle.save(update_fields=['status', 'payroll_method', 'updated_at'])

    return {
        'created_count': len(computed), 'skipped': result.skipped, 'stale_payslips_removed': stale_payslips_removed,
        'salary_starts_later_count': len(result.starts_later_ids),
        # Who got nothing because their account is disabled, for the audit entry of the run: employee IDs, never names or amounts.
        'account_disabled': {
            'left_out': sorted(account_disabled_employees_qs(cycle).values_list('employee_id', flat=True)), 'drafts_removed': disabled_drafts,
        },
    }


__all__ = [
    'PayrollAlreadyProcessing',
    '_PF_DEFAULT_RATE',
    '_PF_DEFAULT_CEILING',
    '_PAYSLIP_FIELDS',
    '_esi_contribution_period',
    '_lwf_due_this_cycle',
    '_compute_employee_payslip',
    'process_payroll_cycle',
    '_eligible_employees_qs',
    '_run_payroll_processing',
]
