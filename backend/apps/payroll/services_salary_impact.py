"""What a salary change does to payroll already calculated, and carrying it out (Salary Setup > Update CTC).

Every period the new record covers that already has payslips is listed, old against revised:
  * not released (payslips_generated): the draft can be recomputed. If the payroll committee had approved it, recomputing
    sends it back for approval, exactly as "Recompute" on the Payroll screen does;
  * released (dispatched, paid or closed): the payslip is never touched. The net difference can be paid (or recovered)
    as an adjustment in a later payroll, with every figure that changed recorded against the original payslip
    (ArrearsRequest / ArrearsLine).

For a released payslip the difference is the effect of the salary change alone: the period is calculated twice on
today's rules, on the stored history and on the proposed one. Comparing with the payslip directly would also pay out
unrelated changes made since (PF settings, statutory rates); when those exist, the row says so.

An adjustment pays the NET difference. The PF, ESI, PT and TDS differences are recorded in the arrears lines and shown,
for the payroll team to report in the statutory returns: no return is changed here.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from django.db import transaction
from django.db.models import Q

from apps.accounts.models import AuditLog, User
from apps.payroll.engine.legacy import (
    PayrollAlreadyProcessing, _calculate_cycle, _eligible_employees_qs, process_payroll_cycle,
)
from apps.payroll.models import ArrearsLine, ArrearsRequest, EmployeePayslip, PayrollAdjustment, PayrollCycle
from apps.payroll.services_payroll_method import is_attendance_based
from apps.payroll.services_salary_assignment import SalaryRevisionPlan, plan_salary_revision, store_salary_revision
from apps.payroll.services_salary_structure import RELEASED_CYCLE_STATUSES
from apps.payroll.services_salary_timeline import ONE_DAY

logger = logging.getLogger(__name__)

ZERO = Decimal('0')
RULE_CHANGE_TOLERANCE = Decimal('1.00')
SUMMARY_FIELDS = ('gross_earnings', 'total_deductions', 'employer_contributions_total', 'net_pay')
# Every figure recorded in the arrears lines when it changes.
LINE_FIELDS = (
    'basic', 'hra', 'special_allowance', 'gross_earnings', 'pf_wage_base', 'pf_employee', 'vpf_employee', 'pf_employer',
    'pf_eps_employer', 'pf_epf_employer', 'esi_employee', 'esi_employer', 'pt_deduction', 'lwf_employee', 'lwf_employer',
    'income_tax', 'gratuity_provision', 'total_deductions', 'employer_contributions_total', 'net_pay',
)

DRAFT, APPROVED, RELEASED = 'draft', 'approved', 'released'


class SalaryChangeRefused(Exception):
    def __init__(self, message: str, data: dict | None = None, http_status: int = 400):
        super().__init__(message)
        self.message, self.data, self.http_status = message, data or {}, http_status


@dataclass
class PeriodImpact:
    cycle: PayrollCycle
    payslip: EmployeePayslip | None
    state: str
    old: dict
    revised: dict
    can_recompute: bool = False
    note: str = ''

    @property
    def difference(self) -> dict:
        return {name: self.revised[name] - self.old[name] for name in LINE_FIELDS}

    @property
    def arrears_amount(self) -> Decimal:
        return self.difference['net_pay'] if self.state == RELEASED else ZERO

    def as_dict(self) -> dict:
        difference = self.difference
        return {
            'cycle_id': str(self.cycle.pk), 'cycle_start': self.cycle.cycle_start.isoformat(),
            'cycle_end': self.cycle.cycle_end.isoformat(), 'cycle_status': self.cycle.status, 'state': self.state,
            'has_payslip': self.payslip is not None, 'can_recompute': self.can_recompute,
            'arrears_amount': str(self.arrears_amount), 'note': self.note,
            'old': {name: str(self.old[name]) for name in SUMMARY_FIELDS},
            'revised': {name: str(self.revised[name]) for name in SUMMARY_FIELDS},
            'difference': {name: str(difference[name]) for name in SUMMARY_FIELDS},
            'statutory_difference': {
                name: str(difference[name])
                for name in ('pf_employee', 'pf_employer', 'esi_employee', 'esi_employer', 'pt_deduction', 'income_tax')
                if difference[name]
            },
        }


@dataclass
class SalaryChangeResult:
    config: object = None
    unchanged: bool = False
    recomputed: list = field(default_factory=list)
    not_recomputed: list = field(default_factory=list)
    still_outdated: list = field(default_factory=list)   # drafts that cannot be released until they are recomputed
    arrears_month: date | None = None
    arrears_total: Decimal = ZERO


def _figures(source) -> dict:
    """LINE_FIELDS of a payslip, or of calculated payslip fields; zeros for None."""
    if source is None:
        return dict.fromkeys(LINE_FIELDS, ZERO)
    read = source.get if isinstance(source, dict) else lambda name: getattr(source, name)
    return {name: Decimal(str(read(name) or 0)) for name in LINE_FIELDS}


def affected_period(plan: SalaryRevisionPlan):
    """(first day, last day or None) the new record will be in force."""
    later = [record.effective_from for record in plan.kept if record.effective_from > plan.effective_from]
    return plan.effective_from, (min(later) - ONE_DAY if later else None)


def _affected_cycles(employee, start, end):
    own_branch = Q(branch__isnull=True) | Q(branch__branch_name=employee.branch)
    cycles = PayrollCycle.objects.filter(cycle_end__gte=start).filter(
        Q(status__in=[*RELEASED_CYCLE_STATUSES, PayrollCycle.STATUS_PAYSLIPS_GENERATED], payslips__employee=employee)
        | (Q(status=PayrollCycle.STATUS_PAYSLIPS_GENERATED) & own_branch)
    )
    if end is not None:
        cycles = cycles.filter(cycle_start__lte=end)
    return cycles.select_related('branch').order_by('cycle_start').distinct()


def _may_process(actor, cycle) -> bool:
    """The same rule as Process Payroll: settings admins, or payroll staff for their own Company Code's cycles."""
    from apps.payroll.views.shared import _is_admin, _resolve_user_branch

    if _is_admin(actor):
        return True
    branch = _resolve_user_branch(actor)
    return branch is not None and cycle.branch_id == branch.pk


