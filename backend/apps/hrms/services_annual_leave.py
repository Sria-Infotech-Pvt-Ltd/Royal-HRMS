"""The yearly leave credit for one employee: used by the 1 January job for everybody (hrms.tasks.reset_annual_leave_balances) and when a
disabled account that slept through that job is enabled again."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from apps.hrms.models import ACCRUAL_MONTHLY, CARRY_FORWARD_MANUAL, CARRY_FORWARD_UNLIMITED, LeaveBalance, LeavePolicy

ZERO = Decimal('0')


@dataclass
class AnnualCredit:
    created: int = 0
    skipped: int = 0   # a balance for the year was already there
    carried: Decimal = ZERO


def annual_policies() -> list[LeavePolicy]:
    """The policies credited once a year. Left out: manual carry-forward (HR runs it), monthly accrual (credited in twelve parts by
    accrue_monthly_leave_balances; doing both would credit twice) and leave granted per case, such as maternity and paternity."""
    return list(
        LeavePolicy.objects.filter(is_active=True)
        .exclude(carry_forward_mode=CARRY_FORWARD_MANUAL)
        .exclude(accrual_frequency=ACCRUAL_MONTHLY)
        .exclude(grant_mode='on_request')
    )


def _months_served(employee, on: date) -> int:
    joined = employee.date_of_joining
    return (on.year - joined.year) * 12 + (on.month - joined.month) if joined else 0


def _policy_applies(employee, policy: LeavePolicy, department: str, months_served: int) -> bool:
    from apps.hrms.services_leave_ledger import employee_matches_policy_gender

    if not employee_matches_policy_gender(employee, policy):
        return False
    if policy.minimum_service_period > 0 and months_served < policy.minimum_service_period:
        return False
    limits = (
        (policy.applicable_branches, employee.branch), (policy.applicable_departments, department),
        (policy.applicable_designations, employee.designation),
    )
    return all(not allowed or (value and value in allowed) for allowed, value in limits)


def _carry_forward(employee, policy: LeavePolicy, on: date) -> tuple[Decimal, date | None]:
    """The unused days of the year before `on` that move over, capped by the policy, and the day they expire."""
    if not policy.can_carry_forward:
        return ZERO, None
    previous = LeaveBalance.objects.filter(employee=employee, leave_type=policy.leave_type, year=on.year - 1).first()
    unused = previous.total_days - previous.used_days if previous else ZERO
    if unused <= 0:
        return ZERO, None
    if policy.carry_forward_type == CARRY_FORWARD_UNLIMITED:
        carried = unused
    else:
        carried = min(unused, Decimal(str(policy.max_carry_forward_days))) if policy.max_carry_forward_days > 0 else ZERO
    has_expiry = carried > 0 and policy.carry_forward_expiry_days > 0
    return carried, on + timedelta(days=policy.carry_forward_expiry_days) if has_expiry else None


def credit_annual_leave(employee, policies: list[LeavePolicy], on: date) -> AnnualCredit:
    """Creates the balances of `on`'s year that `employee` does not have yet. Safe to repeat: an existing balance is never touched."""
    from apps.accounts.services_approval import resolve_employee_department_name

    department, months = resolve_employee_department_name(employee), _months_served(employee, on)
    credit = AnnualCredit()
    for policy in policies:
        if not _policy_applies(employee, policy, department, months):
            continue
        carried, expires_on = _carry_forward(employee, policy, on)
        _, is_created = LeaveBalance.objects.get_or_create(
            employee=employee, leave_type=policy.leave_type, year=on.year,
            defaults={'total_days': policy.annual_days + carried, 'carried_forward': carried, 'carry_forward_expiry_date': expires_on},
        )
        if is_created:
            credit.created += 1
            credit.carried += carried
        else:
            credit.skipped += 1
    return credit


def restore_annual_leave(employee, disabled_on: date, today: date) -> AnnualCredit:
    """For an account enabled again after a 1 January passed: the credit of the current year, exactly as the yearly job would have given
    it. An account disabled and enabled within one year missed nothing."""
    if disabled_on.year >= today.year:
        return AnnualCredit()
    return credit_annual_leave(employee, annual_policies(), date(today.year, 1, 1))
