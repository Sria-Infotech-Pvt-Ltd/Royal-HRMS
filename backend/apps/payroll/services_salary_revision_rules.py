"""Effective-dated CTC history rules (Payroll > Salary Setup > Update CTC).

A CTC record may not start inside payroll already released for the employee: released payslips are never
recalculated, so such a date would show a CTC the employee was not paid on. A back-dated difference is paid as an
arrears adjustment in the next payroll. A new record may not start before the current one (records would overlap)."""
from django.db.models import Max

from apps.payroll.models import EmployeePayslip
from apps.payroll.services_salary_structure import RELEASED_CYCLE_STATUSES


def last_released_payroll_end_for(employee):
    return EmployeePayslip.objects.filter(
        employee=employee, cycle__status__in=RELEASED_CYCLE_STATUSES,
    ).aggregate(last=Max('cycle__cycle_end'))['last']


def revision_date_error(employee, effective_from, current=None) -> str | None:
    """Why a CTC record for `employee` may not start on `effective_from`, or None. `current` is the active record a new
    one would follow (None when correcting a record's own date)."""
    released = last_released_payroll_end_for(employee)
    if released and effective_from <= released:
        return (f'Payroll up to {released:%d %b %Y} has been released for this employee and is never recalculated. '
                'Date the CTC change after it, and pay any back-dated difference as an arrears adjustment.')
    if current is not None and effective_from < current.effective_from:
        return (f'The current CTC record starts on {current.effective_from:%d %b %Y}. A new record cannot start '
                'before it (CTC records may not overlap).')
    return None