def _calculated(cycle, employee, records):
    until = [record for record in records if record.effective_from <= cycle.cycle_end]
    return _calculate_cycle(cycle, [employee], salary_records={employee.pk: until}).computed.get(employee.pk)


def _released_impact(cycle, payslip, employee, plan, proposed) -> PeriodImpact:
    paid = _figures(payslip)
    revised = _calculated(cycle, employee, proposed)
    if revised is None:
        return PeriodImpact(cycle, payslip, RELEASED, paid, paid,
                            note='This period cannot be calculated on the new salary, so no difference is shown.')
    before = _calculated(cycle, employee, plan.records)
    new, note = _figures(revised), ''
    if before is None:
        return PeriodImpact(cycle, payslip, RELEASED, paid, new)
    base = _figures(before)
    if abs(base['net_pay'] - paid['net_pay']) > RULE_CHANGE_TOLERANCE:
        note = ('This payslip does not match a calculation of the recorded salary on today\'s rules (settings changed, or an '
                'earlier correction). The difference shown is the effect of this salary change only.')
    # What was paid plus the effect of the salary change alone (see the module docstring).
    return PeriodImpact(cycle, payslip, RELEASED, paid, {name: paid[name] + new[name] - base[name] for name in LINE_FIELDS},
                        note=note)


