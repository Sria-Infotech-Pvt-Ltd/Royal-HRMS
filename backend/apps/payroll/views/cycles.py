import logging
from collections import defaultdict
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.shortcuts import get_object_or_404
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated

from core.responses import success, error, get_client_ip
from core.pagination import paginate, paginated_data
from core.permissions import has_perm as _has_perm
from apps.payroll.models import (
    PayrollCycle,
    PayrollSettings,
    EmployeePayslip,
    SalaryComponent,
    SalaryStructure,
    StatutoryConfig,
    PayrollAdjustment,
    ManagerAttendanceApproval,
    SalaryTransferBatch,
    BranchPayrollConfig,
    EmployeeSalaryConfig,
    PAYSLIP_TEMPLATE_STANDARD,
)
from apps.payroll.serializers import (
    PayrollCycleSerializer,
    ManagerAttendanceApprovalSerializer,
)
from apps.accounts.models import AuditLog, User
from apps.attendance.models import AttendanceRecord, AttendanceSettings
from apps.attendance.services_policy import late_mark_lop_days
from apps.branch.models import Branch
from apps.payroll.services_payroll_approval import (
    can_approve_l2, cycle_in_scope, cycle_population, employees_paid_in_other_cycles, is_configured,
    l1_condition, l1_is_complete, l2_approvers, overlapping_cycles, payroll_branch_ids, requires_l2,
    seed_configured_approvals, approval_status, payroll_rules_apply,
)
from apps.payroll import services_earned_salary as earned_salary
from apps.payroll.services_salary_components import (
    applicable_configs, applicable_segments, blend_specs, calculate, resolve_template_structure, specs_for_revision,
    specs_from_structure,
)

logger = logging.getLogger(__name__)

_PF_DEFAULT_RATE = Decimal('12.00')
_PF_DEFAULT_CEILING = Decimal('15000.00')

# Every field the old per-employee update_or_create() used to set — reused
# as bulk_update's field list so re-processing an existing payslip touches
# exactly the same columns as before.
_PAYSLIP_FIELDS = [
    'salary_structure',
    'annual_ctc', 'monthly_ctc', 'basic', 'hra', 'special_allowance', 'other_earnings', 'other_deductions',
    'reimbursements', 'bonus', 'gross_earnings', 'total_working_days', 'lop_days',
    'lop_deduction', 'pf_wage_base', 'pf_employee', 'pf_employer', 'esi_employee', 'esi_employer',
    'pt_deduction', 'lwf_employee', 'lwf_employer', 'adjustments_earning',
    'adjustments_deduction', 'total_deductions', 'net_pay', 'status',
    'earned_components', 'monthly_gross', 'earned_gross', 'earned_ctc', 'final_payable',
    'pa_withheld', 'pa_released',
    'template', 'adjustment_items', 'identity_snapshot',
]


def paise(value) -> Decimal:
    """An amount rounded to paise, half away from zero — how PostgreSQL rounds
    a value saved into a 2-decimal column, so the saved figure is unchanged."""
    return Decimal(str(value or 0)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


def _paise_sum(values) -> Decimal:
    return sum((paise(v) for v in values), Decimal('0.00'))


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
    total_working_days, lop_days=Decimal('0'), cycle_month=None,
    esi_covered_earlier_this_period=False, salary_days=None, not_employed_days=None,
    lop_deduction_enabled=True, proration_method=None, earned_rounding=None,
    pf_wages_on=None, pf_rounding=None, withhold_pa=False, pa_release=Decimal('0'),
) -> dict:
    """
    Pure calculation for one employee — byte-identical formulas to the
    original ProcessPayrollView loop body (Phase 2: only extracted into its
    own function so process_payroll_cycle() can call it once per employee
    against pre-fetched/cached inputs instead of querying inline).

    total_working_days is required, not defaulted, deliberately — its only
    caller resolves it from PayrollSettings.default_working_days_per_month
    (with an attendance-derived value preferred when available); this stays
    a pure function with no config lookups of its own, so a bare "26" can't
    silently drift back in as an unconfigurable fallback.
    """
    monthly_ctc = salary_config.monthly_ctc
    # `components` are ComponentSpecs — the revision's own snapshot, or the
    # live structure for older revisions (services_salary_components).
    # Basic is found by role and calculated first; deduction-type components
    # are subtracted below instead of being added to gross.
    breakdown = calculate(components, monthly_ctc)
    basic = breakdown.basic
    hra = breakdown.hra
    special_allowance = breakdown.special_allowance
    other_earnings_total = breakdown.other_earnings_total
    component_deductions = breakdown.other_deductions_total
    # JSONField can't store Decimal directly — cast to float for storage,
    # but keep the running totals in Decimal to avoid binary float noise.
    other_earnings = {name: float(amount) for name, amount in breakdown.other_earnings.items()}
    other_deductions = {name: float(amount) for name, amount in breakdown.other_deductions.items()}

    gross = basic + hra + special_allowance + other_earnings_total

    # LOP deduction — lop_days and total_working_days come from actual AttendanceRecord data.
    # salary_days: the branch's Salary Days Basis divisor (see salary_days_for);
    # None keeps the original divisor, the working days.
    lop_divisor = salary_days or total_working_days
    lop_deduction = (gross / lop_divisor) * lop_days if lop_divisor else Decimal('0')
    if not_employed_days is not None:
        # New rules: days outside the employment period are a separate pro-rata
        # deduction (not LOP); together they never exceed the monthly salary.
        not_employed = (gross / lop_divisor) * not_employed_days if lop_divisor and not_employed_days else Decimal('0')
        not_employed = min(not_employed, gross)
        lop_deduction = min(lop_deduction, gross - not_employed)
        if not_employed:
            other_deductions[PRORATION_LABEL] = float(not_employed)
            component_deductions += not_employed
    if not lop_deduction_enabled:
        # Branch Config → LOP deduction off: LOP days stay recorded, nothing is deducted.
        lop_deduction = Decimal('0')

    # Monthly vs earned components (services_earned_salary). Month Calculation Days =
    # the Salary Days Basis divisor; Pay Days = that less days not employed and LOP
    # (LOP only when the branch deducts it).
    rows = earned_salary.monthly_rows(components)
    component_wise = proration_method == BranchPayrollConfig.PRORATION_COMPONENT
    pay_days = max(Decimal(str(lop_divisor or 0)) - Decimal(str(not_employed_days or 0))
                   - (Decimal(str(lop_days)) if lop_deduction_enabled else Decimal('0')), Decimal('0'))
    if component_wise:
        rows = earned_salary.component_earned(rows, pay_days, lop_divisor, earned_rounding)
        # Proration is inside the earned amounts: no LOP / not-employed deduction line.
        if PRORATION_LABEL in other_deductions:
            component_deductions -= Decimal(str(other_deductions.pop(PRORATION_LABEL)))
        lop_deduction = Decimal('0')
    else:
        rows = earned_salary.allocated_earned(
            rows, paise(lop_deduction) + paise(other_deductions.get(PRORATION_LABEL, 0)))

    # PF: use branch config if present, else statutory defaults (12%/12%, Rs.15,000 ceiling)
    pf_applicable = branch_config.pf_applicable if branch_config is not None else True
    # Employee eligibility (EmployeeSalaryConfig.pf_eligible/esi_eligible/
    # pt_applicable): only an explicit False switches a deduction off — None
    # (the default) follows the policy exactly as before, and True can't
    # force a deduction the branch/state policy doesn't apply.
    if getattr(salary_config, 'pf_eligible', None) is False:
        pf_applicable = False
    pf_employee = Decimal('0')
    pf_employer = Decimal('0')
    pf_wage_base = Decimal('0')
    if pf_applicable:
        pf_ceiling  = branch_config.pf_wage_ceiling   if branch_config else _PF_DEFAULT_CEILING
        pf_emp_rate = branch_config.pf_employee_rate   if branch_config else _PF_DEFAULT_RATE
        pf_er_rate  = branch_config.pf_employer_rate   if branch_config else _PF_DEFAULT_RATE
        pf_wage_basis = (
            branch_config.pf_wage_basis if branch_config else BranchPayrollConfig.PF_WAGE_BASIC_ONLY
        )
        # 'basic_only' (default) preserves this branch's existing behavior.
        # 'basic_plus_allowances' follows the 2019 EPFO ruling (and
        # Razorpay's documented PF calculation): PF wages = Gross - HRA,
        # i.e. every allowance except HRA counts, not just basic. Opt-in
        # per branch via BranchPayrollConfig.pf_wage_basis — see that
        # field's help_text for why this isn't just silently switched over.
        if pf_wages_on == BranchPayrollConfig.PF_WAGES_EARNED:
            # Earned wages: the same components, as earned for the pay days.
            if pf_wage_basis == BranchPayrollConfig.PF_WAGE_BASIC_PLUS_ALLOWANCES:
                uncapped_pf_wage = sum((r['earned'] for r in rows if r['role'] != SalaryComponent.ROLE_HRA),
                                       Decimal('0'))
            else:
                uncapped_pf_wage = sum((r['earned'] for r in rows if r['role'] == SalaryComponent.ROLE_BASIC),
                                       Decimal('0'))
        elif pf_wage_basis == BranchPayrollConfig.PF_WAGE_BASIC_PLUS_ALLOWANCES:
            uncapped_pf_wage = basic + special_allowance + other_earnings_total
        else:
            uncapped_pf_wage = basic
        pf_wage_base = min(uncapped_pf_wage, pf_ceiling)
        # PF rounding: none (default) keeps the paisa amounts as before.
        pf_employee = earned_salary.round_earned(pf_wage_base * pf_emp_rate / 100, pf_rounding)
        pf_employer = earned_salary.round_earned(pf_wage_base * pf_er_rate / 100, pf_rounding)

    # ESI, PT, LWF: from the branch's state statutory config
    esi_employee = Decimal('0')
    esi_employer = Decimal('0')
    # Coverage doesn't lapse the instant gross crosses the ceiling in a
    # single month — once ESI-covered, an employee stays covered for the
    # rest of the current contribution period (Apr-Sep / Oct-Mar), per
    # ESIC rules. esi_covered_earlier_this_period is bulk-checked by the
    # caller against prior payslips this period (see _run_payroll_processing).
    if statutory and statutory.esi_applicable and getattr(salary_config, 'esi_eligible', None) is not False and (
        gross <= statutory.esi_wage_ceiling or esi_covered_earlier_this_period
    ):
        esi_employer = gross * statutory.esi_employer_rate / 100
        # An employee averaging at or below esi_daily_wage_exemption_threshold
        # is exempt from their OWN contribution share — the employer's share
        # is still due regardless; this is a deliberate asymmetric exemption,
        # not a skip of both sides.
        # Average daily wage = the month's wages ÷ its salary days (Salary Days
        # Basis) — the same as wages earned ÷ days paid, whatever the LOP. Not
        # ÷ (working days − LOP), which overstated it for anyone with few
        # working days or much LOP and so charged exempt low earners.
        daily_wage = gross / max(Decimal('1'), Decimal(str(lop_divisor or 0)))
        if daily_wage > statutory.esi_daily_wage_exemption_threshold:
            esi_employee = gross * statutory.esi_employee_rate / 100

    # PT
    pt_on = statutory and getattr(salary_config, 'pt_applicable', None) is not False
    # PT on the salary earned for the month (after LOP / days not employed), as the
    # wage register does (=IF(earned gross > 12,000, 200, 0)) — the default; or, when the
    # state's statutory config says so, on the full monthly gross (before LOP).
    if getattr(statutory, 'pt_wages_on', '') == StatutoryConfig.PT_ON_MONTHLY:
        pt_gross = gross
    else:
        pt_gross = sum((r['earned'] for r in rows), Decimal('0'))
    pt = Decimal(str(statutory.compute_pt(pt_gross))) if pt_on else Decimal('0')

    # LWF — only charged in the state's configured due cycle(s); see _lwf_due_this_cycle().
    lwf_due = _lwf_due_this_cycle(statutory, cycle_month)
    lwf_employee = statutory.lwf_employee_amount if lwf_due else Decimal('0')
    lwf_employer = statutory.lwf_employer_amount if lwf_due else Decimal('0')

    adj_earning = sum(
        (a.amount for a in adjustments if a.type in (PayrollAdjustment.ADDITION, PayrollAdjustment.ARREAR)),
        Decimal('0'),
    )
    adj_deduction = sum(
        (a.amount for a in adjustments if a.type == PayrollAdjustment.DEDUCTION),
        Decimal('0'),
    )

    # Stored figures reconcile exactly: every amount is rounded to paise (as the
    # database stores it) and the totals are built from those rounded parts, so
    # Gross Earnings - Total Deductions = Net Pay to the paisa. The statutory
    # and LOP bases above stay the component gross, unchanged.
    m = paise
    basic, hra, special_allowance = m(basic), m(hra), m(special_allowance)
    other_earnings = {name: float(m(amount)) for name, amount in breakdown.other_earnings.items()}
    other_deductions = {name: float(m(Decimal(str(amount)))) for name, amount in other_deductions.items()}
    lop_deduction, pf_wage_base = m(lop_deduction), m(pf_wage_base)
    pf_employee, pf_employer = m(pf_employee), m(pf_employer)
    esi_employee, esi_employer, pt = m(esi_employee), m(esi_employer), m(pt)
    lwf_employee, lwf_employer = m(lwf_employee), m(lwf_employer)
    adj_earning, adj_deduction = m(adj_earning), m(adj_deduction)

    monthly_gross = basic + hra + special_allowance + _paise_sum(other_earnings.values())
    earned_gross = sum((r['earned'] for r in rows), Decimal('0.00'))
    # Gross Earnings: the salary paid for the month plus additions / arrears (one-time
    # adjustments) — the same total the reimbursement & bonus step and
    # re-processing already save (recompute_payslip_totals), so an addition
    # is counted once, in gross, whichever path saved the payslip. Gross-based
    # proration: the monthly components (LOP is a deduction line); component-wise:
    # the earned components (no LOP line).
    gross_earnings = (earned_gross if component_wise else monthly_gross) + adj_earning
    total_deductions = (
        lop_deduction + pf_employee + esi_employee + pt + lwf_employee + adj_deduction
        + _paise_sum(other_deductions.values())
    )
    net_pay = gross_earnings - total_deductions

    # Final Payable = Net Pay - Performance Allowance withheld + released. The earned
    # PA (component role, prorated like every component) stays in gross and Net Pay.
    # Withholding never takes Final Payable below 0: it is reduced to what is payable.
    pa_released = m(pa_release or 0)
    pa_earned = sum((r['earned'] for r in rows if r['role'] == SalaryComponent.ROLE_PERFORMANCE_ALLOWANCE),
                    Decimal('0.00'))
    pa_withheld = m(pa_earned) if withhold_pa else Decimal('0.00')
    pa_withheld = max(min(pa_withheld, net_pay + pa_released), Decimal('0.00'))

    return {
        'salary_structure':      structure,
        'annual_ctc':            salary_config.annual_ctc,
        'monthly_ctc':           monthly_ctc,
        'basic':                 basic,
        'hra':                   hra,
        'special_allowance':     special_allowance,
        'other_earnings':        other_earnings,
        'other_deductions':      other_deductions,
        'reimbursements':        Decimal('0'),  # populated in wizard reimbursements step
        'bonus':                 Decimal('0'),  # populated in wizard bonuses step
        'gross_earnings':        gross_earnings,
        'total_working_days':    total_working_days,
        'lop_days':              lop_days,
        'lop_deduction':         lop_deduction,
        'pf_wage_base':          pf_wage_base,
        'pf_employee':           pf_employee,
        'pf_employer':           pf_employer,
        'esi_employee':          esi_employee,
        'esi_employer':          esi_employer,
        'pt_deduction':          pt,
        'lwf_employee':          lwf_employee,
        'lwf_employer':          lwf_employer,
        'adjustments_earning':   adj_earning,
        'adjustments_deduction': adj_deduction,
        'total_deductions':      total_deductions,
        'net_pay':               net_pay,
        'earned_components':     earned_salary.as_json(rows),
        'monthly_gross':         monthly_gross,
        'earned_gross':          earned_gross,
        # Earned salary + employer PF / ESI / LWF. One-time bonus, reimbursements,
        # additions and arrears are shown separately (not in Earned CTC).
        'earned_ctc':            earned_gross + pf_employer + esi_employer + lwf_employer,
        'final_payable':         net_pay - pa_withheld + pa_released,
        'pa_withheld':           pa_withheld,
        'pa_released':           pa_released,
        'status':                EmployeePayslip.STATUS_DRAFT,
    }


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

    Returns {'created_count': int, 'skipped': list[str]} — same shape
    ProcessPayrollView returned before.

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
    """The exact employee population Process Payroll considers for `cycle`,
    before any optional employee-selection filter and before the
    per-employee salary-config eligibility check (that part still requires
    a bulk fetch, so it stays inside _run_payroll_processing). Shared by
    _run_payroll_processing() and CycleEligibleEmployeesView so the
    "who will this touch" preview the frontend shows can never drift from
    what actually gets processed."""
    employees_qs = cycle_population(cycle)
    # Never pay anyone twice for the same period: employees who already have
    # a payslip in another active, overlapping cycle (e.g. a company-wide and
    # a branch cycle) are left out.
    paid_elsewhere = employees_paid_in_other_cycles(cycle)
    if paid_elsewhere:
        employees_qs = employees_qs.exclude(pk__in=paid_elsewhere)
    if payroll_rules_apply(cycle):
        # Joins after / left before the cycle, or a Full & Final statement covers it.
        employees = list(employees_qs)
        excluded, _rows = employment_review(cycle, employees, employment_facts(employees))
        if excluded:
            employees_qs = employees_qs.exclude(pk__in=excluded)
    return employees_qs


