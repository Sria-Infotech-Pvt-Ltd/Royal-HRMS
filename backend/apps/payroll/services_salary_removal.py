"""Deleting a past salary that was entered by mistake (Salary Setup > Salary history).

A historical correction, or an ordinary salary that has ended, can be deleted; the salary in force, a scheduled one and
replaced ordinary records stay. The period goes back to the salary before it (for a correction: to the earlier correction
it had replaced); without one, the employee has no salary for those dates. Nothing already paid or applied changes:
  * a salary that a released payslip was calculated on, or whose arrears were paid, is refused;
  * a salary an appraisal increment added is refused: that link is what stops the increment being applied twice;
  * arrears that are still waiting for a later payroll are taken out with it;
  * unreleased drafts of its period are marked outdated, so they cannot be released until they are recomputed.
The record leaves the salary history, but the audit log keeps every value it had, who deleted it and when.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from django.db import transaction

from apps.accounts.models import AuditLog, User
from apps.payroll.models import EmployeePayslip, EmployeeSalaryConfig
from apps.payroll.services_payroll_outdated import mark_month_payslips_outdated
from apps.payroll.services_salary_impact import SalaryChangeRefused, months_to_recompute, refuse_own_history
from apps.payroll.services_salary_setup_eligibility import is_salary_setup_eligible, not_eligible_message
from apps.payroll.services_salary_structure import RELEASED_CYCLE_STATUSES
from apps.payroll.services_salary_timeline import end_dates, record_in_force

logger = logging.getLogger(__name__)

ADD_ANOTHER = 'Add another historical correction with the right amount instead.'
ONLY_PAST = 'Only a previous salary or a historical correction can be deleted.'


@dataclass
class RemovedSalary:
    effective_from: date
    effective_to: date | None
    brought_back: bool = False                              # an earlier correction for the same date is used again
    first_salary_from: date | None = None                   # set when no salary is left for its dates
    arrears_months: list = field(default_factory=list)      # unpaid arrears taken out with it
    months_to_recompute: list = field(default_factory=list)


def _replaced_by(record, records):
    """The correction for the same date that the correction `record` was saved over, or None (an ordinary salary cannot be
    saved over by a correction: historical_date_error)."""
    if record.is_superseded or not record.is_historical_correction:
        return None
    earlier = [other for other in records if other.is_superseded and other.effective_from == record.effective_from
               and other.created_at < record.created_at]
    if not earlier:
        return None
    replaced = max(earlier, key=lambda other: other.created_at)
    # An ordinary revision saved in between had already replaced it, together with everything from its own date on.
    was_replaced_before = any(
        not other.is_historical_correction and other.effective_from <= replaced.effective_from
        and replaced.created_at < other.created_at < record.created_at for other in records
    )
    return None if was_replaced_before or not replaced.is_historical_correction else replaced


def timeline_without(record, records) -> list:
    """The salaries in force once `record` is deleted, oldest first. `records`: all the employee's records."""
    remaining = [other for other in records if not other.is_superseded and other.pk != record.pk]
    replaced = _replaced_by(record, records)
    return sorted([*remaining, *([replaced] if replaced else [])], key=lambda other: other.effective_from)


def _is_past_salary(record, records) -> bool:
    """A historical correction, or an ordinary salary that a later one has already taken over from."""
    return record.is_historical_correction or not record.is_superseded and any(
        not other.is_superseded and record.effective_from < other.effective_from <= date.today() for other in records)


def is_deletable(record, records) -> bool:
    """Whether the history offers to delete `record`: a past salary that is not the employee's only one. Payroll already
    paid on it is checked when it is deleted."""
    return _is_past_salary(record, records) and bool(timeline_without(record, records))


def leaves_no_salary(record, records) -> bool:
    """Whether the employee has no salary for the dates of `record` once it is deleted: there is none before it."""
    remaining = timeline_without(record, records)
    return not record.is_superseded and bool(remaining) and remaining[0].effective_from > record.effective_from


def _paid_salaries(payslip) -> set:
    """The annual CTCs a payslip was calculated on (more than one when the salary changed inside the period)."""
    segments = (payslip.calculation_details or {}).get('salary_segments') or []
    return {Decimal(str(segment['annual_ctc'])) for segment in segments} or {payslip.annual_ctc}


def _released_months_paid_on(record, records, remaining) -> list[str]:
    """Released months whose payslip was calculated on `record`, also when it was replaced afterwards. Payroll released
    before a correction was added is not: its payslips carry a salary of `remaining`, the timeline without it. An ordinary
    salary cannot be added into released payroll, so every released month of its period counts."""
    last_day = end_dates([other for other in records if not other.is_superseded]).get(record.pk)
    payslips = EmployeePayslip.objects.filter(
        employee_id=record.employee_id, cycle__status__in=RELEASED_CYCLE_STATUSES, cycle__cycle_end__gte=record.effective_from,
    ).select_related('cycle').order_by('cycle__cycle_start')
    months = []
    for payslip in payslips:
        without = {
            other.annual_ctc for other in (
                record_in_force(remaining, payslip.cycle.cycle_start), record_in_force(remaining, payslip.cycle.cycle_end),
            ) if other is not None
        }
        in_its_period = (not record.is_historical_correction and last_day is not None
                         and payslip.cycle.cycle_start <= last_day)
        if in_its_period or record.annual_ctc in _paid_salaries(payslip) - without:
            months.append(f'{payslip.cycle.cycle_start:%b %Y}')
    return months


