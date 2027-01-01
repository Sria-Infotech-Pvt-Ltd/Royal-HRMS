"""Payroll readiness: the ONE definition of "an employee is ready for payroll", used by Salary Setup, the Payroll
dashboard and the HR dashboard, so their numbers can never disagree.

An active employee is PAYROLL READY only when ALL of these hold:

  1. SALARY RECORD  - an EmployeeSalaryConfig in force today (services_salary_timeline) with annual_ctc > 0.
                      (A record that exists but starts in the future is "scheduled": it counts as configured, it is not
                      missing, but the employee is not payroll ready until it takes effect.)
  2. SALARY STRUCTURE - one resolves: the record's own structure, else the Company Code's structure, else the company
                      default structure (all of them active), AND it has at least one component in effect today. A
                      structure whose components all start later gives an empty payslip, so payroll skips the employee.
  3. BANK DETAILS   - account number AND IFSC code on the employee profile.

An employee HR marked INACTIVE for payroll (Salary Setup) is none of ready, missing or blocked: payroll leaves them out.

The salary record is the same record the hire wizard creates ("Set at hire") and the Basic pay dialog edits; nothing
else decides whether someone has a salary.
"""
from __future__ import annotations

import datetime
from dataclasses import dataclass, field
from typing import NamedTuple

from django.contrib.auth import get_user_model
from django.db.models import Q
from django.utils import timezone

from apps.accounts.services_headcount import current_workforce
from apps.payroll.models import BranchPayrollConfig, SalaryStructure
from apps.payroll.services_payroll_status import payroll_inactive_employee_ids
from apps.payroll.services_salary_structure import effective_components
from apps.payroll.services_salary_timeline import (
    record_in_force, salary_starts_after, timeline_records, timelines,
)

User = get_user_model()

PAYROLL_READY_REQUIREMENTS = (
    'An active salary record with annual CTC above 0, effective today or earlier',
    "A salary structure that resolves (the record's own, the Company Code's, or the company default) with components in effect today",
    'Bank account number and IFSC code on the employee profile',
)

BLOCKER_NO_SALARY = 'No salary record'
BLOCKER_NOT_EFFECTIVE = 'Salary record starts in the future'
BLOCKER_NO_STRUCTURE = 'No salary structure applies'
BLOCKER_STRUCTURE_NOT_IN_EFFECT = 'Salary structure has no components in effect yet'
BLOCKER_NO_BANK = 'Bank account number or IFSC code missing'
BLOCKER_PAYROLL_INACTIVE = 'Inactive for payroll'


def payroll_employees():
    """Employees payroll can apply to now: active, account not disabled, with an employee code."""
    return current_workforce()


@dataclass
class ReadinessSnapshot:
    """Who is what, for one set of employees, as of one date. All sets hold employee primary keys."""
    employee_ids: set = field(default_factory=set)
    current_ids: set = field(default_factory=set)       # an active, already-effective salary record
    scheduled_ids: set = field(default_factory=set)     # an active salary record that starts in the future
    structure_resolved_ids: set = field(default_factory=set)   # a structure applies to them
    structure_ok_ids: set = field(default_factory=set)         # ... and it has components in effect
    bank_ok_ids: set = field(default_factory=set)
    inactive_ids: set = field(default_factory=set)      # marked inactive for payroll in Salary Setup

    @property
    def active_ids(self) -> set:
        return self.employee_ids - self.inactive_ids

    @property
    def configured_ids(self) -> set:
        return self.current_ids | self.scheduled_ids

    @property
    def missing_ids(self) -> set:
        return self.active_ids - self.configured_ids

    @property
    def ready_ids(self) -> set:
        return self.active_ids & self.current_ids & self.structure_ok_ids & self.bank_ok_ids

    def blockers_for(self, employee_pk) -> list[str]:
        if employee_pk in self.inactive_ids:
            return [BLOCKER_PAYROLL_INACTIVE]
        blockers = []
        if employee_pk in self.scheduled_ids:
            blockers.append(BLOCKER_NOT_EFFECTIVE)
        elif employee_pk not in self.current_ids:
            blockers.append(BLOCKER_NO_SALARY)
        if employee_pk not in self.structure_resolved_ids:
            blockers.append(BLOCKER_NO_STRUCTURE)
        elif employee_pk not in self.structure_ok_ids:
            blockers.append(BLOCKER_STRUCTURE_NOT_IN_EFFECT)
        if employee_pk not in self.bank_ok_ids:
            blockers.append(BLOCKER_NO_BANK)
        return blockers

    def summary(self) -> dict:
        active = self.active_ids
        ready = len(self.ready_ids)
        return {
            'total': len(self.employee_ids),
            'configured': len(self.configured_ids),
            'scheduled': len(self.scheduled_ids),
            'missing': len(self.missing_ids),
            'payroll_ready': ready,
            'payroll_inactive': len(self.inactive_ids),
            'blocked': len(active) - ready,
            # An employee can appear under more than one reason.
            'blocked_by': {
                'no_salary_record': len(active - self.current_ids),
                'no_salary_structure': len(active - self.structure_ok_ids),
                'no_bank_details': len(active - self.bank_ok_ids),
            },
        }