# ── Leave LOP & employment-period rules (Payroll Settings → lop_rules_from) ──

PRORATION_LABEL = 'Not employed days (pro-rata)'


def weekly_offs_bulk(employees, start, end) -> dict:
    """{employee_id: {date: weekly-off day names}} for [start, end]. Same rules
    as WeeklyOffCacheService.get_effective_range (employee assignment, else the
    company default), with one query for all employees."""
    from datetime import timedelta
    from apps.attendance.models import EmployeeWeeklyOffAssignment
    from core.cache_service import WeeklyOffCacheService
    assignments = defaultdict(list)
    for a in (EmployeeWeeklyOffAssignment.objects
              .filter(employee_id__in=[e.id for e in employees], effective_from__lte=end)
              .filter(Q(effective_to__isnull=True) | Q(effective_to__gte=start)).select_related('policy')):
        assignments[a.employee_id].append(a)
    default = WeeklyOffCacheService.get()
    out = {}
    for e in employees:
        days, cur = {}, start
        while cur <= end:
            match = next((a for a in assignments[e.id] if a.covers(cur)), None)
            days[cur] = set(match.policy.weekly_off_days) if match else default
            cur += timedelta(days=1)
        out[e.id] = days
    return out


def employment_facts(employees) -> dict:
    """{employee_id: {'doj', 'lwd', 'pending_lwd', 'final_settlement'}} — joining
    date, the approved separation's last working day, a separation still awaiting
    approval, and whether a Full & Final statement is uploaded for it."""
    from apps.hrms.models import (APPROVAL_APPROVED, SEP_APPROVED, SEP_CANCELLED, SEP_CLEARANCE_FINANCE,
                                  SEP_DOC_FULL_FINAL_STATEMENT, SEP_REJECTED, SeparationClearance,
                                  SeparationDocument, SeparationRequest)
    facts = {e.id: {'doj': e.date_of_joining, 'lwd': None, 'pending_lwd': None, 'final_settlement': False,
                    'separation_id': None} for e in employees}
    for sep in (SeparationRequest.objects.filter(employee_id__in=list(facts))
                .exclude(status__in=[SEP_REJECTED, SEP_CANCELLED]).order_by('created_at')
                .values('id', 'employee_id', 'status', 'proposed_last_working_day')):
        f = facts[sep['employee_id']]
        if sep['status'] == SEP_APPROVED:                       # the latest approved one wins
            f['lwd'], f['separation_id'] = sep['proposed_last_working_day'], sep['id']
        else:
            f['pending_lwd'] = sep['proposed_last_working_day']
    sep_ids = [f['separation_id'] for f in facts.values() if f['separation_id']]
    with_fnf = set(SeparationDocument.objects.filter(
        request_id__in=sep_ids, document_type=SEP_DOC_FULL_FINAL_STATEMENT).values_list('request_id', flat=True))
    with_fnf |= set(SeparationClearance.objects.filter(
        request_id__in=sep_ids, clearance_type=SEP_CLEARANCE_FINANCE, status=APPROVAL_APPROVED,
    ).values_list('request_id', flat=True))
    for f in facts.values():
        f['final_settlement'] = f['separation_id'] in with_fnf
    return facts


def employment_review(cycle, employees, facts) -> tuple:
    """(employee ids left out of this cycle, HR review rows) under the new rules.
    Left out: joins after the cycle, left before it, or joining date after the
    last working day. A Full & Final statement / finance clearance is flagged for
    review, never a reason to withhold earned salary."""
    excluded, rows = set(), []

    def row(e, reason, when=None):
        rows.append({'id': str(e.id), 'employee_id': e.employee_id or '', 'full_name': e.full_name or '',
                     'effective_from': when.isoformat() if when else None, 'reason': reason})

    for e in employees:
        f = facts[e.id]
        doj, lwd = f['doj'], f['lwd']
        if doj and lwd and doj > lwd:
            excluded.add(e.id); row(e, 'invalid_employment_dates', doj)
        elif doj and doj > cycle.cycle_end:
            excluded.add(e.id); row(e, 'joins_after_cycle', doj)
        elif lwd and lwd < cycle.cycle_start:
            excluded.add(e.id); row(e, 'left_before_cycle', lwd)
        else:
            if not doj:
                row(e, 'joining_date_missing')
            elif doj > cycle.cycle_start:
                row(e, 'joined_mid_cycle', doj)
            if lwd and lwd <= cycle.cycle_end:
                row(e, 'final_month', lwd)
                if f['final_settlement']:
                    # The separation workflow keeps a Full & Final document / finance
                    # clearance, not whether this salary was paid in it: paid here, flagged.
                    row(e, 'final_settlement_review', lwd)
            if f['pending_lwd'] and f['pending_lwd'] <= cycle.cycle_end:
                row(e, 'separation_pending', f['pending_lwd'])
    return excluded, rows