def _draft_impact(cycle, payslip, employee, proposed, actor) -> PeriodImpact | None:
    if not _eligible_employees_qs(cycle).filter(pk=employee.pk).exists():
        return None
    revised = _calculated(cycle, employee, proposed)
    if revised is None and payslip is None:
        return None
    state = APPROVED if cycle.committee_l1_approved_at else DRAFT
    impact = PeriodImpact(cycle, payslip, state, _figures(payslip), _figures(revised or payslip))
    if revised is None:
        impact.note = 'This period cannot be calculated on the new salary. Check its salary structure.'
    elif is_attendance_based(cycle):
        impact.note = 'This payroll was calculated from attendance. Recompute the whole payroll from the Payroll screen.'
    elif not _may_process(actor, cycle):
        impact.note = 'Only an administrator can recompute this payroll.'
    else:
        impact.can_recompute = True
        if state == APPROVED:
            impact.note = 'The payroll committee approved this payroll. Recomputing it sends it back for approval.'
    return impact


def period_impacts(employee, plan: SalaryRevisionPlan, actor) -> list[PeriodImpact]:
    start, end = affected_period(plan)
    cycles = list(_affected_cycles(employee, start, end))
    payslips = {slip.cycle_id: slip for slip in EmployeePayslip.objects.filter(employee=employee, cycle__in=cycles)}
    proposed = plan.proposed_records()
    impacts = []
    for cycle in cycles:
        payslip = payslips.get(cycle.pk)
        if cycle.status in RELEASED_CYCLE_STATUSES:
            impacts.append(_released_impact(cycle, payslip, employee, plan, proposed))
        else:
            impact = _draft_impact(cycle, payslip, employee, proposed, actor)
            if impact is not None:
                impacts.append(impact)
    return impacts


# ── Arrears month ────────────────────────────────────────────────────────────────────────────────────────────────────