def payroll_readiness(employees, today: datetime.date | None = None) -> ReadinessSnapshot:
    """The readiness of `employees` (a queryset of Users) as of `today`."""
    today = today or timezone.localdate()
    employee_ids = set(employees.values_list('pk', flat=True))

    current_ids = set(ctc_in_force(employee_ids, today))
    scheduled_ids = set(
        _salary_records(employee_ids).filter(effective_from__gt=today).values_list('employee_id', flat=True)
    ) - current_ids

    bank_ok_ids = set(
        employees.exclude(Q(profile__account_number__isnull=True) | Q(profile__account_number=''))
        .exclude(profile__ifsc_code='').exclude(profile__ifsc_code__isnull=True)
        .values_list('pk', flat=True)
    )

    inactive_ids = set(
        employees.filter(pk__in=payroll_inactive_employee_ids()).values_list('pk', flat=True)
    )
    structure_resolved_ids, structure_ok_ids = _structure_ids(employees, employee_ids, today)

    return ReadinessSnapshot(
        employee_ids=employee_ids, current_ids=current_ids, scheduled_ids=scheduled_ids,
        structure_resolved_ids=structure_resolved_ids, structure_ok_ids=structure_ok_ids,
        bank_ok_ids=bank_ok_ids, inactive_ids=inactive_ids,
    )


def _salary_records(employee_ids):
    """Rule 1's records: with an annual CTC above zero, and not replaced by another one (services_salary_timeline)."""
    return timeline_records(employee_ids).filter(annual_ctc__gt=0)


def ctc_in_force(employee_ids, as_of: datetime.date) -> dict:
    """Annual CTC by employee pk, for everyone whose salary record (rule 1) is in force on `as_of`. Nobody else has a
    CTC to calculate pay from."""
    ctc_by_employee = {}
    records = _salary_records(employee_ids).filter(effective_from__lte=as_of).order_by('employee_id', '-effective_from')
    for employee_id, annual_ctc in records.values_list('employee_id', 'annual_ctc'):
        ctc_by_employee.setdefault(employee_id, annual_ctc)   # the latest record in force wins, as in the payroll engine
    return ctc_by_employee


class CtcSplit(NamedTuple):
    with_ctc: list        # a CTC in force: the only people a payroll run calculates (rows get 'annual_ctc', a string)
    starts_later: list    # their first salary starts after the date: nothing to pay yet (rows get 'salary_starts_on')
    without_ctc: list     # no salary at all: HR must set one


def split_by_ctc(employee_rows: list[dict], as_of: datetime.date) -> CtcSplit:
    """Splits `employee_rows` (dicts with an 'id') by the salary each has on `as_of`, the last day of a payroll month."""
    employee_ids = [row['id'] for row in employee_rows]
    ctc_by_employee = ctc_in_force(employee_ids, as_of)
    starts_by_employee = salary_starts_after([pk for pk in employee_ids if pk not in ctc_by_employee], as_of)
    split = CtcSplit([], [], [])
    for row in employee_rows:
        if row['id'] in ctc_by_employee:
            split.with_ctc.append({**row, 'annual_ctc': str(ctc_by_employee[row['id']])})
        elif row['id'] in starts_by_employee:
            split.starts_later.append({**row, 'salary_starts_on': starts_by_employee[row['id']].isoformat()})
        else:
            split.without_ctc.append(row)
    return split


def _structure_ids(employees, employee_ids: set, as_of: datetime.date) -> tuple[set, set]:
    """Rule 2, per employee: (whose structure resolves, whose structure also has a component in effect on `as_of`).
    The structure is the salary record's own, else the Company Code's, else the company default (each only if active)."""
    own = {}
    for employee_id, records in timelines(employee_ids).items():
        # The record in force, or the first one still to come for someone whose salary has not started.
        record = record_in_force(records, as_of) or records[0]
        if record.salary_structure is not None and record.salary_structure.is_active:
            own[employee_id] = record.salary_structure_id
    by_branch = dict(
        BranchPayrollConfig.objects.filter(salary_structure__is_active=True)
        .values_list('branch__branch_name', 'salary_structure_id')
    )
    default_id = SalaryStructure.objects.filter(is_default=True, is_active=True).values_list('pk', flat=True).first()
    branch_of = dict(employees.values_list('pk', 'branch'))
    structure_of = {pk: own.get(pk) or by_branch.get(branch_of.get(pk)) or default_id for pk in employee_ids}
    structure_of = {pk: structure_id for pk, structure_id in structure_of.items() if structure_id}
    in_effect = {
        structure.pk for structure in SalaryStructure.objects.filter(pk__in=set(structure_of.values()))
        if effective_components(structure, as_of)
    }
    return set(structure_of), {pk for pk, structure_id in structure_of.items() if structure_id in in_effect}