class PayrollDays:
    """Days for one cycle under the new rules, kept apart:
      working days    — attendance working days inside the employment period
                        (leave on a weekly off / holiday is not a working day);
      LOP days        — per date, the larger of attendance LOP (absent 1, half day
                        0.5) and approved-leave LOP (unpaid leave, or the part of
                        a leave its policy converted to LOP), so a date is never
                        deducted twice; plus late-mark LOP;
      not-employed    — days of the cycle before joining / after the last working
                        day, deducted separately (pro-rata), never as LOP;
      salary days     — the branch's Salary Days Basis divisor.
    Leave days follow the leave policy (weekly offs, holidays, sandwich), the
    same counting as the leave module; leave LOP uses its last counted days
    (balance is used first)."""

    def __init__(self, cycle, employees):
        from apps.hrms.models import REQ_APPROVED, LeaveRequest
        self.cycle = cycle
        self.facts = employment_facts(employees)
        self.leaves = defaultdict(list)
        lo, hi = cycle.cycle_start, cycle.cycle_end
        for lr in (LeaveRequest.objects.filter(employee_id__in=[e.id for e in employees], status=REQ_APPROVED,
                                               start_date__lte=cycle.cycle_end, end_date__gte=cycle.cycle_start)
                   .exclude(cancellation_status=LeaveRequest.CANCELLATION_APPROVED)):
            self.leaves[lr.employee_id].append(lr)
            lo, hi = min(lo, lr.start_date), max(hi, lr.end_date)
        self.lo, self.hi = lo, hi
        self.offs = weekly_offs_bulk(employees, lo, hi)
        self._holidays = {}

    def holidays(self, branch):
        if branch not in self._holidays:
            from core.cache_service import HolidayCacheService
            self._holidays[branch] = set(HolidayCacheService.get_holiday_dates(self.lo, self.hi, branch or ''))
        return self._holidays[branch]

    def weekly_off(self, emp, d):
        return d.strftime('%A').lower() in self.offs[emp.id].get(d, ())

    def is_off(self, emp, d):
        return self.weekly_off(emp, d) or d in self.holidays(emp.branch)

    def window(self, emp):
        f = self.facts[emp.id]
        start = max(self.cycle.cycle_start, f['doj']) if f['doj'] else self.cycle.cycle_start
        end = min(self.cycle.cycle_end, f['lwd']) if f['lwd'] else self.cycle.cycle_end
        return start, end

    def _scheduled_days(self, emp, start, end):
        """Days from start to end that are not the employee's scheduled weekly off
        (holidays included) — the Scheduled working days basis."""
        from datetime import timedelta
        n, d = 0, start
        while d <= end:
            n += not self.weekly_off(emp, d)
            d += timedelta(days=1)
        return n

    def _scheduled(self, emp, start, end):
        from datetime import timedelta
        n, d = 0, start
        while d <= end:
            n += not self.is_off(emp, d)
            d += timedelta(days=1)
        return n

    def leave_lop(self, emp) -> dict:
        """{date: LOP day fraction} from approved leave."""
        from datetime import timedelta
        from apps.hrms.models import DURATION_FULL, LEAVE_LWP
        from core.cache_service import LeavePolicyCacheService
        out = defaultdict(Decimal)
        for lr in self.leaves.get(emp.id, ()):
            unpaid = lr.leave_type == LEAVE_LWP or lr.is_lwp
            lop = Decimal(str(lr.lop_days or 0))
            if not unpaid and lop <= 0:
                continue
            if lr.duration != DURATION_FULL:
                days = [(lr.start_date, Decimal('0.5'))]
            else:
                policy = LeavePolicyCacheService.get(lr.leave_type)
                count_offs = getattr(policy, 'count_weekoffs_as_leave', False)
                sandwich = getattr(policy, 'sandwich_leave_enabled', False)
                count_hol = getattr(policy, 'count_holidays_as_leave', False)
                days, d = [], lr.start_date
                while d <= lr.end_date:           # same counting as leave.views._calc_working_days
                    is_hol = d in self.holidays(emp.branch)
                    if not (is_hol and not count_hol) and (sandwich or not (self.weekly_off(emp, d) and not count_offs)):
                        days.append((d, Decimal('1')))
                    d += timedelta(days=1)
            if not unpaid:                        # balance first: the last `lop` counted days are unpaid
                picked, left = [], lop
                for d, w in reversed(days):
                    if left <= 0:
                        break
                    picked.append((d, min(w, left)))
                    left -= min(w, left)
                days = picked
            for d, w in days:
                out[d] = max(out[d], w)           # overlapping leaves: once per date
        return out

    def days_for(self, emp, branch_config, statuses, late_dates, late_rules) -> dict:
        c = self.cycle
        start, end = self.window(emp)
        inside = {d: s for d, s in statuses.items() if start <= d <= end}
        working = sum(1 for d, s in inside.items() if s not in _NON_WORKING_STATUSES
                      and not (s == AttendanceRecord.STATUS_ON_LEAVE and self.is_off(emp, d)))
        if not inside:                            # no attendance yet: scheduled working days
            working = self._scheduled(emp, start, end)
        basis = getattr(branch_config, 'salary_days_basis', '') or BranchPayrollConfig.SALARY_DAYS_WORKING
        scheduled_basis = basis == BranchPayrollConfig.SALARY_DAYS_SCHEDULED
        # Calendar days with non-payable weekdays (e.g. Sunday): those days are outside the
        # salary days, so nothing on them is deducted again as LOP.
        excluded = excluded_weekdays(branch_config)
        att, off_day_absences = {}, []
        for d, s in inside.items():
            if s not in (AttendanceRecord.STATUS_ABSENT, AttendanceRecord.STATUS_HALF_DAY):
                continue
            if excluded and _weekday(d) in excluded:
                continue
            if (scheduled_basis or excluded) and self.is_off(emp, d):
                # Scheduled basis / paid weekly offs: a weekly off / holiday is outside the
                # working schedule, so an absence recorded on it is not attendance LOP (listed
                # for review; leave LOP still follows the leave policy, HR can enter Payroll Days).
                off_day_absences.append(d.isoformat())
                continue
            att[d] = Decimal('1') if s == AttendanceRecord.STATUS_ABSENT else Decimal('0.5')
        # Leave LOP keeps the leave policy (sandwich, weekly offs, holidays) on payable days;
        # a non-payable weekday is not in the salary days, so it is never deducted.
        leave = {d: w for d, w in self.leave_lop(emp).items()
                 if start <= d <= end and not (excluded and _weekday(d) in excluded)}
        lop = sum((max(att.get(d, Decimal('0')), leave.get(d, Decimal('0'))) for d in set(att) | set(leave)), Decimal('0'))
        late = late_mark_lop_days([d for d in late_dates if start <= d <= end
                                   and not (excluded and _weekday(d) in excluded)], late_rules)
        cycle_days = (c.cycle_end - c.cycle_start).days + 1
        outside = cycle_days - ((end - start).days + 1)
        if basis == BranchPayrollConfig.SALARY_DAYS_CALENDAR and excluded:
            # Salary days = the cycle's days less its non-payable weekdays (per period, never
            # a fixed number); not employed = such payable days outside the employment period.
            from datetime import timedelta
            salary_days = payable_days(c.cycle_start, c.cycle_end, excluded)
            not_employed = (payable_days(c.cycle_start, start - timedelta(days=1), excluded)
                            + payable_days(end + timedelta(days=1), c.cycle_end, excluded))
        elif basis == BranchPayrollConfig.SALARY_DAYS_CALENDAR:
            salary_days, not_employed = cycle_days, outside
        elif basis == BranchPayrollConfig.SALARY_DAYS_FIXED_30:
            # Employed calendar days are paid, at most 30; the whole cycle is 30 of 30
            # whatever its length. Joining on the 31st pays 1 day, never 0 or negative.
            employed = (end - start).days + 1
            salary_days, not_employed = 30, (0 if outside == 0 else 30 - min(employed, 30))
        elif scheduled_basis:
            # Month Calculation Days = cycle days less the employee's scheduled weekly
            # offs (holidays stay inside, paid); not employed = such days outside the
            # employment period; eligible (working) days = the rest. Attendance records
            # never change the divisor: a day without a record stays in it, unverified
            # (the attendance gate holds approval until it is resolved).
            from datetime import timedelta
            salary_days = self._scheduled_days(emp, c.cycle_start, c.cycle_end)
            not_employed = (self._scheduled_days(emp, c.cycle_start, start - timedelta(days=1))
                            + self._scheduled_days(emp, end + timedelta(days=1), c.cycle_end))
            working = salary_days - not_employed
        else:
            basis = BranchPayrollConfig.SALARY_DAYS_WORKING
            from datetime import timedelta
            not_employed = (self._scheduled(emp, c.cycle_start, start - timedelta(days=1))
                            + self._scheduled(emp, end + timedelta(days=1), c.cycle_end))
            salary_days = working + not_employed
        return {
            'working_days': working, 'lop_days': lop + late, 'not_employed_days': not_employed,
            'salary_days_basis': basis, 'salary_days': salary_days,
            'snapshot': {
                'payroll_rules': 'lop_and_proration', 'employment_from': start.isoformat(),
                'employment_to': end.isoformat(), 'not_employed_days': not_employed,
                'attendance_lop_days': str(sum(att.values(), Decimal('0'))),
                'leave_lop_days': str(sum(leave.values(), Decimal('0'))), 'late_lop_days': str(late),
                'day_counts': attendance_day_counts(inside, start, end, weekly_off=lambda d: self.weekly_off(emp, d),
                                                    holidays=self.holidays(emp.branch), leave_lop=leave),
                **({'off_day_absences_not_deducted': off_day_absences} if (scheduled_basis or excluded) else {}),
                **({'salary_excluded_weekdays': [w for w in BranchPayrollConfig.WEEKDAYS if w in excluded]}
                   if basis == BranchPayrollConfig.SALARY_DAYS_CALENDAR and excluded else {}),
            },
        }


def attendance_gaps(cycle, employees) -> list:
    """Warning only: per employee, working days with no attendance record and
    days with an incomplete record (status Incomplete, or a punch-in without a
    punch-out or the reverse), up to yesterday. Days before joining / after
    the last working day, weekly offs, holidays and approved leave are skipped.
    Nothing is marked or deducted."""
    from datetime import timedelta
    from apps.hrms.models import REQ_APPROVED, LeaveRequest
    last = min(cycle.cycle_end, timezone.localdate() - timedelta(days=1))
    if last < cycle.cycle_start or not employees:
        return []
    facts = employment_facts(employees)
    offs = weekly_offs_bulk(employees, cycle.cycle_start, last)
    holidays = {}
    ids = [e.id for e in employees]
    recs = defaultdict(dict)
    for r in AttendanceRecord.objects.filter(employee_id__in=ids, date__range=(cycle.cycle_start, last)).values(
            'employee_id', 'date', 'status', 'first_punch_in', 'last_punch_out'):
        recs[r['employee_id']][r['date']] = r
    leave_days = defaultdict(set)
    for lr in (LeaveRequest.objects.filter(employee_id__in=ids, status=REQ_APPROVED, start_date__lte=last,
                                           end_date__gte=cycle.cycle_start)
               .exclude(cancellation_status=LeaveRequest.CANCELLATION_APPROVED)
               .values('employee_id', 'start_date', 'end_date')):
        d = lr['start_date']
        while d <= lr['end_date']:
            leave_days[lr['employee_id']].add(d)
            d += timedelta(days=1)
    no_punch_check = {AttendanceRecord.STATUS_ON_LEAVE, AttendanceRecord.STATUS_WEEKLY_OFF,
                      AttendanceRecord.STATUS_HOLIDAY, AttendanceRecord.STATUS_ABSENT}
    rows = []
    for e in employees:
        f = facts[e.id]
        start = max(cycle.cycle_start, f['doj']) if f['doj'] else cycle.cycle_start
        end = min(last, f['lwd']) if f['lwd'] else last
        if e.branch not in holidays:
            from core.cache_service import HolidayCacheService
            holidays[e.branch] = set(HolidayCacheService.get_holiday_dates(cycle.cycle_start, last, e.branch or ''))
        missing, d = [], start
        while d <= end:
            if (d not in recs[e.id] and d not in leave_days[e.id] and d not in holidays[e.branch]
                    and d.strftime('%A').lower() not in offs[e.id].get(d, ())):
                missing.append(d.isoformat())
            d += timedelta(days=1)
        incomplete = sorted(
            r['date'].isoformat() for r in recs[e.id].values() if start <= r['date'] <= end and (
                r['status'] == AttendanceRecord.STATUS_INCOMPLETE
                or (r['status'] not in no_punch_check and bool(r['first_punch_in']) != bool(r['last_punch_out']))))
        if missing or incomplete:
            rows.append({'employee_uuid': str(e.id), 'employee_id': e.employee_id or '', 'full_name': e.full_name or '',
                         'missing_count': len(missing), 'missing_dates': missing,
                         'incomplete_count': len(incomplete), 'incomplete_dates': incomplete})
    return rows