def _is_paid(adjustment) -> bool:
    return EmployeePayslip.objects.filter(
        employee_id=adjustment.employee_id, cycle__status__in=RELEASED_CYCLE_STATUSES,
        cycle__cycle_start__year=adjustment.month.year, cycle__cycle_start__month=adjustment.month.month,
    ).exists()


def _snapshot(record, last_day, brought_back) -> dict:
    return {
        'salary_record': str(record.pk), 'annual_ctc': str(record.annual_ctc),
        'annual_variable_pay': str(record.annual_variable_pay), 'effective_from': record.effective_from.isoformat(),
        'was_historical_correction': record.is_historical_correction,
        'effective_to': last_day.isoformat() if last_day else None, 'was_replaced': record.is_superseded,
        'salary_structure': record.salary_structure.name if record.salary_structure else None,
        'earnings_override': record.earnings_override, 'reason': record.reason, 'note': record.reason_note,
        'recorded_by': str(record.created_by_id) if record.created_by_id else None,
        'recorded_at': record.created_at.isoformat(), 'used_again': str(brought_back.pk) if brought_back else None,
    }


def _checked_timeline_without(record, records, employee, actor) -> list:
    """The salaries in force once `record` is deleted; raises SalaryChangeRefused when it has to stay."""
    refuse_own_history(employee, actor, True)
    if not is_salary_setup_eligible(employee):
        raise SalaryChangeRefused(not_eligible_message(employee))
    if not _is_past_salary(record, records):
        raise SalaryChangeRefused(ONLY_PAST)
    remaining = timeline_without(record, records)
    if not remaining:
        raise SalaryChangeRefused('This is the only salary of this employee, so it cannot be deleted.')
    if record.performance_outcomes.exists():
        raise SalaryChangeRefused('This salary was added by an appraisal increment, so it stays in the history.')
    paid_months = _released_months_paid_on(record, records, remaining)
    if paid_months:
        raise SalaryChangeRefused(
            f'Payroll for {", ".join(paid_months)} was released on this salary, so it stays in the history. {ADD_ANOTHER}')
    return remaining


def delete_past_salary(record_id, actor, *, ip_address=None) -> RemovedSalary:
    """Deletes the salary, or raises SalaryChangeRefused with the reason it has to stay."""
    with transaction.atomic():
        employee_id = EmployeeSalaryConfig.objects.filter(pk=record_id).values_list('employee_id', flat=True).first()
        # The lock every salary change takes: nothing is added, paid or deleted twice at the same time.
        employee = User.objects.select_for_update(of=('self',)).filter(pk=employee_id).first()
        records = list(EmployeeSalaryConfig.objects.select_related('salary_structure').filter(
            employee_id=employee_id).order_by('effective_from', 'created_at'))
        record = next((item for item in records if item.pk == record_id), None)
        if record is None:
            raise SalaryChangeRefused('This salary has already been deleted.', http_status=404)
        remaining = _checked_timeline_without(record, records, employee, actor)
        arrears = list(record.arrears_requests.select_related('adjustment').order_by('created_at'))
        adjustments = [request.adjustment for request in arrears if request.adjustment]
        paid = next(filter(_is_paid, adjustments), None)
        if paid is not None:
            raise SalaryChangeRefused(
                f'The arrears of this salary were paid in {paid.month:%B %Y}, so it stays in the history. {ADD_ANOTHER}')

        brought_back = next((other for other in remaining if other.is_superseded), None)
        last_day = end_dates([other for other in records if not other.is_superseded]).get(record.pk)
        result = RemovedSalary(record.effective_from, last_day, brought_back=brought_back is not None)
        if leaves_no_salary(record, records):
            result.first_salary_from = remaining[0].effective_from
        changes = _snapshot(record, last_day, brought_back)
        changes['arrears_removed'] = [
            {'month': item.month.isoformat(), 'type': item.type, 'label': item.label, 'amount': str(item.amount)}
            for item in adjustments
        ]
        for request in arrears:
            request.delete()   # its lines go with it; the payslips they refer to are untouched
        for month in sorted({item.month for item in adjustments}):
            mark_month_payslips_outdated(employee.pk, month, 'Salary arrears were removed from this month.')
            result.arrears_months.append(f'{month:%B %Y}')
        for adjustment in adjustments:
            adjustment.delete()
        was_latest = record.is_active
        record.delete()        # signals_outdated marks the drafts of its period outdated
        if brought_back is not None:
            EmployeeSalaryConfig.objects.filter(pk=brought_back.pk).update(is_superseded=False)
        if was_latest:
            EmployeeSalaryConfig.objects.filter(pk=remaining[-1].pk).update(is_active=True)
        AuditLog.objects.create(
            user=actor, action='past_salary_deleted', module='payroll', object_id=str(employee.pk),
            changes=changes, branch=employee.branch, ip_address=ip_address,
        )
        result.months_to_recompute = months_to_recompute(employee)
    logger.info('Past salary %s of employee %s deleted by user %s', record_id, employee.pk, actor.pk)
    return result
