"""Who Salary Setup is for: permanent employees only (User.employee_type == Permanent, the employee master's own value).

Salary Setup lists, searches, counts, pages and changes payroll status only for permanent employees, and a new or changed salary
record (the employee-salary API that Salary Setup and the employee record's pay screens use) is refused for anyone else, so a direct
API call cannot get round it. Probation is not an employment type (it is employment_status), so a permanent employee on probation
is included. Part-Time, Contract, Intern, Temporary, Consultant and Freelancer are employment types of their own and are not.

Nothing that exists changes: salary records non-permanent employees already hold stay as they are (and still show in their
salary history), payroll runs keep their own eligibility rules, and nobody's employment type is altered.
"""
from __future__ import annotations

from apps.accounts.models import User

SALARY_SETUP_EMPLOYMENT_TYPE = User.EMPLOYMENT_TYPE_PERMANENT


def salary_setup_eligible(employees):
    """`employees` narrowed to the ones Salary Setup is for. A queryset filter, so search, counts and pages all follow it."""
    return employees.filter(employee_type=SALARY_SETUP_EMPLOYMENT_TYPE)


def is_salary_setup_eligible(employee) -> bool:
    return employee.employee_type == SALARY_SETUP_EMPLOYMENT_TYPE


def not_eligible_message(employee) -> str:
    employment_type = employee.employee_type or 'not set'
    return f'Salary Setup is available for permanent employees only. This employee\'s employment type is {employment_type}.'