class CycleAttendance:
    """Daily attendance, late-mark rules and (new rules) leave / employment data for
    a cycle's employees, bulk-loaded once. days() gives each employee's payroll
    days exactly as processing uses them — shared by processing and the
    payroll-days screen, so the two never disagree."""

    def __init__(self, cycle, employees, default_working_days=None):
        if default_working_days is None:
            settings_obj = PayrollSettings.objects.first()
            default_working_days = settings_obj.default_working_days_per_month if settings_obj else 26
        self.cycle, self.default_working_days = cycle, default_working_days
        att_settings = (AttendanceSettings.objects.select_related('late_mark_rules').filter(is_active=True).first())
        self.late_mark_rules = getattr(att_settings, 'late_mark_rules', None) if att_settings else None
        self.status = defaultdict(dict)
        self.absent, self.half, self.working = defaultdict(int), defaultdict(int), defaultdict(int)
        self.late_dates = defaultdict(list)
        for rec in AttendanceRecord.objects.filter(
            employee_id__in=[e.id for e in employees], date__range=(cycle.cycle_start, cycle.cycle_end),
        ).only('employee_id', 'status', 'date', 'late_excused'):
            self.status[rec.employee_id][rec.date] = rec.status
            if rec.status not in _NON_WORKING_STATUSES:
                self.working[rec.employee_id] += 1
            if rec.status == AttendanceRecord.STATUS_ABSENT:
                self.absent[rec.employee_id] += 1
            elif rec.status == AttendanceRecord.STATUS_HALF_DAY:
                self.half[rec.employee_id] += 1
            elif rec.status == AttendanceRecord.STATUS_LATE and not rec.late_excused:
                # "Late (Excused)" — an approved late-arrival justification — is
                # not a late mark. Pending / rejected justifications stay late.
                self.late_dates[rec.employee_id].append(rec.date)
        # New rules (Payroll Settings → LOP & proration rules from): bulk-loaded once.
        self.payroll_days = PayrollDays(cycle, employees) if payroll_rules_apply(cycle) else None

    def has_records(self, employee) -> bool:
        return bool(self.status.get(employee.id))

    def days(self, employee, branch_config) -> dict:
        """{working_days, lop_days (calculated), salary_days_basis, salary_days,
        not_employed_days (None under the original rules), snapshot}."""
        cycle = self.cycle
        statuses = self.status.get(employee.id, {})
        if self.payroll_days is not None:
            d = self.payroll_days.days_for(employee, branch_config, statuses,
                                           self.late_dates.get(employee.id, ()), self.late_mark_rules)
            return {**d, 'snapshot': dict(d['snapshot'])}
        excluded = excluded_weekdays(branch_config)
        late_dates = [d for d in self.late_dates.get(employee.id, ()) if not (excluded and _weekday(d) in excluded)]
        late_lop = late_mark_lop_days(late_dates, self.late_mark_rules)
        lop = Decimal(self.absent.get(employee.id, 0)) + Decimal(self.half.get(employee.id, 0)) * Decimal('0.5') + late_lop
        if excluded:
            # Non-payable weekdays are outside the salary days: an absence on one is not LOP.
            for d, s in statuses.items():
                if _weekday(d) in excluded:
                    lop -= (Decimal('1') if s == AttendanceRecord.STATUS_ABSENT
                            else Decimal('0.5') if s == AttendanceRecord.STATUS_HALF_DAY else Decimal('0'))
        # Actual working days from attendance records; else PayrollSettings.default_working_days_per_month.
        working = self.working.get(employee.id) or self.default_working_days
        # The employee's branch decides the LOP divisor — the same in branch and
        # company-wide runs, whoever processes them.
        basis, salary_days = salary_days_for(branch_config, cycle, working)
        snapshot = {'day_counts': attendance_day_counts(statuses, cycle.cycle_start, cycle.cycle_end)}
        if basis == BranchPayrollConfig.SALARY_DAYS_CALENDAR and excluded:
            snapshot['salary_excluded_weekdays'] = [w for w in BranchPayrollConfig.WEEKDAYS if w in excluded]
        return {'working_days': working, 'lop_days': lop, 'salary_days_basis': basis, 'salary_days': salary_days,
                'not_employed_days': None, 'snapshot': snapshot}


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
    default_structure = SalaryStructure.objects.filter(is_default=True, is_active=True).first()
    payroll_settings = PayrollSettings.objects.first()
    default_working_days = (
        payroll_settings.default_working_days_per_month if payroll_settings else 26
    )

    employees_qs = _eligible_employees_qs(cycle)
    if selected_employee_codes is not None:
        employees_qs = employees_qs.filter(employee_id__in=selected_employee_codes)

    employees = list(employees_qs)
    employee_ids = [e.id for e in employees]

    # ── Bulk fetch: the salary revision in force for this cycle, per employee ──
    # By effective date, so a future-dated revision doesn't leave the months
    # before it without a salary (see services_salary_components._applicable).
    salary_config_by_employee = applicable_configs(employee_ids, cycle.cycle_end)
    # A revision starting inside the cycle (mid-month increment): each revision is
    # paid for its own days (mid_month_components).
    segments_by_employee = applicable_segments(employee_ids, cycle.cycle_start, cycle.cycle_end)

    # ── Bulk fetch: every branch referenced by these employees ─────────────
    # (was: Branch.objects.filter(branch_name=employee.branch).first() inside the loop)
    branch_names = {e.branch for e in employees}
    branch_by_name = {
        b.branch_name: b
        for b in Branch.objects.filter(branch_name__in=branch_names)
                                .select_related('state', 'payroll_config__salary_structure')
    }

    # ── Bulk fetch: this month's one-time adjustments for all employees ────
    # (was: PayrollAdjustment.objects.filter(employee=employee, month=adj_month) inside the loop)
    adj_month = cycle.cycle_start.replace(day=1)
    adjustments_by_employee = defaultdict(list)
    for adj in PayrollAdjustment.objects.filter(employee_id__in=employee_ids, month=adj_month):
        adjustments_by_employee[adj.employee_id].append(adj)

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

    # ── Bulk fetch: daily attendance, LOP rules and payroll-days overrides ──
    attendance = CycleAttendance(cycle, employees, default_working_days)
    from apps.payroll.services_payroll_days import overrides_by_employee, resolve_override
    overrides = overrides_by_employee(cycle)
    # Performance Allowance balances from finalised payslips (this cycle excluded, so
    # Recompute never counts its own withholding / release).
    from apps.payroll import services_pa_withholding as pa_ledger
    pa_balances = pa_ledger.balances(employee_ids, exclude_cycle=cycle)

    # ── Per-distinct-structure / per-distinct-state caches ──────────────────
    # (was: structure.components.filter(...) and StatutoryConfig.objects.filter(...)
    #  re-run for every employee even when many employees share a structure/state)
    components_cache: dict = {}
    statutory_cache: dict = {}

    def _components_for(structure):
        if structure.id not in components_cache:
            components_cache[structure.id] = list(
                structure.components.filter(is_active=True).order_by('order')
            )
        # Fresh specs per employee: calculate() writes amounts onto them.
        return specs_from_structure(components_cache[structure.id])

    def _statutory_for(state):
        if state is None:
            return None
        if state.id not in statutory_cache:
            statutory_cache[state.id] = StatutoryConfig.objects.filter(state=state).first()
        return statutory_cache[state.id]

    computed = {}   # employee_id -> payslip fields dict
    skipped = []
    company_header = _company_header()
    company_template = (payroll_settings.payslip_template if payroll_settings else '') or PAYSLIP_TEMPLATE_STANDARD

    for employee in employees:
        salary_config = salary_config_by_employee.get(employee.id)
        if salary_config is None:
            skipped.append(employee.full_name)
            continue

        branch_obj = branch_by_name.get(employee.branch)
        branch_config = getattr(branch_obj, 'payroll_config', None) if branch_obj else None

        # The revision's own components; older revisions without a snapshot
        # resolve the live structure as before: employee override -> branch -> default.
        components, structure = specs_for_revision(
            salary_config, employee, branch_config=branch_config,
            default_structure=default_structure, structure_specs=_components_for,
        )
        if components is None:
            skipped.append(f'{employee.full_name} (no structure)')
            continue
        salary_split = None
        segments = segments_by_employee.get(employee.id) or []
        if len(segments) > 1 and segments[-1][0].pk == salary_config.pk:
            components, salary_split = mid_month_components(
                segments, employee, branch_config, default_structure, _components_for)
            if components is None:
                skipped.append(f'{employee.full_name} (no structure for an earlier salary revision this month)')
                continue
        statutory = _statutory_for(branch_obj.state) if branch_obj else None
        adjustments = adjustments_by_employee.get(employee.id, [])

        d = attendance.days(employee, branch_config)
        emp_working_days, emp_lop = d['working_days'], d['lop_days']
        days_basis, salary_days = d['salary_days_basis'], d['salary_days']
        not_employed_days, rule_snapshot = d['not_employed_days'], d['snapshot']
        if salary_split:
            rule_snapshot['salary_split'] = salary_split
        # HR's payroll-days override replaces the calculated LOP (attendance, leave
        # and late marks) — never added to it. Kept through Recompute.
        override = overrides.get(employee.id)
        rule_snapshot['attendance_lop_total'] = str(emp_lop)
        rule_snapshot['lop_source'] = 'attendance'
        if override is not None:
            eligible = Decimal(str(salary_days)) - Decimal(str(not_employed_days or 0))
            lop, problem = resolve_override(override, eligible)
            if problem:
                skipped.append(f'{employee.full_name} ({problem})')
                continue
            emp_lop = lop
            rule_snapshot.update({'lop_source': override.source, 'override_id': str(override.id),
                                  'override_entered_as': override.entered_as,
                                  'override_entered_value': str(override.entered_value)})
        lop_on = getattr(branch_config, 'lop_deduction_enabled', True) is not False
        method = getattr(branch_config, 'proration_method', '') or BranchPayrollConfig.PRORATION_GROSS_LOP
        rounding = getattr(branch_config, 'earned_rounding', '') or BranchPayrollConfig.ROUND_NONE
        pf_wages_on = getattr(branch_config, 'pf_wages_on', '') or BranchPayrollConfig.PF_WAGES_MONTHLY
        pf_rounding = getattr(branch_config, 'pf_rounding', '') or BranchPayrollConfig.ROUND_NONE
        withhold_pa = getattr(branch_config, 'withhold_performance_allowance', False) is True
        # PA releases entered for this month: paid only from the outstanding balance.
        pa_outstanding = pa_balances.get(employee.id, {}).get('outstanding', pa_ledger.ZERO)
        pa_release = sum((a.amount for a in adjustments if a.type == PayrollAdjustment.PA_RELEASE), pa_ledger.ZERO)
        if pa_release > pa_outstanding:
            skipped.append(f'{employee.full_name} (Performance Allowance release ₹{pa_release} is more than '
                           f'the outstanding balance ₹{pa_outstanding})')
            continue
        computed[employee.id] = _compute_employee_payslip(
            salary_config, components, branch_config, statutory, adjustments, structure,
            lop_days=emp_lop,
            total_working_days=emp_working_days,
            cycle_month=cycle.cycle_start.month,
            esi_covered_earlier_this_period=employee.id in esi_covered_earlier_ids,
            salary_days=salary_days,
            not_employed_days=not_employed_days,
            lop_deduction_enabled=lop_on,
            proration_method=method, earned_rounding=rounding,
            pf_wages_on=pf_wages_on, pf_rounding=pf_rounding, withhold_pa=withhold_pa, pa_release=pa_release,
        )
        fields = computed[employee.id]
        rule_snapshot.update({
            'pf_wages_on': pf_wages_on, 'pf_rounding': pf_rounding, 'pa_withholding': withhold_pa,
            'pt_wages_on': getattr(statutory, 'pt_wages_on', '') or StatutoryConfig.PT_ON_EARNED,
            'pa_outstanding_before': str(pa_outstanding),
            'pa_outstanding_after': str(pa_outstanding + fields['pa_withheld'] - fields['pa_released']),
        })
        computed[employee.id].update(_payslip_copies(
            employee, branch_config, adjustments, company_header, company_template,
        ))
        # Saved with the payslip: LOP edits and the register use these, never
        # the branch's current setting.
        computed[employee.id]['identity_snapshot'].update(
            {'salary_days_basis': days_basis, 'salary_days': salary_days, 'lop_deduction_enabled': lop_on,
             'proration_method': method, 'earned_rounding': rounding, **rule_snapshot})

    # ── Write phase: bulk_create + bulk_update instead of update_or_create per employee ──
    with transaction.atomic():
        existing_by_employee = {
            p.employee_id: p
            for p in EmployeePayslip.objects.filter(cycle=cycle, employee_id__in=list(computed.keys()))
        }

        to_create = []
        to_update = []
        for employee_id, fields in computed.items():
            existing = existing_by_employee.get(employee_id)
            if existing is not None:
                # Re-processing recalculates salary and statutory figures but
                # keeps what HR entered in the wizard (reimbursements, bonus),
                # totalled the same way as when they were entered.
                entered = {'reimbursements': existing.reimbursements, 'bonus': existing.bonus}
                for field, value in fields.items():
                    setattr(existing, field, value)
                existing.reimbursements, existing.bonus = entered['reimbursements'], entered['bonus']
                if existing.reimbursements or existing.bonus:
                    recompute_payslip_totals(existing)
                to_update.append(existing)
            else:
                to_create.append(EmployeePayslip(cycle=cycle, employee_id=employee_id, **fields))

        if to_create:
            EmployeePayslip.objects.bulk_create(to_create, batch_size=500)
        if to_update:
            EmployeePayslip.objects.bulk_update(to_update, _PAYSLIP_FIELDS, batch_size=500)

        cycle.status = PayrollCycle.STATUS_PAYSLIPS_GENERATED
        cycle.save(update_fields=['status', 'updated_at'])

    # Payslips whose components all came to 0 although a CTC is set — reported
    # here and refused at transfer confirmation / mark-paid (services_payslip_checks).
    names = {e.id: e.full_name for e in employees}
    zero_gross = [names[eid] for eid, f in computed.items() if f['gross_earnings'] <= 0 and f['net_pay'] <= 0 and f['annual_ctc'] > 0]
    # Deductions above earnings: reported here, refused at dispatch / transfer / mark-paid.
    # From the saved payslips (re-processing keeps reimbursements / bonus in the totals).
    saved_net = {p.employee_id: p.net_pay for p in to_create + to_update}
    negative_net = sorted(f'{e.full_name} ({e.employee_id or "no ID"})' for e in employees
                          if saved_net.get(e.id, 0) < 0)
    return {'created_count': len(computed), 'skipped': skipped, 'zero_gross': zero_gross,
            'negative_net': negative_net}


_NON_WORKING_STATUSES = frozenset({AttendanceRecord.STATUS_WEEKLY_OFF, AttendanceRecord.STATUS_HOLIDAY})


def mid_month_components(segments, employee, branch_config, default_structure, structure_specs):
    """
    (components, split) for a cycle with more than one salary revision in force
    (revision_segments): each revision's monthly components x its days / the month's
    days, added up per component (blend_specs). Days are calendar days, less the
    branch's non-payable weekdays when it has any (Calendar days basis). Everything
    after this (LOP, proration, PF, ESI, PT) works on these amounts as for any month.
    split: what each revision paid, saved with the payslip. (None, None) when an
    earlier revision has no salary structure.
    """
    excluded = excluded_weekdays(branch_config)
    days = [payable_days(start, end, excluded) for _cfg, start, end in segments]
    total = sum(days)
    if not total:                                   # every day non-payable: nothing to split by
        days = [(end - start).days + 1 for _cfg, start, end in segments]
        total = sum(days)
    parts, split = [], []
    for (cfg, start, end), n in zip(segments, days):
        specs, _structure = specs_for_revision(cfg, employee, branch_config=branch_config,
                                               default_structure=default_structure, structure_specs=structure_specs)
        if specs is None:
            return None, None
        weight = Decimal(n) / Decimal(total)
        parts.append((specs, cfg.monthly_ctc, weight))
        split.append({'revision_id': str(cfg.pk), 'from': start.isoformat(), 'to': end.isoformat(), 'days': n,
                      'annual_ctc': str(cfg.annual_ctc), 'monthly_ctc': str(paise(cfg.monthly_ctc))})
    blended = blend_specs(parts)
    for (specs, _ctc, _w), row in zip(parts, split):
        row['monthly_gross'] = str(paise(calculate(specs, _ctc).gross))
    return blended, split


def excluded_weekdays(branch_config) -> frozenset:
    """Non-payable weekdays of the branch (Calendar days basis only); empty = none."""
    return branch_config.excluded_weekdays() if branch_config is not None else frozenset()


def _weekday(d) -> str:
    return BranchPayrollConfig.WEEKDAYS[d.weekday()]


def payable_days(start, end, excluded) -> int:
    """Days from start to end (inclusive) that are not a non-payable weekday."""
    from datetime import timedelta
    if end < start:
        return 0
    if not excluded:
        return (end - start).days + 1
    n, d = 0, start
    while d <= end:
        n += _weekday(d) not in excluded
        d += timedelta(days=1)
    return n


