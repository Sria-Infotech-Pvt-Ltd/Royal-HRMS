"""Who payroll leaves out although they work here:

  payroll inactive   set per employee in Salary Setup. Left out of processing, the eligible-employee preview and the readiness
                     counts until HR makes them active again.
  account disabled   an administrator disabled the account (Employee Directory). Left out the same way until it is enabled.
"""
from __future__ import annotations

from datetime import date

from django.db.models import Exists, Q

from apps.payroll.models import EmployeePayrollStatus


def payroll_inactive_employee_ids():
    """A subquery of the primary keys of employees marked inactive for payroll."""
    return EmployeePayrollStatus.objects.filter(is_payroll_active=False).values('employee_id')


def account_disabled_q(start: date, end: date) -> Q:
    """People a payroll for [start, end] leaves out because their account is disabled. Not among them: somebody whose approved last
    working day falls inside the period. Their account is often switched off on that very day, and the final salary is still owed."""
    from apps.accounts.services_lifecycle_status import _applicable_separations

    is_leaving_in_period = Exists(_applicable_separations().filter(proposed_last_working_day__range=(start, end)))
    return Q(is_active=True, login_disabled=True) & ~Q(is_leaving_in_period)


def set_payroll_active(employee, is_active: bool, changed_by) -> bool:
    """Mark `employee` active or inactive for payroll. Returns False when they already were (nothing is written)."""
    current = EmployeePayrollStatus.objects.filter(employee=employee).first()
    was_active = current.is_payroll_active if current else True
    if was_active == is_active:
        return False
    EmployeePayrollStatus.objects.update_or_create(
        employee=employee,
        defaults={'is_payroll_active': is_active, 'changed_by': changed_by},
    )
    return True
