"""Marks unreleased draft payslips outdated when something they were calculated from changes.

Only payslips of a cycle whose payslips were calculated but not yet dispatched are touched (cycle status
payslips_generated, payslip still a draft). Released payroll is frozen: nothing here changes it. Recalculating the cycle
clears the mark (the engine writes is_outdated=False). Dispatch refuses while any payslip is outdated
(services_payroll_validation)."""
from apps.payroll.models import EmployeePayslip, PayrollCycle

_REASON_LENGTH = 200


def _unreleased():
    return EmployeePayslip.objects.filter(
        status=EmployeePayslip.STATUS_DRAFT, cycle__status=PayrollCycle.STATUS_PAYSLIPS_GENERATED, is_outdated=False,
    )


def mark_employee_payslips_outdated(employee_ids, reason: str) -> int:
    return _unreleased().filter(employee_id__in=list(employee_ids)).update(
        is_outdated=True, outdated_reason=reason[:_REASON_LENGTH],
    )


def mark_salary_period_outdated(record, reason: str) -> int:
    """The employee's drafts of the periods `record` is, or until it was deleted was, in force in: up to the day before
    the next record. The others are still paid on the same salary."""
    from apps.payroll.services_salary_timeline import timeline_records

    payslips = _unreleased().filter(employee_id=record.employee_id, cycle__cycle_end__gte=record.effective_from)
    following = timeline_records([record.employee_id]).filter(effective_from__gt=record.effective_from).first()
    if following is not None:
        payslips = payslips.filter(cycle__cycle_start__lt=following.effective_from)
    return payslips.update(is_outdated=True, outdated_reason=reason[:_REASON_LENGTH])


def mark_month_payslips_outdated(employee_id, month, reason: str) -> int:
    """The employee's draft of one payroll month: its one-time adjustments changed."""
    return _unreleased().filter(
        employee_id=employee_id, cycle__cycle_start__year=month.year, cycle__cycle_start__month=month.month,
    ).update(is_outdated=True, outdated_reason=reason[:_REASON_LENGTH])


def mark_branch_payslips_outdated(branch_name: str, reason: str) -> int:
    return _unreleased().filter(employee__branch=branch_name).update(
        is_outdated=True, outdated_reason=reason[:_REASON_LENGTH],
    )


def mark_structure_payslips_outdated(structure_id, reason: str) -> int:
    return _unreleased().filter(salary_structure_id=structure_id).update(
        is_outdated=True, outdated_reason=reason[:_REASON_LENGTH],
    )


def mark_all_payslips_outdated(reason: str) -> int:
    return _unreleased().update(is_outdated=True, outdated_reason=reason[:_REASON_LENGTH])