def salary_days_for(branch_config, cycle, working_days) -> tuple:
    """(basis, divisor) of the per-day salary for LOP under the branch's Salary
    Days Basis: working days (original, the default), the days in the payroll
    cycle (start to end, inclusive), or a fixed 30. Original-rules cycles only (before
    the LOP & proration rules start); Scheduled working days needs those rules
    (PayrollDays) and falls back to working days here."""
    basis = getattr(branch_config, 'salary_days_basis', '') or BranchPayrollConfig.SALARY_DAYS_WORKING
    if basis == BranchPayrollConfig.SALARY_DAYS_CALENDAR:
        # Less the branch's non-payable weekdays, if any (empty = every calendar day).
        return basis, payable_days(cycle.cycle_start, cycle.cycle_end, excluded_weekdays(branch_config))
    if basis == BranchPayrollConfig.SALARY_DAYS_FIXED_30:
        return basis, 30
    return BranchPayrollConfig.SALARY_DAYS_WORKING, working_days


def payslip_salary_days(payslip):
    """(basis, divisor) saved with the payslip. Payslips computed before the
    setting existed used the working days."""
    snap = payslip.identity_snapshot or {}
    return (snap.get('salary_days_basis') or BranchPayrollConfig.SALARY_DAYS_WORKING,
            snap.get('salary_days') or payslip.total_working_days)


def payslip_lop_deducted(payslip) -> bool:
    """The branch's LOP deduction setting saved with the payslip (payslips from
    before the setting existed always deducted LOP)."""
    return (payslip.identity_snapshot or {}).get('lop_deduction_enabled', True) is not False


_DAY_COUNT_KEYS = ('present', 'late', 'half_day', 'absent', 'weekly_off', 'holiday', 'on_leave', 'incomplete',
                   'no_record')


def attendance_day_counts(statuses, start, end, weekly_off=None, holidays=(), leave_lop=None) -> dict:
    """Display-only counts of the attendance between `start` and `end` (the
    employment period inside the cycle), saved with the payslip at processing.
    Nothing here feeds LOP — that stays PayrollDays / the original counting.
      present     present + late records (late is also counted on its own)
      paid_leave  leave days on working days, less the leave LOP on those dates
      no_record   days without an attendance record that are not a known
                  weekly off / holiday (weekly offs and holidays without a
                  record are counted as such when the schedule is known)."""
    from datetime import timedelta
    counts = dict.fromkeys(_DAY_COUNT_KEYS, 0)
    paid_leave = Decimal('0')
    d = start
    while d <= end:
        s = statuses.get(d)
        off = bool(weekly_off and weekly_off(d))
        hol = d in holidays
        if s is None:
            key = 'weekly_off' if off else 'holiday' if hol else 'no_record'
            counts[key] += 1
        elif s == AttendanceRecord.STATUS_LATE:
            counts['present'] += 1
            counts['late'] += 1
        elif s in counts:
            counts[s] += 1
        if s == AttendanceRecord.STATUS_ON_LEAVE and not off and not hol:
            unpaid = min(Decimal('1'), (leave_lop or {}).get(d, Decimal('0')))
            paid_leave += Decimal('1') - unpaid
        d += timedelta(days=1)
    counts['paid_leave'] = str(paid_leave)
    return counts


def _days(value) -> str:
    """Days as plain text without trailing zeros: 30, 24.5."""
    return format(Decimal(str(value)).normalize(), 'f')


def payslip_day_breakdown(payslip) -> dict:
    """The payroll days of a saved payslip, under the Salary Days Basis saved
    with it (Branch Config → Salary Days Basis when it was computed):
      salary_days   the LOP divisor — calendar days of the cycle, 30, or the
                    working days (+ not-employed days under the LOP rules)
      eligible_days salary days less days outside employment (joining / last day)
      paid_days     eligible days less LOP days (LOP not deducted when the
                    branch's LOP deduction was off)
    Read only — computed from stored figures; nothing is recalculated."""
    snap = payslip.identity_snapshot or {}
    basis, salary_days = payslip_salary_days(payslip)
    salary_days = Decimal(str(salary_days or 0))
    lop = Decimal(str(payslip.lop_days or 0))
    not_employed = Decimal(str(snap.get('not_employed_days') or 0))
    lop_deducted = payslip_lop_deducted(payslip)
    eligible = max(salary_days - not_employed, Decimal('0'))
    paid = max(eligible - (lop if lop_deducted else Decimal('0')), Decimal('0'))
    split = {k: (_days(snap[k]) if snap.get(k) is not None else None)
             for k in ('attendance_lop_days', 'leave_lop_days', 'late_lop_days')}
    return {
        'salary_days_basis': basis,
        'salary_days': _days(salary_days),
        'working_days': payslip.total_working_days,
        'not_employed_days': _days(not_employed),
        'eligible_days': _days(eligible),
        'lop_days': _days(lop),
        'lop_deducted': lop_deducted,
        'paid_days': _days(paid),
        'employment_from': snap.get('employment_from'),
        'employment_to': snap.get('employment_to'),
        'lop_split': split if any(v is not None for v in split.values()) else None,
        # Saved by processing from this release on; None for older payslips (Recompute a draft run to fill it).
        'attendance': snap.get('day_counts'),
        # attendance / manual / import (payroll-days override); LOP calculated from attendance.
        'lop_source': snap.get('lop_source') or 'attendance',
        'attendance_lop_days': _days(snap['attendance_lop_total']) if snap.get('attendance_lop_total') else None,
        # Mid-month salary revision: each revision's days and monthly salary (None otherwise).
        'salary_split': snap.get('salary_split'),
    }


def component_gross(payslip) -> Decimal:
    """Monthly salary components only (no bonus, reimbursements or additions) —
    the base processing uses for LOP, ESI and PT."""
    other = sum((Decimal(str(v)) for v in (payslip.other_earnings or {}).values()), Decimal('0'))
    return payslip.basic + payslip.hra + payslip.special_allowance + other


def recompute_payslip_totals(payslip) -> None:
    """Gross / total deductions / net once reimbursements or bonus are entered
    (the wizard's reimbursement & bonus step, and re-processing afterwards).
    Gross then includes reimbursements, bonus and additions; net is unchanged
    in meaning: everything earned minus everything deducted."""
    # Built from paise-rounded parts (as saved) so the three totals reconcile exactly.
    payslip.lop_deduction = paise(payslip.lop_deduction)
    payslip.esi_employee = paise(payslip.esi_employee)
    components = (paise(payslip.basic) + paise(payslip.hra) + paise(payslip.special_allowance)
                  + _paise_sum((payslip.other_earnings or {}).values()))
    if payslip_component_wise(payslip):
        components = paise(payslip.earned_gross)     # proration is inside the earned amounts
    payslip.gross_earnings = (
        components + paise(payslip.reimbursements) + paise(payslip.bonus) + paise(payslip.adjustments_earning)
    )
    payslip.total_deductions = (
        payslip.lop_deduction + paise(payslip.pf_employee) + payslip.esi_employee + paise(payslip.pt_deduction)
        + paise(payslip.lwf_employee) + paise(payslip.adjustments_deduction)
        + _paise_sum((payslip.other_deductions or {}).values())
    )
    payslip.net_pay = payslip.gross_earnings - payslip.total_deductions
    # Final Payable = Net Pay - PA withheld + PA released (kept as calculated; reimbursements
    # and bonus only raise Net Pay, so it never goes below 0 here).
    payslip.final_payable = payslip.net_pay - paise(payslip.pa_withheld or 0) + paise(payslip.pa_released or 0)


def payslip_component_wise(payslip) -> bool:
    """Computed with component-wise earned salary (saved with the payslip)."""
    return ((payslip.identity_snapshot or {}).get('proration_method') == BranchPayrollConfig.PRORATION_COMPONENT
            and payslip.earned_gross is not None)


def payslip_amount_payable(payslip) -> Decimal:
    """What is paid to the employee: Final Payable when saved (a saved 0 stays 0),
    else Net Pay (payslips from before Final Payable existed)."""
    return payslip.net_pay if payslip.final_payable is None else payslip.final_payable


def esi_employee_share(payslip, statutory) -> Decimal:
    """The employee ESI share for the payslip's current LOP days — same rule as
    _compute_employee_payslip: due only when ESI applies (employer share > 0)
    and the average daily wage is above the exemption threshold."""
    if not statutory or not payslip.esi_employer:
        return Decimal('0')
    gross = component_gross(payslip)
    _, salary_days = payslip_salary_days(payslip)     # daily wage as at processing (see above)
    if gross / max(Decimal('1'), Decimal(str(salary_days or 0))) > statutory.esi_daily_wage_exemption_threshold:
        return gross * statutory.esi_employee_rate / 100
    return Decimal('0')


def _company_header() -> dict:
    """Company letterhead as printed on payslips (saved per payslip)."""
    from apps.accounts.models import Company
    company = Company.objects.first()
    if company is None:
        return {}
    return {
        'company_name': company.company_name, 'address': company.address, 'city': company.city,
        'state': company.state, 'pin_code': company.pin_code, 'cin': company.cin,
    }


def _payslip_copies(employee, branch_config, adjustments, company_header, company_template) -> dict:
    """Presentation data saved with each payslip so it keeps its original
    look after later edits: layout, itemised adjustments and the employee /
    company details as printed. No UAN, ESIC or bank details are copied."""
    template = (branch_config.payslip_template if branch_config is not None else '') or company_template
    return {
        'template': template,
        # Additions / deductions / arrears behind Net Pay. PA releases are not part of
        # Net Pay: they are shown as the payslip's pa_released.
        'adjustment_items': [
            {'type': a.type, 'label': a.label, 'amount': str(a.amount)} for a in adjustments
            if a.type != PayrollAdjustment.PA_RELEASE
        ],
        'identity_snapshot': {
            'employee_name': employee.full_name,
            'employee_code': employee.employee_id,
            'department': employee.department,
            'designation': employee.designation,
            'branch': employee.branch,
            'date_of_joining': employee.date_of_joining.isoformat() if employee.date_of_joining else None,
            'principal_employer_name': branch_config.principal_employer_name if branch_config is not None else '',
            'company': company_header,
        },
    }


def _can_l1_approve(user):
    """True for any user whose role has can_manage_team, plus HR/sysadmin as fallback."""
    if not user or not user.role:
        return False
    if getattr(user, 'is_superuser', False):
        return True
    return bool(user.role.can_manage_team) or _has_perm(user, 'payroll.edit')


def _can_l2_approve(user):
    """True for users with payroll.edit (HR/sysadmin)."""
    if not user or not user.role:
        return False
    if getattr(user, 'is_superuser', False):
        return True
    return _has_perm(user, 'payroll.edit')


def _is_admin(user) -> bool:
    """Settings-level admin: unrestricted access across all branches."""
    return getattr(user, 'is_superuser', False) or _has_perm(user, 'settings.edit')


def _resolve_user_branch(user):
    """Return the Branch object for an HR user's assigned branch, or None."""
    if not user.branch:
        return None
    return Branch.objects.filter(branch_name=user.branch, status=Branch.STATUS_ACTIVE).first()


def create_payroll_cycle(*, user, cycle_start, cycle_end, pay_date, branch_obj, notes='', ip_address=None,
                         audit_extra=None):
    """Create a payroll cycle: (cycle, None), or (None, message) when it would overlap
    another cycle. One code path for HR / Branch Admins (PayrollCycleListView) and the
    automatic month-end job (apps.payroll.tasks): approvers from the approval rule (else one
    row per manager), audit entry, L1 notified. audit_extra is added to the audit entry
    (e.g. source=automatic and how the creator was chosen)."""
    # One active cycle per employee and period: a branch cycle can't overlap
    # another cycle of that branch or a company-wide cycle, and a
    # company-wide cycle can't overlap any cycle.
    overlap_qs = overlapping_cycles(cycle_start, cycle_end)
    if branch_obj is not None:
        overlap_qs = overlap_qs.filter(Q(branch=branch_obj) | Q(branch__isnull=True))
    clash = overlap_qs.select_related('branch').first()
    if clash is not None:
        branch_label = f' in {clash.branch.branch_name}' if clash.branch else ' (company-wide cycle)'
        return None, (f'A payroll cycle already exists for this period{branch_label}.'
                      ' Cancel the existing cycle first.')

    with transaction.atomic():
        cycle = PayrollCycle.objects.create(
            cycle_start=cycle_start,
            cycle_end=cycle_end,
            pay_date=pay_date,
            branch=branch_obj,
            status=PayrollCycle.STATUS_ATTENDANCE_PENDING,
            created_by=user,
            notes=notes,
        )
        # Approvers from the Payroll Attendance approval rule, if one applies.
        configured = seed_configured_approvals(cycle)
    logger.info(
        'PayrollCycle %s created by %s (branch: %s)',
        cycle.id, user.email,
        branch_obj.branch_name if branch_obj else 'global',
    )
    AuditLog.objects.create(
        user=user, action='payroll_cycle_created', module='payroll',
        object_id=str(cycle.id),
        changes={
            'cycle_start': str(cycle_start), 'cycle_end': str(cycle_end),
            'branch': branch_obj.branch_name if branch_obj else 'global',
            'approval_rule': cycle.approval_config,
            **(audit_extra or {}),
        },
        branch=branch_obj.branch_name if branch_obj else '',
        ip_address=ip_address,
    )

    # Seed one approval row per active manager in this branch (or all if global)
    try:
        if not configured:
            manager_qs = User.objects.filter(
                is_active=True, role__can_manage_team=True,
            ).exclude(pk=user.pk).select_related('role')

            if branch_obj is not None:
                manager_qs = manager_qs.filter(branch=branch_obj.branch_name)

            managers = list(manager_qs)

            ManagerAttendanceApproval.objects.bulk_create([
                ManagerAttendanceApproval(cycle=cycle, manager=m)
                for m in managers
            ])

        from apps.payroll.notifications import notify_l1_approval_required
        notify_l1_approval_required(cycle)
    except Exception:
        logger.exception(
            'Failed to seed manager approvals or send notifications for cycle %s', cycle.id,
        )

    return cycle, None


