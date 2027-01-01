"""
The notice an employee has to give: 30 days while on probation, 60 days once confirmed.

The two company numbers are set by an administrator (EmploymentTermsSettings); settings.py holds the starting values. "Confirmed" is
User.employment_status, so the shorter notice lasts until HR confirms the employee, not merely until the probation date has passed.
User.notice_period_days is a number agreed with one employee: it replaces the company's number after confirmation. During probation
the company's probation notice always applies.
"""
from __future__ import annotations

from dataclasses import dataclass

from django.conf import settings

from apps.accounts.models import AuditLog, EmploymentTermsSettings, User
from core.optional_tables import has_table

MAX_NOTICE_DAYS = 365
_FIELDS = {'probation_notice_days': 'Notice during probation', 'confirmed_notice_days': 'Notice after confirmation'}


@dataclass(frozen=True)
class NoticeRule:
    probation_days: int
    confirmed_days: int


def company_rule() -> NoticeRule:
    saved = EmploymentTermsSettings.objects.first() if has_table(EmploymentTermsSettings) else None
    if saved is None:
        return NoticeRule(settings.PROBATION_NOTICE_PERIOD_DAYS, settings.DEFAULT_NOTICE_PERIOD_DAYS)
    return NoticeRule(saved.probation_notice_days, saved.confirmed_notice_days)


def is_on_probation(employee: User) -> bool:
    return employee.employment_status != User.EMPLOYMENT_STATUS_CONFIRMED


def days_after_confirmation(employee: User, rule: NoticeRule) -> int:
    return rule.confirmed_days if employee.notice_period_days is None else employee.notice_period_days


def notice_days(employee: User, rule: NoticeRule | None = None) -> int:
    """The notice this employee has to give today."""
    rule = rule or company_rule()
    return rule.probation_days if is_on_probation(employee) else days_after_confirmation(employee, rule)


def notice_summary(employee: User) -> dict:
    """What the employee's record and the resignation form show."""
    rule = company_rule()
    return {
        'current_days': notice_days(employee, rule),
        'during_probation_days': rule.probation_days,
        'after_confirmation_days': days_after_confirmation(employee, rule),
        'is_on_probation': is_on_probation(employee),
    }


def rule_problems(data: dict) -> dict[str, str]:
    """{field: message} for the company numbers in `data` that cannot be saved."""
    problems = {}
    for field, label in _FIELDS.items():
        raw = str(data.get(field, '')).strip()
        if not raw.isascii() or not raw.isdigit() or int(raw) > MAX_NOTICE_DAYS:
            problems[field] = f'{label} must be a whole number of days from 0 to {MAX_NOTICE_DAYS}.'
    return problems


def save_company_rule(actor: User, data: dict, ip_address: str | None) -> NoticeRule:
    """Store the two company numbers. Expects valid ones: call rule_problems() first. Employees with their own agreed number keep it."""
    before = company_rule()
    after = NoticeRule(int(data['probation_notice_days']), int(data['confirmed_notice_days']))
    if after == before:
        return after
    EmploymentTermsSettings.objects.update_or_create(is_singleton=True, defaults={
        'probation_notice_days': after.probation_days, 'confirmed_notice_days': after.confirmed_days, 'updated_by': actor,
    })
    AuditLog.objects.create(
        user=actor, action='notice_rule_updated', module='settings', object_id='notice_rule', branch=actor.branch or '', ip_address=ip_address,
        changes={
            'probation_notice_days': {'from': before.probation_days, 'to': after.probation_days},
            'confirmed_notice_days': {'from': before.confirmed_days, 'to': after.confirmed_days},
        },
    )
    return after
