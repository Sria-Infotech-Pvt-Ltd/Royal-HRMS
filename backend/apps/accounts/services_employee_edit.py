"""
Rules of the "Edit full record" form that do not belong to one field of the User row: what is fixed once onboarding is complete,
the terms and work setup that need checking before they are stored, and which profile fields an edit changed (for the audit).

Used by EmployeeDetailView (views/employees_detail.py), which saves everything of one request in a single transaction.
"""
from __future__ import annotations

import logging
from functools import partial

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.accounts.employment_types import normalize_employment_type
from apps.accounts.models import EmployeeProfile, User
from apps.accounts.services_employment_defaults import clean_notice, clean_probation
from core.access import employee_in_scope, users_with_permission
from core.masking import mask_last_four
from core.permissions import has_perm

logger = logging.getLogger(__name__)

BANK_FIELDS = frozenset({'account_number', 'ifsc_code', 'bank_name', 'bank_branch_name', 'account_holder_name', 'account_type'})
ACCOUNT_FIELDS = frozenset({'account_number', 'ifsc_code'})   # where the salary goes
WEEKLY_OFF_PERMISSION = 'attendance.create'   # the permission the Weekly Off Assignment screen requires
_LOCKED_MESSAGES = {
    'employee_id': 'The Employee ID is permanent once onboarding is complete and cannot be changed.',
    'date_of_joining': 'The date of joining is fixed once onboarding is complete and cannot be changed.',
    'employee_type': 'The employment type changes only through Perform an action > Employment type change, with a reason and an effective date.',
    'branch': 'The Company Code changes only through Perform an action > Org assignment, with a reason and an effective date.',
    'work_location': 'The work location changes only through Perform an action > Org assignment, with a reason and an effective date.',
}
_NEVER_CLEARED = ('employee_id', 'branch', 'work_location')   # an empty value sent for the others means "not chosen"


def locked_field_refusal(employee: User, data: dict) -> tuple[str, str] | None:
    """(field, message) when the request changes a fixed field of somebody whose onboarding is complete, for everyone including
    superusers. The same value sent back is not a change; an empty one on record may still be filled in."""
    if employee.onboarding_status != User.ONBOARDING_COMPLETE:
        return None
    for field, message in _LOCKED_MESSAGES.items():
        current = str(getattr(employee, field) or '')
        sent = str(data.get(field) or '').strip()
        if field == 'employee_type':
            # "Full Time" on record or sent back is the same type as Permanent.
            sent, current = normalize_employment_type(sent) or sent, normalize_employment_type(current) or current
        if field in data and current and sent != current and (sent or field in _NEVER_CLEARED):
            return field, message
    return None


# Who decides about a person's requests, and the notice they owe, is set by somebody else (views/approver_assignments refuses the same).
_NOT_ON_OWN_RECORD = {
    'dotted_line_manager': 'dotted-line manager', 'hr': 'HR partner', 'reporting_approver': 'reporting approver', 'notice_period_days': 'notice period',
}


def own_record_refusal(actor: User, employee: User, changes: dict) -> str:
    """Why this edit is refused because it is the actor's own record ('' when it is not)."""
    changed = [label for field, label in _NOT_ON_OWN_RECORD.items() if field in changes]
    if actor.pk != employee.pk or not changed:
        return ''
    return f'You cannot change your own {changed[0]}. Ask another authorised person.'


def apply_employment_terms(employee: User, data: dict, changes: dict, update_fields: list) -> tuple[str, str] | None:
    """Set probation, notice period and attendance scheme from the request. Returns (field, message) for a value that is not valid."""
    for field, clean in (('probation_period_months', clean_probation), ('notice_period_days', clean_notice)):
        if field in data:
            value, problem = clean(data[field])
            if problem:
                return field, problem
            _set(employee, field, value, changes, update_fields)
    if data.get('attendance_scheme'):
        if data['attendance_scheme'] not in dict(User.ATTENDANCE_SCHEME_CHOICES):
            return 'attendance_scheme', 'Select a valid attendance scheme.'
        _set(employee, 'attendance_scheme', data['attendance_scheme'], changes, update_fields)
    return None


def apply_dotted_line_manager(employee: User, data: dict, changes: dict, update_fields: list) -> tuple[str, str] | None:
    """Set the dotted-line manager from the request. Returns (field, message) for a choice that cannot be saved, and for a reporting
    manager chosen by hand: that one follows the organisation chart."""
    from apps.accounts.audit_descriptions import person_change
    from apps.accounts.services_approver_assignment import AssignmentError, validate_assignments
    from apps.accounts.services_manager_line import dotted_line_manager, set_dotted_line_manager

    sent = {key: data[key] for key in ('dotted_line_manager_id', 'reporting_manager_id') if key in data}
    try:
        chosen = validate_assignments(employee, sent)
    except AssignmentError as exc:
        return exc.field, exc.message
    before = dotted_line_manager(employee)
    if 'dotted_line_manager_id' in chosen and chosen['dotted_line_manager_id'] != before:
        changes['dotted_line_manager'] = person_change(before, chosen['dotted_line_manager_id'])
        update_fields += set_dotted_line_manager(employee, chosen['dotted_line_manager_id'])
    return None


def _set(employee: User, field: str, value, changes: dict, update_fields: list) -> None:
    before = getattr(employee, field)
    if before != value:
        changes[field] = {'from': before, 'to': value}
    setattr(employee, field, value)
    update_fields.append(field)