class PayrollCycleListView(APIView):
    """List all payroll cycles / create a new one."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not _has_perm(request.user, 'payroll.view'):
            return error('Only HR admin can view payroll cycles.', http_status=403)

        cycles = PayrollCycle.objects.select_related(
            'created_by', 'branch',
        ).order_by('-cycle_start')

        scope_ids = payroll_branch_ids(request.user)
        if scope_ids is not None:
            if not scope_ids:
                return error(
                    'Your account is not assigned to a branch. Contact an administrator.',
                    http_status=400,
                )
            cycles = cycles.filter(branch_id__in=scope_ids)

        page_obj, paginator = paginate(cycles, request)
        serializer = PayrollCycleSerializer(page_obj.object_list, many=True)
        return success(
            'Payroll cycles retrieved.',
            paginated_data(paginator, page_obj, serializer.data),
        )

    def post(self, request):
        if not _has_perm(request.user, 'payroll.create'):
            return error('Only HR admin can create payroll cycles.', http_status=403)

        # parse_date() (not raw strings) — PayrollCycle.objects.create() below
        # doesn't run full_clean(), so an unparsed string would sit on the
        # in-memory `cycle.cycle_start` as a plain str; notify_l1_approval_required()
        # immediately after calls .strftime() on it and crashes (silently, since
        # the seeding block below is wrapped in a broad except) — every real
        # cycle created through this endpoint has failed to notify its manager.
        cycle_start = parse_date(request.data.get('cycle_start') or '')
        cycle_end   = parse_date(request.data.get('cycle_end') or '')
        pay_date    = parse_date(request.data.get('pay_date') or '')

        if not all([cycle_start, cycle_end, pay_date]):
            return error('cycle_start, cycle_end, and pay_date are required and must be valid YYYY-MM-DD dates.')

        # Resolve branch: any branch within the user's payroll access (default:
        # their own). No branch = a company-wide cycle, only with all-branch access.
        scope_ids = payroll_branch_ids(request.user)
        branch_id = request.data.get('branch_id')
        if branch_id:
            if not str(branch_id).isdigit():
                return error('Selected branch not found or inactive.')
            branch_obj = Branch.objects.filter(pk=int(branch_id), status=Branch.STATUS_ACTIVE).first()
            if not branch_obj:
                return error('Selected branch not found or inactive.')
            if scope_ids is not None and branch_obj.pk not in scope_ids:
                return error('This branch is outside your payroll access.', http_status=403)
        elif scope_ids is None:
            branch_obj = None  # company-wide cycle
        else:
            branch_obj = _resolve_user_branch(request.user)
            if branch_obj is None:
                return error(
                    'Your account is not assigned to a branch. Contact an administrator.',
                    http_status=400,
                )

        cycle, clash = create_payroll_cycle(
            user=request.user, cycle_start=cycle_start, cycle_end=cycle_end, pay_date=pay_date,
            branch_obj=branch_obj, notes=request.data.get('notes', ''), ip_address=get_client_ip(request),
        )
        if clash:
            return error(clash)

        return success('Payroll cycle created.', PayrollCycleSerializer(cycle).data, http_status=201)


class PayrollCycleDetailView(APIView):
    """Retrieve a single payroll cycle."""

    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        if not _has_perm(request.user, 'payroll.view'):
            return error('Access denied.', http_status=403)

        cycle = get_object_or_404(
            PayrollCycle.objects.select_related(
                'created_by',
                'branch',
                'attendance_approved_by_l1',
                'attendance_approved_by_l2',
                'marked_paid_by',
            ),
            pk=pk,
        )

        # Only cycles within the user's payroll access (company-wide cycles
        # need all-branch access).
        if not cycle_in_scope(request.user, cycle):
            return error('Access denied.', http_status=403)

        # Approvals reset when attendance changed after them (re-approval needed).
        reapproval_required(cycle, request)
        return success('Payroll cycle retrieved.', PayrollCycleSerializer(cycle).data)


class BranchPayrollStatusView(APIView):
    """Branch payroll overview: global admins see every active branch with its
    latest non-cancelled cycle status; branch-scoped users (branch_admin, HR)
    see only their own assigned branch."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not _has_perm(request.user, 'payroll.view'):
            return error('Access denied.', http_status=403)

        scope_ids = payroll_branch_ids(request.user)
        branches = Branch.objects.filter(status=Branch.STATUS_ACTIVE).order_by('branch_name')
        if scope_ids is not None:
            if not scope_ids:
                return error(
                    'Your account is not assigned to a branch. Contact an administrator.',
                    http_status=400,
                )
            branches = branches.filter(pk__in=scope_ids)

        from apps.payroll.models import cycle_references
        branches = list(branches)
        # Per branch: the latest non-cancelled cycle (latest start; same start → the most
        # recently created, so the choice is always the same), and the other cycles of the
        # branch that are still open (not paid / closed) — older runs needing action.
        by_branch = defaultdict(list)
        for c in (PayrollCycle.objects.filter(branch__in=branches)
                  .exclude(status=PayrollCycle.STATUS_CANCELLED)
                  .order_by('-cycle_start', '-created_at', '-id')):
            by_branch[c.branch_id].append(c)
        finished = (PayrollCycle.STATUS_PAID, PayrollCycle.STATUS_CLOSED)
        refs = cycle_references([c for cycles in by_branch.values() for c in cycles])

        result = []
        for branch in branches:
            cycles = by_branch.get(branch.pk, [])
            latest = cycles[0] if cycles else None
            older_open = [c for c in cycles[1:] if c.status not in finished]
            result.append({
                'branch_id':   str(branch.id),
                'branch_name': branch.branch_name,
                'branch_code': getattr(branch, 'branch_code', ''),
                'status':      latest.status if latest else None,
                'cycle_id':    str(latest.id) if latest else None,
                'cycle_reference': refs.get(latest.pk, '') if latest else None,
                'cycle_start': str(latest.cycle_start) if latest else None,
                'cycle_end':   str(latest.cycle_end) if latest else None,
                'paid_at':     latest.paid_at.isoformat() if latest and latest.paid_at else None,
                'l1_approved': bool(latest and latest.attendance_l1_approved_at),
                'l2_approved': bool(latest and latest.attendance_l2_approved_at),
                'older_open_cycles': [{
                    'cycle_id': str(c.id), 'cycle_reference': refs.get(c.pk, ''), 'status': c.status,
                    'cycle_start': str(c.cycle_start), 'cycle_end': str(c.cycle_end),
                } for c in sorted(older_open, key=lambda c: (c.cycle_start, c.created_at))],
            })

        return success('Branch payroll status retrieved.', result)


def _gate_audit(request) -> dict:
    """Attendance fingerprint + gap totals recorded with each approval (see
    services_attendance_gate); empty when the caller computed none."""
    return getattr(request, '_attendance_gate_audit', None) or {}


def _configured_approval(request, cycle, level, note, self_approve):
    """L1/L2 on a cycle created from a Payroll Attendance approval rule. Only the
    approvers fixed for the cycle may approve; there is no payroll.edit or
    administrator fallback (an administrator reassigns instead)."""
    user = request.user
    branch_label = cycle.branch.branch_name if cycle.branch else ''
    now = timezone.now()
    if level == 'L1':
        if cycle.attendance_approved_by_l1_id:
            return error('L1 approval is already complete for this cycle.')
        row = ManagerAttendanceApproval.objects.filter(cycle=cycle, manager=user).first()
        if row is None:
            return error('You are not an L1 approver for this payroll cycle.', http_status=403)
        if row.approved_at:
            return error('You have already approved attendance for this cycle.')
        row.approved_at = now
        row.note = note
        fields = ['approved_at', 'note', 'updated_at']
        if self_approve:
            row.self_approved_at = now
            fields.append('self_approved_at')
        row.save(update_fields=fields)
        AuditLog.objects.create(
            user=user, action='payroll_attendance_l1_approved', module='payroll',
            object_id=str(cycle.id), changes={**_gate_audit(request), 'note': note, 'employee_count': len(row.employee_ids or [])},
            branch=branch_label, ip_address=get_client_ip(request),
        )
        if l1_is_complete(cycle):
            need_l2 = requires_l2()
            cycle.attendance_approved_by_l1 = user
            cycle.attendance_l1_approved_at = now
            if not need_l2:
                cycle.status = PayrollCycle.STATUS_ATTENDANCE_APPROVED
            cycle.save(update_fields=['attendance_approved_by_l1', 'attendance_l1_approved_at', 'status', 'updated_at'])
            AuditLog.objects.create(
                user=user, action='payroll_attendance_l1_complete', module='payroll',
                object_id=str(cycle.id), changes={**_gate_audit(request), 'requires_l2': need_l2, 'condition': l1_condition(cycle)},
                branch=branch_label,
            )
            if need_l2:
                try:
                    from apps.payroll.notifications import notify_l2_approval_required
                    notify_l2_approval_required(cycle)
                except Exception:
                    logger.exception('Failed to send L2 payroll notifications for cycle %s', cycle.pk)
        return success('Your attendance approval recorded.', PayrollCycleSerializer(cycle).data)

    if level == 'L2':
        if not cycle.attendance_approved_by_l1_id:
            return error('L1 approval must be completed first.')
        if cycle.attendance_approved_by_l2_id:
            return error('L2 approval already recorded.')
        approvers = l2_approvers(cycle)
        if not approvers:
            return error('No active L2 approver is available for this cycle. '
                         'An administrator must reassign the L2 approver.', http_status=409)
        if not any(u.pk == user.pk for u in approvers):
            return error('You are not the L2 approver for this payroll cycle.', http_status=403)
        cycle.attendance_approved_by_l2 = user
        cycle.attendance_l2_approved_at = now
        cycle.status = PayrollCycle.STATUS_ATTENDANCE_APPROVED
        fields = ['attendance_approved_by_l2', 'attendance_l2_approved_at', 'status', 'updated_at']
        if self_approve:
            cycle.hr_self_approved_at = now
            fields.append('hr_self_approved_at')
        cycle.save(update_fields=fields)
        AuditLog.objects.create(
            user=user, action='payroll_attendance_l2_approved', module='payroll',
            object_id=str(cycle.id), changes={**_gate_audit(request), 'note': note},
            branch=branch_label, ip_address=get_client_ip(request),
        )
        return success('L2 attendance approval recorded.', PayrollCycleSerializer(cycle).data)

    return error('level must be "L1" or "L2".')


