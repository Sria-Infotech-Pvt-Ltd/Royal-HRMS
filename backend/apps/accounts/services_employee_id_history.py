"""The IDs people held before they were confirmed. Such an ID stays theirs: it still finds them, and nobody else can be given it."""
from __future__ import annotations

from datetime import date

from apps.accounts.models import EmployeeIdChange, User


def record_id_change(employee: User, old_id: str, new_id: str, *, effective_date: date, changed_by: User | None) -> EmployeeIdChange:
    """Call inside the transaction that changes the ID. The first ID also goes into legacy_employee_code ("Old Employee ID"), which the
    directory search, the export and old links already use."""
    if old_id and not employee.legacy_employee_code:
        employee.legacy_employee_code = old_id
        employee.save(update_fields=['legacy_employee_code', 'updated_at'])
    return EmployeeIdChange.objects.create(
        employee=employee, old_employee_id=old_id, new_employee_id=new_id, effective_date=effective_date, changed_by=changed_by,
    )


def was_given_up_on_confirmation(employee_id: str, employee: User) -> bool:
    """True when somebody other than `employee` held this ID until they were confirmed."""
    return bool(employee_id) and EmployeeIdChange.objects.filter(old_employee_id=employee_id).exclude(employee=employee).exists()


def employee_for_old_id(employee_id: str) -> User | None:
    """The person who held this ID until they were confirmed. Look for a current holder first: a current ID always wins."""
    change = EmployeeIdChange.objects.filter(old_employee_id=employee_id).select_related('employee').first() if employee_id else None
    return change.employee if change else None


def current_id_for(employee_id: str) -> str:
    """The ID its holder has today. Outside systems (Project Budgeting) keep sending the old one until they are updated."""
    if User.objects.filter(employee_id=employee_id).exists():
        return employee_id
    earlier = employee_for_old_id(employee_id)
    return earlier.employee_id if earlier else employee_id


def people_by_old_id(employee_ids: set[str]) -> dict[str, User]:
    """Old ID -> person, for a whole file of rows in one query."""
    changes = EmployeeIdChange.objects.filter(old_employee_id__in=employee_ids).select_related('employee')
    return {change.old_employee_id: change.employee for change in changes}