def current_weekly_off(employee: User):
    """The weekly-off assignment in force today, or the next one when none has started yet (a hire who joins later)."""
    rows = employee.weekly_off_assignments.select_related('policy').order_by('effective_from')
    today = timezone.localdate()
    covering = [row for row in rows if row.effective_to is None or row.effective_to >= today]
    return covering[0] if covering else None


def apply_weekly_off(actor: User, employee: User, data: dict, changes: dict) -> tuple[str, str] | None:
    """Give the employee another weekly-off pattern from today. Past days keep the pattern they were worked under."""
    from apps.attendance.models import WeeklyDayPolicy
    from apps.attendance.services_hr import assign_weekly_off

    chosen = str(data.get('weekly_off_policy') or '')
    held = current_weekly_off(employee)
    if not chosen or (held is not None and str(held.policy_id) == chosen):
        return None
    if not has_perm(actor, WEEKLY_OFF_PERMISSION):
        return 'weekly_off_policy', 'You do not have permission to change the weekly-off pattern.'
    try:
        policy = WeeklyDayPolicy.objects.filter(pk=chosen, is_active=True).first()
    except (ValidationError, ValueError):
        policy = None
    if policy is None:
        return 'weekly_off_policy', 'Select a valid, active weekly-off pattern.'
    today = timezone.localdate()
    starts = max(today, employee.date_of_joining) if employee.date_of_joining else today
    assign_weekly_off(employee.employee_id, policy, starts, actor=actor)
    changes['weekly_off_policy'] = {'from': held.policy.name if held else '', 'to': policy.name}
    return None


def work_setup(actor: User, employee: User) -> dict:
    """The work-setup values the edit form shows and sends back, and whether this person may change the weekly-off pattern."""
    held = current_weekly_off(employee)
    return {
        'attendance_scheme': employee.attendance_scheme,
        'weekly_off_policy': str(held.policy_id) if held else '',
        'weekly_off_policy_name': held.policy.name if held else '',
        'can_change_weekly_off': has_perm(actor, WEEKLY_OFF_PERMISSION),
    }


def statutory_values(employee: User) -> dict:
    """Passport issue details, shown only on the edit form (the passport number itself is never returned)."""
    profile = EmployeeProfile.objects.filter(user=employee).first()
    return {
        'passport_issue_date': str(profile.passport_issue_date) if profile and profile.passport_issue_date else '',
        'passport_place_of_issue': profile.passport_place_of_issue if profile else '',
        'passport_country_of_issue': profile.passport_country_of_issue if profile else '',
    }


def pending_bank(employee: User) -> dict | None:
    """The bank details an employee asked for and HR has not decided yet, with the numbers hidden: whoever decides has to see what they
    approve. The full numbers come from the audited reveal, like the ones in use."""
    profile = EmployeeProfile.objects.filter(user=employee, bank_change_status=EmployeeProfile.BANK_CHANGE_PENDING).first()
    if profile is None:
        return None
    return {
        'requested_at': profile.bank_change_requested_at.isoformat() if profile.bank_change_requested_at else '',
        'account_number_masked': mask_last_four(profile.pending_account_number),
        'ifsc_code_masked': mask_last_four(profile.pending_ifsc_code),
        'bank_name': profile.pending_bank_name, 'bank_branch_name': profile.pending_bank_branch_name,
        'account_holder_name': profile.pending_account_holder_name, 'account_type': profile.pending_account_type,
    }


def waiting_bank_refusal(profile: EmployeeProfile, values: dict) -> str:
    """Why `values` may not be stored on the record directly ('' when they may): a bank change the employee asked for is decided first,
    because approving it later would overwrite the details stored now."""
    from apps.hrms.services_profile_change import BANK_CHANGE_PENDING_MESSAGE

    is_changed = any((getattr(profile, field) or '') != (values[field] or '') for field in BANK_FIELDS & values.keys())
    is_waiting = profile.bank_change_status == EmployeeProfile.BANK_CHANGE_PENDING
    return BANK_CHANGE_PENDING_MESSAGE if is_changed and is_waiting else ''


def tell_hr_about_own_account(employee: User) -> None:
    """Nobody approves an account that people put on their own record, so HR hears about it before the next payroll. EmployeeProfile.save
    calls this: when the notice cannot be stored, a transaction around the save takes the account back too."""
    from apps.notifications.models import Notification
    from apps.notifications.signals import _push_live

    others = User.objects.filter(is_active=True, login_disabled=False).exclude(pk=employee.pk)
    told = list(others.filter(pk=employee.hr_id)) if employee.hr_id else []
    if not told:
        told = [reader for reader in others.filter(users_with_permission('employees.edit')).distinct() if employee_in_scope(reader, employee)]
    if not told:
        told = list(others.filter(is_superuser=True))
    if not told:
        logger.error('Nobody could be told about the changed salary account of employee %s', employee.pk)
    for reader in told:
        notice = Notification.objects.create(
            user=reader, title='Bank details changed by the employee', notification_type='security_alert', module='employees', created_by=employee,
            message=f'{employee.full_name or employee.employee_id} changed their salary bank account. Check it before the next payroll.',
        )
        transaction.on_commit(partial(_push_live, notice))


def snapshot(profile: EmployeeProfile, fields) -> dict:
    return {field: getattr(profile, field, None) for field in fields}


def changed_fields(before: dict, profile: EmployeeProfile) -> list[str]:
    """Names of the profile fields that differ from `before`. Names only: the values are personal data and stay out of the audit."""
    return sorted(field for field, value in before.items() if getattr(profile, field, None) != value)