class AttendanceApprovalView(APIView):
    """L1 (manager) or L2 (HR) attendance approval for a payroll cycle.

    POST body: {"level": "L1", "comment": "optional note"}
               {"level": "L2", "comment": "optional note"}

    L1 logic:
      - Each manager (role.can_manage_team=True) has a ManagerAttendanceApproval row.
      - They must approve their own row.
      - L1 is complete only when ALL rows for the cycle are approved.
      - Fallback: if no manager rows exist, HR/sysadmin can approve L1 directly.

    L2 logic: unchanged — requires payroll.edit permission, runs after L1 is done.
    """

    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        from apps.payroll import services_attendance_gate as gate
        cycle = get_object_or_404(PayrollCycle, pk=pk)

        # Attendance changed since earlier approvals → they are reset first.
        snap = gate.snapshot(cycle)
        gate.refresh(cycle, request, snap)

        if cycle.status != PayrollCycle.STATUS_ATTENDANCE_PENDING:
            return error('Attendance is not pending approval for this cycle.')

        request._attendance_gate_audit = gate.audit_payload(snap)
        # The approval that completes attendance approval is refused (rolled
        # back) while missing / incomplete attendance has no override.
        try:
            with transaction.atomic():
                response = self._approve(request, cycle)
                if response.status_code < 300:
                    cycle.refresh_from_db(fields=['status'])
                    if cycle.status == PayrollCycle.STATUS_ATTENDANCE_APPROVED:
                        gate.check_gate(cycle, snap, 'Final attendance approval')
        except gate.AttendanceGateBlocked as exc:
            return error(exc.message, data=exc.gate, http_status=409)
        return response

    def _approve(self, request, cycle):
        pk = cycle.pk
        settings_obj = PayrollSettings.objects.first()
        level = request.data.get('level', '').upper()
        note = request.data.get('comment', '').strip()
        self_approve = bool(request.data.get('self_approve', False))

        if is_configured(cycle):
            return _configured_approval(request, cycle, level, note, self_approve)

        if level == 'L1':
            manager_row = ManagerAttendanceApproval.objects.filter(
                cycle=cycle, manager=request.user,
            ).first()

            if manager_row:
                if manager_row.approved_at:
                    return error('You have already approved attendance for this cycle.')
                manager_row.approved_at = timezone.now()
                manager_row.note = note
                update_fields = ['approved_at', 'note', 'updated_at']
                if self_approve:
                    manager_row.self_approved_at = timezone.now()
                    update_fields.append('self_approved_at')
                manager_row.save(update_fields=update_fields)
                logger.info('Cycle %s: manager %s approved L1', pk, request.user.email)
                AuditLog.objects.create(
                    user=request.user, action='payroll_attendance_l1_approved', module='payroll',
                    object_id=str(cycle.id), changes={**_gate_audit(request), 'note': note},
                    branch=cycle.branch.branch_name if cycle.branch else '',
                    ip_address=get_client_ip(request),
                )
            else:
                # Fallback path: HR/sysadmin can approve L1 when no manager rows exist
                has_manager_rows = ManagerAttendanceApproval.objects.filter(cycle=cycle).exists()
                if has_manager_rows:
                    return error(
                        'You are not assigned to approve attendance for this cycle.',
                        http_status=403,
                    )
                if not _can_l2_approve(request.user):
                    return error('Manager or HR role required for L1 approval.', http_status=403)
                if not cycle_in_scope(request.user, cycle):
                    return error('You can only approve payroll for branches in your payroll access.',
                                 http_status=403)
                if cycle.attendance_approved_by_l1_id:
                    return error('L1 approval already recorded.')
                cycle.attendance_approved_by_l1 = request.user
                cycle.attendance_l1_approved_at = timezone.now()
                requires_l2 = settings_obj and settings_obj.approval_levels == PayrollSettings.APPROVAL_L1_L2
                if not requires_l2:
                    cycle.status = PayrollCycle.STATUS_ATTENDANCE_APPROVED
                cycle.save(update_fields=[
                    'attendance_approved_by_l1', 'attendance_l1_approved_at', 'status', 'updated_at',
                ])
                logger.info(
                    'Cycle %s: HR direct L1 approval by %s (no managers configured)',
                    pk, request.user.email,
                )
                AuditLog.objects.create(
                    user=request.user, action='payroll_attendance_l1_approved', module='payroll',
                    object_id=str(cycle.id), changes={**_gate_audit(request), 'note': note, 'method': 'hr_direct_no_managers'},
                    branch=cycle.branch.branch_name if cycle.branch else '',
                    ip_address=get_client_ip(request),
                )
                return success('L1 attendance approval recorded.', PayrollCycleSerializer(cycle).data)

            # Check if all manager rows are now approved → complete L1
            pending_count = ManagerAttendanceApproval.objects.filter(
                cycle=cycle, approved_at__isnull=True,
            ).count()

            if pending_count == 0:
                cycle.attendance_approved_by_l1 = request.user
                cycle.attendance_l1_approved_at = timezone.now()
                requires_l2 = settings_obj and settings_obj.approval_levels == PayrollSettings.APPROVAL_L1_L2
                if not requires_l2:
                    cycle.status = PayrollCycle.STATUS_ATTENDANCE_APPROVED
                cycle.save(update_fields=[
                    'attendance_approved_by_l1', 'attendance_l1_approved_at', 'status', 'updated_at',
                ])
                logger.info('Cycle %s: all managers approved — L1 complete', pk)
                AuditLog.objects.create(
                    user=request.user, action='payroll_attendance_l1_complete', module='payroll',
                    object_id=str(cycle.id), changes={**_gate_audit(request), 'requires_l2': requires_l2},
                    branch=cycle.branch.branch_name if cycle.branch else '',
                )
                if requires_l2:
                    try:
                        from apps.payroll.notifications import notify_l2_approval_required
                        notify_l2_approval_required(cycle)
                    except Exception:
                        logger.exception('Failed to send L2 payroll notifications for cycle %s', pk)

            return success('Your attendance approval recorded.', PayrollCycleSerializer(cycle).data)

        elif level == 'L2':
            if not _can_l2_approve(request.user):
                return error('HR admin role required for L2 approval.', http_status=403)
            if not cycle_in_scope(request.user, cycle):
                return error('You can only approve payroll for branches in your payroll access.',
                             http_status=403)
            if not cycle.attendance_approved_by_l1_id:
                return error('L1 approval must be completed first.')
            if cycle.attendance_approved_by_l2_id:
                return error('L2 approval already recorded.')

            cycle.attendance_approved_by_l2 = request.user
            cycle.attendance_l2_approved_at = timezone.now()
            cycle.status = PayrollCycle.STATUS_ATTENDANCE_APPROVED
            update_fields = ['attendance_approved_by_l2', 'attendance_l2_approved_at', 'status', 'updated_at']
            if self_approve:
                cycle.hr_self_approved_at = timezone.now()
                update_fields.append('hr_self_approved_at')
            cycle.save(update_fields=update_fields)
            logger.info('Cycle %s L2 attendance approved by %s', pk, request.user.email)
            AuditLog.objects.create(
                user=request.user, action='payroll_attendance_l2_approved', module='payroll',
                object_id=str(cycle.id), changes={**_gate_audit(request), 'note': note},
                branch=cycle.branch.branch_name if cycle.branch else '',
                ip_address=get_client_ip(request),
            )
            return success('L2 attendance approval recorded.', PayrollCycleSerializer(cycle).data)

        return error('level must be "L1" or "L2".')


