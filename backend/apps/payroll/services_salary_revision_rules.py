"""Effective-dated CTC history rules (Payroll > Salary Setup > Update CTC).

An ordinary revision follows the current record: it may not start before it, nor inside payroll already released for the
employee. An authorised administrator can still record a salary for an earlier period, as a historical correction
(historical_date_error): the records on either side keep their values, the period between them is split by the new start
date, and released payslips stay as they are, any difference being paid as arrears (services_salary_impact)."""
from django.db.models import Max

from apps.payroll.models import EmployeePayslip
from apps.payroll.services_salary_structure import RELEASED_CYCLE_STATUSES
from apps.payroll.services_salary_timeline import end_dates, timelines

# What a record pays. Changing one of these on a record that released payroll was calculated from would rewrite history.
PAY_FIELDS = ('annual_ctc', 'annual_variable_pay', 'salary_structure', 'earnings_override')


def _released_payslips(employee):
    return EmployeePayslip.objects.filter(employee=employee, cycle__status__in=RELEASED_CYCLE_STATUSES)


def last_released_payroll_end_for(employee):
    return _released_payslips(employee).aggregate(last=Max('cycle__cycle_end'))['last']


def revision_date_error(employee, effective_from, current=None) -> str | None:
    """Why an ordinary CTC record for `employee` may not start on `effective_from`, or None. `current` is the latest
    record a new one would follow (None when correcting a record's own date)."""
    released = last_released_payroll_end_for(employee)
    if released and effective_from <= released:
        return (f'Payroll up to {released:%d %b %Y} has been released for this employee and is never recalculated. '
                'Date the CTC change after it, or save it as a historical correction: any difference is then paid as '
                'arrears.')
    if current is not None and effective_from < current.effective_from:
        return (f'The current CTC record starts on {current.effective_from:%d %b %Y}. To record an earlier salary, save '
                'it as a historical correction.')
    return None


def historical_date_error(employee, effective_from, records) -> str | None:
    """Why a historical record may not start on `effective_from`, or None. `records`: the employee's timeline."""
    joined = employee.date_of_joining
    if joined and effective_from < joined:
        return f'This employee joined on {joined:%d %b %Y}. A salary cannot start before that date.'
    same_day = next((record for record in records if record.effective_from == effective_from), None)
    if same_day is not None and not same_day.is_historical_correction:
        return (f'A salary record already starts on {effective_from:%d %b %Y}. Two records cannot start on the same day: '
                'choose another date.')
    return None


def _changes_pay(config, validated) -> bool:
    for name in PAY_FIELDS:
        if name not in validated:
            continue
        new, old = validated[name], getattr(config, name)
        if name == 'salary_structure':
            # The screens send the structure a blank one resolves to: naming the default is not a change of pay.
            from apps.payroll.services_salary_assignment import resolve_structure_for_employee

            old_id = config.salary_structure_id or resolve_structure_for_employee(config.employee)
            if new is not None and new.pk != old_id:
                return True
        elif new != old:
            return True
    return False


def correction_error(config, validated) -> tuple[str, str] | None:
    """(field, reason) why an existing record may not be edited to `validated`, or None."""
    if config.is_superseded:
        return 'effective_from', 'This salary record was replaced by a later one and is kept as history only.'
    employee = config.employee
    records = timelines([employee.pk]).get(employee.pk, [])
    ends = end_dates(records)
    new_date = validated.get('effective_from') or config.effective_from
    if new_date != config.effective_from:
        problem = revision_date_error(employee, min(new_date, config.effective_from))
        if problem:
            return 'effective_from', problem
        for other in records:
            crosses = (other.effective_from - new_date).days * (other.effective_from - config.effective_from).days <= 0
            if other.pk != config.pk and crosses:
                return 'effective_from', (
                    f'Another salary record starts on {other.effective_from:%d %b %Y}. This record cannot be moved onto '
                    'or past it.')
    if _changes_pay(config, validated):
        released = _released_payslips(employee).filter(cycle__cycle_end__gte=config.effective_from)
        if ends.get(config.pk):
            released = released.filter(cycle__cycle_start__lte=ends[config.pk])
        if released.exists():
            return 'annual_ctc', ('Payroll has already been released on this salary, so its amounts are kept. Save the new '
                                  'amount from a later date, or as a historical correction.')
    return None
