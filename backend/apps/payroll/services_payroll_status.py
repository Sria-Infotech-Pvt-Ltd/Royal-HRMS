"""Payroll active / inactive per employee (Salary Setup). An inactive employee is left out of payroll processing, the
eligible-employee preview and the readiness counts until HR makes them active again."""
from __future__ import annotations

from apps.payroll.models import EmployeePayrollStatus


def payroll_inactive_employee_ids():
    """A subquery of the primary keys of employees marked inactive for payroll."""
    return EmployeePayrollStatus.objects.filter(is_payroll_active=False).values('employee_id')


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