class ManagerAttendanceApprovalListView(APIView):
    """GET per-manager approval status for a cycle.

    Returns each manager row plus a summary (approved_count, total_count,
    all_approved, current_user_pending) so the frontend can render the
    per-manager status list without client-side computation.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        cycle = get_object_or_404(PayrollCycle, pk=pk)
        allowed = (
            (_has_perm(request.user, 'payroll.view') and cycle_in_scope(request.user, cycle))
            or ManagerAttendanceApproval.objects.filter(cycle=cycle, manager=request.user).exists()
            or (is_configured(cycle) and can_approve_l2(request.user, cycle))
        )
        if not allowed:
            return error('Access denied.', http_status=403)

        # Auto-seed rows for cycles created before this feature existed.
        # Only runs when the cycle is still pending and no rows exist yet.
        if (
            not is_configured(cycle)
            and cycle.status == PayrollCycle.STATUS_ATTENDANCE_PENDING
            and not ManagerAttendanceApproval.objects.filter(cycle=cycle).exists()
        ):
            manager_qs = User.objects.filter(
                is_active=True, role__can_manage_team=True,
            ).select_related('role')

            if cycle.branch:
                manager_qs = manager_qs.filter(branch=cycle.branch.branch_name)

            managers = list(manager_qs)
            if managers:
                ManagerAttendanceApproval.objects.bulk_create([
                    ManagerAttendanceApproval(cycle=cycle, manager=m)
                    for m in managers
                ], ignore_conflicts=True)
                logger.info(
                    'Cycle %s: auto-seeded %d manager approval rows (legacy cycle)',
                    pk, len(managers),
                )

        rows = ManagerAttendanceApproval.objects.filter(cycle=cycle).select_related('manager')
        serializer = ManagerAttendanceApprovalSerializer(rows, many=True)

        total    = rows.count()
        approved = rows.filter(approved_at__isnull=False).count()
        current_user_pending = rows.filter(
            manager=request.user, approved_at__isnull=True,
        ).exists()

        return success('Manager approval status retrieved.', {
            'approvals': serializer.data,
            'approved_count': approved,
            'total_count': total,
            'all_approved': total > 0 and approved == total,
            'current_user_pending': current_user_pending,
            'approval': approval_status(cycle, request.user),
        })


_REAPPROVAL_MESSAGE = ('Attendance changed after it was approved, so the approvals were reset. '
                       'Attendance must be approved again before payroll can continue.')


def reapproval_required(cycle, request) -> bool:
    """True (and approvals reset) when attendance changed after approval."""
    from apps.payroll import services_attendance_gate as gate
    return gate.refresh(cycle, request)


class ProcessPayrollView(APIView):
    """Trigger payroll calculation for all active employees in a cycle.

    Resolves each employee's salary structure via:
    1. EmployeeSalaryConfig (personal override) if active
    2. BranchPayrollConfig.salary_structure (branch-level)
    3. SalaryStructure.is_default (company default fallback)

    Statutory deductions (PF, ESI, PT, LWF) are applied per the employee's
    branch state using StatutoryConfig.
    """

    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        if not _has_perm(request.user, 'payroll.edit'):
            return error('Only HR admin can process payroll.', http_status=403)

        cycle = get_object_or_404(PayrollCycle, pk=pk)

        # Only cycles within the user's payroll access; a NULL-branch
        # (company-wide) cycle needs all-branch access.
        if not cycle_in_scope(request.user, cycle):
            return error('You can only process payroll for your own branch.', http_status=403)

        from apps.payroll import services_attendance_gate as gate
        snap = gate.snapshot(cycle)
        if gate.refresh(cycle, request, snap):
            return error(_REAPPROVAL_MESSAGE, http_status=409)

        is_reprocess = cycle.status == PayrollCycle.STATUS_PAYSLIPS_GENERATED
        if cycle.status not in (
            PayrollCycle.STATUS_ATTENDANCE_APPROVED,
            PayrollCycle.STATUS_PAYSLIPS_GENERATED,
        ):
            return error('Attendance must be approved before processing payroll.')
        try:
            gate.check_gate(cycle, snap, 'Payroll processing')
        except gate.AttendanceGateBlocked as exc:
            return error(exc.message, data=exc.gate, http_status=409)

        # Optional employee selection — omitted/null preserves the original
        # behavior exactly (every eligible employee). An explicit empty list
        # is rejected rather than silently treated as "everyone", since that
        # would be an easy, dangerous footgun for a caller that meant to
        # select nobody. An unknown employee code is rejected too; a real
        # employee code that just doesn't fall in this cycle's eligible
        # population (wrong branch, inactive, etc.) is silently excluded by
        # _run_payroll_processing's own filter — same as if it were never sent.
        selected_employee_codes = None
        if 'employee_ids' in request.data and request.data.get('employee_ids') is not None:
            raw_ids = request.data.get('employee_ids')
            if not isinstance(raw_ids, list):
                return error('employee_ids must be a list of employee codes.')
            selected_employee_codes = list({str(x).strip() for x in raw_ids if str(x).strip()})
            if not selected_employee_codes:
                return error(
                    'employee_ids cannot be empty. Select at least one employee, '
                    'or omit this field to process all eligible employees.',
                )
            known_codes = set(
                User.objects.filter(employee_id__in=selected_employee_codes)
                .values_list('employee_id', flat=True)
            )
            unknown_codes = [c for c in selected_employee_codes if c not in known_codes]
            if unknown_codes:
                return error(f"Unknown employee code(s): {', '.join(unknown_codes)}.")

        try:
            result = process_payroll_cycle(cycle, selected_employee_codes=selected_employee_codes)
        except PayrollAlreadyProcessing:
            return error(
                'This payroll cycle is already being processed or has already been processed.',
                http_status=409,
            )

        logger.info(
            'Payroll processed for cycle %s: %d payslips created, %d skipped by %s',
            pk, result['created_count'], len(result['skipped']), request.user.email,
        )
        AuditLog.objects.create(
            user=request.user, action='payroll_cycle_processed', module='payroll',
            object_id=str(cycle.id),
            changes={
                'is_reprocess': is_reprocess, 'payslip_count': result['created_count'],
                'skipped_count': len(result['skipped']),
            },
            branch=cycle.branch.branch_name if cycle.branch else '',
            ip_address=get_client_ip(request),
        )
        return success(
            f"Payroll processed. {result['created_count']} payslips generated.",
            {'payslip_count': result['created_count'], 'skipped': result['skipped'],
             'zero_gross': result.get('zero_gross', []), 'negative_net': result.get('negative_net', [])},
        )


# Cycles whose payslips may still be (re)computed — same rule as ProcessPayrollView.
_RECOMPUTE_STATUSES = (PayrollCycle.STATUS_ATTENDANCE_APPROVED, PayrollCycle.STATUS_PAYSLIPS_GENERATED)


def _salary_issues(cycle: PayrollCycle, employees) -> list:
    """
    Read-only: eligible employees who will not get, or have not yet got, a
    payslip in `cycle`, and why. Uses the same revision-in-force rule as
    processing (applicable_configs on the cycle end date); changes nothing.

    reason: not_assigned          — no salary in force (none saved, or switched off)
            effective_after_cycle — a salary exists but starts after the cycle end
            no_structure          — salary in force but no salary structure resolves
            recompute_needed      — salary in force, but not in the computed results yet
            salary_changed        — has a payslip, but the salary in force changed after
                                    the last computation (see _salary_changed)
            days_basis_changed    — has a payslip computed with another Salary Days Basis
                                    or LOP deduction setting than the employee's branch has now
    """
    ids = [e.id for e in employees]
    applicable = applicable_configs(ids, cycle.cycle_end)
    payslips = {p['employee_id']: p for p in EmployeePayslip.objects.filter(cycle=cycle, employee_id__in=ids)
                .values('employee_id', 'annual_ctc', 'salary_structure_id', 'identity_snapshot')}
    with_payslip = set(payslips)
    has_results = EmployeePayslip.objects.filter(cycle=cycle).exists()
    changed = _salary_changed(cycle, employees, applicable, payslips)
    working = BranchPayrollConfig.SALARY_DAYS_WORKING
    gross, no_round = BranchPayrollConfig.PRORATION_GROSS_LOP, BranchPayrollConfig.ROUND_NONE
    calendar = BranchPayrollConfig.SALARY_DAYS_CALENDAR

    def _excluded(basis, days):
        # Non-payable weekdays count only under Calendar days (see BranchPayrollConfig.excluded_weekdays).
        return tuple(w for w in BranchPayrollConfig.WEEKDAYS if w in (days or [])) if basis == calendar else ()

    basis_now = {name: (basis or working, lop is not False, method or gross, rounding or no_round,
                        _excluded(basis, excluded))
                 for name, basis, lop, method, rounding, excluded in BranchPayrollConfig.objects.filter(
        branch__branch_name__in={e.branch for e in employees if e.id in with_payslip},
    ).values_list('branch__branch_name', 'salary_days_basis', 'lop_deduction_enabled', 'proration_method',
                  'earned_rounding', 'salary_excluded_weekdays')} if with_payslip else {}
    later_start: dict = {}
    for emp_id, eff in (EmployeeSalaryConfig.objects
                        .filter(employee_id__in=ids, is_active=True, effective_from__gt=cycle.cycle_end)
                        .order_by('effective_from').values_list('employee_id', 'effective_from')):
        later_start.setdefault(emp_id, eff)

    issues = []
    for e in employees:
        cfg = applicable.get(e.id)
        if cfg is not None and e.id in changed:
            issues.append({'id': str(e.id), 'employee_id': e.employee_id or '', 'full_name': e.full_name or '',
                           'effective_from': cfg.effective_from.isoformat(), 'reason': 'salary_changed'})
            continue
        if cfg is not None and e.id in with_payslip:
            snap = payslips[e.id]['identity_snapshot'] or {}
            used = (snap.get('salary_days_basis') or working, snap.get('lop_deduction_enabled', True) is not False,
                    snap.get('proration_method') or gross, snap.get('earned_rounding') or no_round,
                    _excluded(snap.get('salary_days_basis'), snap.get('salary_excluded_weekdays')))
            if used != basis_now.get(e.branch, (working, True, gross, no_round, ())):
                issues.append({'id': str(e.id), 'employee_id': e.employee_id or '', 'full_name': e.full_name or '',
                               'effective_from': None, 'reason': 'days_basis_changed'})
                continue
        if cfg is not None and (e.id in with_payslip or not has_results):
            continue                                            # included, or not computed yet
        row = {'id': str(e.id), 'employee_id': e.employee_id or '', 'full_name': e.full_name or '',
               'effective_from': None}
        if cfg is None:
            later = later_start.get(e.id)
            row['reason'] = 'effective_after_cycle' if later else 'not_assigned'
            row['effective_from'] = later.isoformat() if later else None
        elif specs_for_revision(cfg, e)[0] is None:
            row['reason'] = 'no_structure'
        else:
            row['reason'] = 'recompute_needed'
            row['effective_from'] = cfg.effective_from.isoformat()
        issues.append(row)
    return issues


def _salary_changed(cycle: PayrollCycle, employees, applicable, payslips) -> set:
    """
    Employees whose payslip in `cycle` was computed before their salary in force
    for the cycle changed. No new data: compares the payslip with the revision in
    force now, and the cycle's last computation time (its 'payroll_cycle_processed'
    audit entry, written by every Compute / Recompute) with:
      * the revision's updated_at — a new revision, a date correction or an
        eligibility edit all move it;
      * for older revisions without their own components (computed from the
        shared structure): the structure the payroll would use now, and the
        last change to that structure's components.
    Also flagged without the audit time: a different CTC or salary structure.
    """
    from apps.accounts.models import AuditLog
    if not payslips:
        return set()
    last = (AuditLog.objects.filter(action='payroll_cycle_processed', object_id=str(cycle.pk))
            .order_by('-created_at').values_list('created_at', flat=True).first())
    default_structure = SalaryStructure.objects.filter(is_default=True, is_active=True).first()
    branch_configs = {b.branch_name: getattr(b, 'payroll_config', None)
                      for b in Branch.objects.select_related('payroll_config__salary_structure')}
    component_change: dict = {}

    def components_changed_at(structure_id):
        if structure_id not in component_change:
            component_change[structure_id] = (SalaryComponent.objects.filter(structure_id=structure_id)
                                              .order_by('-updated_at').values_list('updated_at', flat=True).first())
        return component_change[structure_id]

    out = set()
    for e in employees:
        cfg, slip = applicable.get(e.id), payslips.get(e.id)
        if cfg is None or slip is None:
            continue
        if slip['annual_ctc'] is not None and Decimal(slip['annual_ctc']) != Decimal(cfg.annual_ctc):
            out.add(e.id)
            continue
        if last is not None and cfg.updated_at > last:
            out.add(e.id)
            continue
        if not cfg.components.all():                     # older revision: live shared structure
            structure = resolve_template_structure(e, cfg.salary_structure,
                                                   branch_config=branch_configs.get(e.branch),
                                                   default_structure=default_structure)
            if structure is None or structure.pk != slip['salary_structure_id']:
                out.add(e.id)
            elif last is not None:
                changed_at = components_changed_at(structure.pk)
                if changed_at is not None and changed_at > last:
                    out.add(e.id)
    return out


class CycleEligibleEmployeesView(APIView):
    """GET /payroll/cycles/<pk>/eligible-employees/ — the employee population
    Process Payroll would consider for this cycle (before any optional
    selection), for the frontend's employee-selection checklist. Uses the
    exact same _eligible_employees_qs() the real processing pipeline uses,
    so this list can never drift out of sync with what "Process Payroll"
    actually touches. Read-only — no employee-selection state is persisted."""

    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        if not _has_perm(request.user, 'payroll.view'):
            return error('Only HR admin can view payroll cycles.', http_status=403)

        cycle = get_object_or_404(PayrollCycle, pk=pk)

        if not cycle_in_scope(request.user, cycle):
            return error('You can only view payroll for your own branch.', http_status=403)

        eligible_qs = _eligible_employees_qs(cycle).order_by('full_name')
        employees = list(eligible_qs.values('id', 'employee_id', 'full_name', 'department', 'designation'))
        # Salary problems are reported only while payslips can still be recomputed;
        # published / paid / closed cycles are never touched.
        recompute_allowed = cycle.status in _RECOMPUTE_STATUSES
        salary_issues = _salary_issues(cycle, list(eligible_qs)) if recompute_allowed else []
        if recompute_allowed and payroll_rules_apply(cycle):
            # Joining / separation dates for HR review (left-out employees included).
            population = list(cycle_population(cycle).exclude(pk__in=employees_paid_in_other_cycles(cycle)))
            salary_issues += employment_review(cycle, population, employment_facts(population))[1]
        paid_elsewhere = list(
            User.objects.filter(pk__in=employees_paid_in_other_cycles(cycle))
            .filter(pk__in=cycle_population(cycle)).order_by('full_name')
            .values('id', 'employee_id', 'full_name')
        )
        return success('Eligible employees retrieved.', {
            'results': employees, 'count': len(employees),
            # Left out: already paid in another cycle for an overlapping period.
            'already_in_other_cycle': paid_elsewhere,
            'cycle_end': cycle.cycle_end.isoformat(),
            'recompute_allowed': recompute_allowed,
            'salary_issues': salary_issues,
        })


class MarkCyclePaidView(APIView):
    """HR marks a cycle as paid after external bank transfer is done."""

    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        if not _has_perm(request.user, 'payroll.edit'):
            return error('Only HR admin can mark payroll as paid.', http_status=403)

        cycle = get_object_or_404(PayrollCycle, pk=pk)

        if not cycle_in_scope(request.user, cycle):
            return error('You can only update payroll for your own branch.', http_status=403)

        if reapproval_required(cycle, request):
            return error(_REAPPROVAL_MESSAGE, http_status=409)
        if cycle.status not in [
            PayrollCycle.STATUS_QUERY_WINDOW_OPEN,
            PayrollCycle.STATUS_PAYSLIPS_GENERATED,
        ]:
            return error('Cycle must have payslips generated before marking as paid.')

        from apps.payroll.services_payslip_checks import payment_blocker
        blocked = payment_blocker(cycle)
        if blocked:
            return error(blocked[0], data=blocked[1])

        # Dual-confirmation gate: money only moves once the employee side
        # (every payslip acknowledged/resolved) AND the employer side (this
        # explicit confirm step, which locks a bank-detail snapshot) have
        # both signed off — see apps/payroll/views/salary_transfer.py.
        transfer_batch = SalaryTransferBatch.objects.filter(cycle=cycle).first()
        if not transfer_batch or transfer_batch.status != SalaryTransferBatch.STATUS_CONFIRMED:
            return error(
                'Salary transfer must be confirmed (both employee and employer sign-off) '
                'before this cycle can be marked as paid. '
                'POST /payroll/cycles/<id>/salary-transfer/confirm/ first.'
            )

        now = timezone.now()
        cycle.status      = PayrollCycle.STATUS_PAID
        cycle.paid_at     = now
        cycle.marked_paid_by = request.user
        cycle.save(update_fields=['status', 'paid_at', 'marked_paid_by', 'updated_at'])

        payable_statuses = [
            EmployeePayslip.STATUS_DRAFT,
            EmployeePayslip.STATUS_SENT,
            EmployeePayslip.STATUS_ACKNOWLEDGED,
            EmployeePayslip.STATUS_RESOLVED,
        ]
        # Captured before the bulk .update() below, same reasoning as
        # DispatchPayslipsView.post() — a queryset .update() fires no
        # signal, and these rows won't match payable_statuses anymore once
        # it's applied.
        paid_payslips = list(
            cycle.payslips.filter(status__in=payable_statuses).select_related('employee')
        )

        # Mark all draft/sent/acknowledged payslips as paid
        cycle.payslips.filter(status__in=payable_statuses).update(
            status=EmployeePayslip.STATUS_PAID, paid_at=now,
        )

        from apps.notifications.signals import _notify, _send_lifecycle_email
        for payslip in paid_payslips:
            employee = payslip.employee
            _notify(employee, 'Salary Credited',
                    f'Your salary for {cycle.cycle_start.strftime("%B %Y")} has been credited.',
                    'payslip_paid', 'payroll', str(payslip.id))
            _send_lifecycle_email(employee, 'payslip_paid', {
                'employee_name': employee.full_name or employee.email,
                'cycle_month':   cycle.cycle_start.strftime('%B %Y'),
                'net_pay':       f'{payslip.net_pay:.2f}',
            })

        logger.info('Cycle %s marked as paid by %s', pk, request.user.email)
        AuditLog.objects.create(
            user=request.user, action='payroll_cycle_marked_paid', module='payroll',
            object_id=str(cycle.id),
            branch=cycle.branch.branch_name if cycle.branch else '',
            ip_address=get_client_ip(request),
        )
        return success('Cycle marked as paid.', PayrollCycleSerializer(cycle).data)


class CancelPayrollCycleView(APIView):
    """Cancel a payroll cycle that has not yet been paid.

    Requires a reason. Unlinking any expenses that were marked as disbursed
    through payslips in this cycle so they become available for the next run.
    Paid/closed cycles are irreversible and cannot be cancelled.
    """

    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        if not _has_perm(request.user, 'payroll.edit'):
            return error('Only HR admin can cancel payroll cycles.', http_status=403)

        cycle = get_object_or_404(PayrollCycle, pk=pk)

        if not cycle_in_scope(request.user, cycle):
            return error('You can only cancel payroll for your own branch.', http_status=403)

        if cycle.status == PayrollCycle.STATUS_CANCELLED:
            return error('This cycle is already cancelled.')

        if cycle.status in [PayrollCycle.STATUS_PAID, PayrollCycle.STATUS_CLOSED]:
            return error('Paid or closed payroll cycles cannot be cancelled. Contact your finance team.')

        reason = request.data.get('reason', '').strip()
        if not reason:
            return error('A cancellation reason is required.')

        with transaction.atomic():
            payslip_ids = list(cycle.payslips.values_list('id', flat=True))
            if payslip_ids:
                from apps.hrms.models import Expense
                Expense.objects.filter(
                    disbursed_in_payslip_id__in=payslip_ids,
                ).update(disbursed_in_payslip=None)
                logger.info(
                    'Unlinked expenses for %d payslips in cancelled cycle %s',
                    len(payslip_ids), pk,
                )

            cycle.status              = PayrollCycle.STATUS_CANCELLED
            cycle.cancelled_at        = timezone.now()
            cycle.cancelled_by        = request.user
            cycle.cancellation_reason = reason
            cycle.save(update_fields=[
                'status', 'cancelled_at', 'cancelled_by', 'cancellation_reason', 'updated_at',
            ])

        logger.info('Cycle %s cancelled by %s. Reason: %s', pk, request.user.email, reason)
        AuditLog.objects.create(
            user=request.user, action='payroll_cycle_cancelled', module='payroll',
            object_id=str(cycle.id), changes={'reason': reason},
            branch=cycle.branch.branch_name if cycle.branch else '',
            ip_address=get_client_ip(request),
        )
        return success('Payroll cycle cancelled.', PayrollCycleSerializer(cycle).data)