def _next_month(day: date) -> date:
    return date(day.year + day.month // 12, day.month % 12 + 1, 1)


def _released_cycles_for(employee):
    """Released payrolls this employee was, or would have been, part of: nothing can be added to them any more."""
    return PayrollCycle.objects.filter(status__in=RELEASED_CYCLE_STATUSES).filter(
        Q(payslips__employee=employee) | Q(branch__isnull=True) | Q(branch__branch_name=employee.branch)
    )


def default_arrears_month(employee) -> date:
    """The next payroll that has not been released: an open one if there is one, else the coming month."""
    last = _released_cycles_for(employee).order_by('-cycle_start').values_list('cycle_start', flat=True).first()
    open_cycles = PayrollCycle.objects.filter(
        Q(branch__isnull=True) | Q(branch__branch_name=employee.branch),
    ).exclude(status__in=[*RELEASED_CYCLE_STATUSES, PayrollCycle.STATUS_CANCELLED])
    if last is not None:
        open_cycles = open_cycles.filter(cycle_start__gt=last)
    following = open_cycles.order_by('cycle_start').values_list('cycle_start', flat=True).first()
    if following is not None:
        return following.replace(day=1)
    this_month = date.today().replace(day=1)
    return max(this_month, _next_month(last)) if last is not None else this_month


def _checked_arrears_month(employee, month: date | None) -> date:
    if month is None:
        return default_arrears_month(employee)
    month = month.replace(day=1)
    if _released_cycles_for(employee).filter(cycle_start__gte=month).exists():
        raise SalaryChangeRefused(f'Payroll for {month:%B %Y} or later has already been released. Choose a later month '
                                  'for the arrears.')
    return month


# ── Preview and apply ────────────────────────────────────────────────────────────────────────────────────────────────

def _refuse_own_history(employee, actor, historical) -> None:
    if historical and employee.pk == actor.pk:
        raise SalaryChangeRefused('You cannot correct your own salary history. Ask another administrator.',
                                  http_status=403)


def preview_salary_change(employee, data, actor, *, historical) -> dict:
    """The salary history as it will be, and every calculated payroll period the change touches. Nothing is saved."""
    _refuse_own_history(employee, actor, historical)
    plan = plan_salary_revision(employee, data, historical=historical)
    if plan.unchanged:
        return {'unchanged': True, 'timeline': [], 'periods': []}
    if plan.error and plan.serializer is None:
        raise SalaryChangeRefused(plan.error, plan.error_data)
    # A missing note is asked for on saving; it must not hide the preview.
    if plan.error and 'reason_note' not in plan.error_data.get('errors', {}):
        raise SalaryChangeRefused(plan.error, plan.error_data)
    start, end = affected_period(plan)
    proposed = plan.proposed_records()
    replaced_ids = {record.pk for record in plan.replaced}
    impacts = period_impacts(employee, plan, actor)
    stored_ids = {record.pk for record in plan.records}
    timeline = []
    for index, record in enumerate(proposed):
        following = proposed[index + 1] if index + 1 < len(proposed) else None
        timeline.append({
            'annual_ctc': str(record.annual_ctc), 'monthly_ctc': str(round(Decimal(record.annual_ctc) / 12, 2)),
            'effective_from': record.effective_from.isoformat(),
            'effective_to': (following.effective_from - ONE_DAY).isoformat() if following else None,
            'is_new': record.pk not in stored_ids,
        })
    return {
        'unchanged': False, 'is_historical': historical,
        'affected_from': start.isoformat(), 'affected_to': end.isoformat() if end else None,
        'replaces_record': bool(replaced_ids), 'timeline': timeline,
        'periods': [impact.as_dict() for impact in impacts],
        'arrears_month': default_arrears_month(employee).isoformat(),
    }


def _chosen(impacts, ids, allowed, message) -> list[PeriodImpact]:
    by_id = {str(impact.cycle.pk): impact for impact in impacts}
    chosen = []
    for cycle_id in dict.fromkeys(ids):
        impact = by_id.get(cycle_id)
        if impact is None or not allowed(impact):
            raise SalaryChangeRefused(message, http_status=409)
        chosen.append(impact)
    return sorted(chosen, key=lambda impact: impact.cycle.cycle_start)


def _create_arrears(config, impacts, month, actor) -> None:
    """One adjustment and one arrears record per released period. The original payslip is only referred to."""
    for impact in impacts:
        amount = impact.arrears_amount
        adjustment = PayrollAdjustment.objects.create(
            employee=config.employee, month=month, amount=abs(amount), created_by=actor,
            type=PayrollAdjustment.ARREAR if amount > 0 else PayrollAdjustment.DEDUCTION,
            label=f'Salary {"arrears" if amount > 0 else "recovery"} for {impact.cycle.cycle_start:%b %Y}',
        )
        request = ArrearsRequest.objects.create(
            employee=config.employee, trigger=ArrearsRequest.TRIGGER_COMPENSATION, status=ArrearsRequest.STATUS_PREVIEWED,
            trigger_note=f'Historical salary correction from {config.effective_from:%d %b %Y}.', created_by=actor,
            salary_config=config, adjustment=adjustment,
        )
        ArrearsLine.objects.bulk_create([
            ArrearsLine(request=request, affected_payslip=impact.payslip, component_code=name.upper(),
                        original_amount=impact.old[name], corrected_amount=impact.revised[name], difference=difference)
            for name, difference in impact.difference.items() if difference
        ])
    EmployeePayslip.objects.filter(
        employee=config.employee, status=EmployeePayslip.STATUS_DRAFT, cycle__cycle_start__year=month.year,
        cycle__cycle_start__month=month.month, cycle__status=PayrollCycle.STATUS_PAYSLIPS_GENERATED,
    ).update(is_outdated=True, outdated_reason='Salary arrears were added to this month.')


def _recompute(config, impacts, actor, ip_address, result) -> None:
    from apps.payroll.services_committee import on_payroll_calculated

    for impact in impacts:
        cycle, label = impact.cycle, f'{impact.cycle.cycle_start:%b %Y}'
        try:
            # Read again: it may have been dispatched since the preview, and a released payroll is never recalculated.
            cycle.refresh_from_db()
            outcome = process_payroll_cycle(cycle, selected_employee_codes=[config.employee.employee_id])
        except PayrollAlreadyProcessing:
            result.not_recomputed.append(label)
            continue
        except Exception:
            # The salary is saved; the draft stays marked outdated, so it cannot be dispatched until it is recomputed.
            logger.exception('Recompute of cycle %s after a salary change failed', cycle.pk)
            result.not_recomputed.append(label)
            continue
        on_payroll_calculated(cycle, actor, ip_address)
        AuditLog.objects.create(
            user=actor, action='payroll_cycle_processed', module='payroll', object_id=str(cycle.pk),
            changes={'is_reprocess': True, 'payslip_count': outcome['created_count'],
                     'skipped_count': len(outcome['skipped']), 'employee': str(config.employee_id),
                     'salary_record': str(config.pk)},
            branch=cycle.branch.branch_name if cycle.branch else '', ip_address=ip_address,
        )
        (result.recomputed if outcome['created_count'] else result.not_recomputed).append(label)


def _outdated_months(employee, already_reported) -> list[str]:
    """Months whose draft payslip is waiting to be recomputed: left unticked, or arrears were added to it."""
    starts = EmployeePayslip.objects.filter(
        employee=employee, is_outdated=True, cycle__status=PayrollCycle.STATUS_PAYSLIPS_GENERATED,
    ).order_by('cycle__cycle_start').values_list('cycle__cycle_start', flat=True)
    return [label for label in (f'{start:%b %Y}' for start in starts) if label not in already_reported]


def apply_salary_change(employee, data, actor, *, historical=False, recompute_cycles=(), arrears_cycles=(),
                        arrears_month=None, expected_arrears_total=None, ip_address=None) -> SalaryChangeResult:
    """Saves the salary record and any arrears together, then recomputes the chosen unreleased periods."""
    _refuse_own_history(employee, actor, historical)
    result = SalaryChangeResult()
    with transaction.atomic():
        # One salary change at a time per employee: a double click cannot add a record, or its arrears, twice.
        User.objects.select_for_update(of=('self',)).get(pk=employee.pk)
        plan = plan_salary_revision(employee, data, historical=historical)
        if plan.error:
            raise SalaryChangeRefused(plan.error, plan.error_data)
        if plan.unchanged:
            result.config, result.unchanged = plan.unchanged, True
            return result
        impacts = period_impacts(employee, plan, actor) if recompute_cycles or arrears_cycles else []
        changed = 'Payroll changed since this preview. Review the affected periods again.'
        to_recompute = _chosen(impacts, recompute_cycles, lambda item: item.can_recompute, changed)
        to_pay = _chosen(impacts, arrears_cycles, lambda item: item.arrears_amount != 0, changed)
        result.arrears_total = sum((impact.arrears_amount for impact in to_pay), ZERO)
        if to_pay:
            if expected_arrears_total is None or expected_arrears_total != result.arrears_total:
                raise SalaryChangeRefused(changed, http_status=409)
            result.arrears_month = _checked_arrears_month(employee, arrears_month)
        before = plan.current
        result.config = store_salary_revision(plan, actor)
        if to_pay:
            _create_arrears(result.config, to_pay, result.arrears_month, actor)
        AuditLog.objects.create(
            user=actor, module='payroll', object_id=str(employee.pk), branch=employee.branch, ip_address=ip_address,
            action='salary_historical_correction' if historical else 'salary_revision_saved',
            changes={
                'salary_record': str(result.config.pk), 'effective_from': result.config.effective_from.isoformat(),
                'annual_ctc': str(result.config.annual_ctc), 'reason': result.config.reason,
                'note': result.config.reason_note,
                'previous_annual_ctc': str(before.annual_ctc) if before else None,
                'replaced_records': [str(record.pk) for record in plan.replaced],
                'arrears_month': result.arrears_month.isoformat() if result.arrears_month else None,
                'arrears_total': str(result.arrears_total),
                'arrears_periods': [impact.cycle.cycle_start.isoformat() for impact in to_pay],
            },
        )
    # After the salary is stored: a period that cannot be recomputed stays outdated, it does not undo the salary.
    _recompute(result.config, to_recompute, actor, ip_address, result)
    result.still_outdated = _outdated_months(employee, result.not_recomputed)
    return result
