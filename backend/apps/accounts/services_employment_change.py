"""
Changes of an employee's employment that need a reason and an effective date: the employment type, and the Company Code with the work
location (org assignment). After onboarding these fields change only here, for everybody including a superuser; the edit form and the
Django admin refuse them (services_employee_edit.locked_field_refusal). The position has its own workflow (services_position_change),
and becoming Permanent has its own too (services_confirmation), because it also gives a permanent ID, a salary and letters.

Each change is an EmploymentAction: applied at once when its date has come, otherwise kept as scheduled and applied by the daily job.
"""
from __future__ import annotations

import datetime
from dataclasses import dataclass

from django.db import transaction
from django.utils import timezone

from apps.accounts.employment_types import invalid_employment_type_message, normalize_employment_type
from apps.accounts.models import ActionType, AuditLog, EmployeeCodeSeries, EmploymentAction, User
from apps.accounts.services_actions import ActionConflictError, apply_employment_action
from apps.accounts.services_internship import is_intern
from apps.accounts.services_work_location import follow_branch_change
from apps.platform_core.request_context import get_context
from core.permissions import has_perm

MAX_BACKDATE_DAYS = 90
MAX_AHEAD_DAYS = 365
_MAX_LOCATION_LENGTH = 150
_MAX_NOTE_LENGTH = 300
HANDLER = 'set_employment_details'


@dataclass(frozen=True)
class ChangeKind:
    code: str
    label: str
    fields: tuple[str, ...]
    permissions: tuple[str, ...]
    reasons: dict[str, str]


KINDS = {
    'employment_type': ChangeKind(
        'EMPLOYMENT_TYPE_CHANGE', 'Employment type change', ('employee_type',), ('employees.edit', 'employees.confirm'),
        {'contract_change': 'New or changed contract', 'role_change': 'Role change', 'employee_request': 'Employee request',
         'correction': 'Correction of a wrong entry', 'other': 'Other'},
    ),
    'org_assignment': ChangeKind(
        'ORG_ASSIGNMENT_CHANGE', 'Org assignment', ('branch', 'work_location'), ('employees.edit',),
        {'team_restructuring': 'Team restructuring', 'manager_change': 'Manager change', 'location_transfer': 'Location transfer',
         'department_change': 'Department change', 'other': 'Other'},
    ),
}
_KIND_BY_CODE = {kind.code: kind for kind in KINDS.values()}
FIELD_LABELS = {'employee_type': 'Employment type', 'branch': 'Company Code', 'work_location': 'Work location'}


class ChangeRefused(Exception):
    """The change cannot be made; the message is safe to show. `field` is the request key it belongs to ('' for the whole request)."""

    def __init__(self, message: str, field: str = '', http_status: int = 400):
        super().__init__(message)
        self.message, self.field, self.http_status = message, field, http_status


def access_refusal(actor: User, employee: User, kind: ChangeKind) -> str | None:
    """Why `actor` may not make this change. That the employee is in their scope is checked by the view."""
    if not all(has_perm(actor, codename) for codename in kind.permissions):
        return 'You do not have permission to perform this action.'
    if actor.pk == employee.pk:
        return 'You cannot change your own employment. Ask another authorised person.'
    return None


# ── What is asked for ──────────────────────────────────────────────────────────

def _new_type(employee: User, raw) -> str:
    chosen = normalize_employment_type(raw)
    if not chosen:
        raise ChangeRefused(invalid_employment_type_message(), 'employee_type')
    if is_intern(employee) and employee.internship_period_months and not employee.internship_outcome:
        raise ChangeRefused('This internship is still open. Convert or end it on the employee\'s record first.', 'employee_type')
    if chosen == User.EMPLOYMENT_TYPE_PERMANENT and chosen != employee.employee_type:
        series = EmployeeCodeSeries.objects.filter(employment_type=chosen).first()
        if series is not None and not series.contains(employee.employee_id):
            raise ChangeRefused(
                'To make this employee permanent, use Confirmation > Probation completed: it also gives the permanent ID, the salary and '
                'the letters.', 'employee_type')
    return chosen


def _new_branch(raw) -> str:
    from apps.branch.models import Branch

    branch = Branch.objects.filter(branch_name__iexact=str(raw or '').strip()).only('branch_name').first()
    if branch is None:
        raise ChangeRefused('Select a valid Company Code.', 'branch')
    return branch.branch_name


def _new_location(raw) -> str:
    location = ' '.join(str(raw or '').split())
    if not location or len(location) > _MAX_LOCATION_LENGTH:
        raise ChangeRefused(f'Enter a work location of up to {_MAX_LOCATION_LENGTH} characters.', 'work_location')
    return location


def _values(employee: User, kind: ChangeKind, data: dict) -> dict[str, str]:
    """The fields that really change, as they will be stored."""
    clean = {'employee_type': lambda raw: _new_type(employee, raw), 'branch': _new_branch, 'work_location': _new_location}
    wanted = {field: clean[field](data[field]) for field in kind.fields if str(data.get(field) or '').strip()}
    changed = {field: value for field, value in wanted.items() if value != getattr(employee, field)}
    if not wanted:
        raise ChangeRefused(f'Choose the new {" or ".join(FIELD_LABELS[field].lower() for field in kind.fields)}.', kind.fields[0])
    if not changed:
        raise ChangeRefused('Nothing would change: the employee already has these values.', kind.fields[0])
    return changed


def _effective_date(employee: User, raw) -> datetime.date:
    try:
        day = datetime.date.fromisoformat(str(raw or '').strip())
    except ValueError:
        raise ChangeRefused('Enter the effective date.', 'effective_date') from None
    today = timezone.localdate()
    if employee.date_of_joining and day < employee.date_of_joining:
        raise ChangeRefused('The effective date cannot be before the date of joining.', 'effective_date')
    if day < today - datetime.timedelta(days=MAX_BACKDATE_DAYS):
        raise ChangeRefused(f'The effective date cannot be more than {MAX_BACKDATE_DAYS} days ago.', 'effective_date')
    if day > today + datetime.timedelta(days=MAX_AHEAD_DAYS):
        raise ChangeRefused(f'The effective date cannot be more than {MAX_AHEAD_DAYS} days ahead.', 'effective_date')
    return day


def _reason(kind: ChangeKind, data: dict) -> tuple[str, str]:
    reason, note = str(data.get('reason') or '').strip(), ' '.join(str(data.get('reason_note') or '').split())
    if reason not in kind.reasons:
        raise ChangeRefused('Select a reason.', 'reason')
    if len(note) > _MAX_NOTE_LENGTH:
        raise ChangeRefused(f'The note may have up to {_MAX_NOTE_LENGTH} characters.', 'reason_note')
    if reason == 'other' and not note and 'employee_type' in kind.fields:
        raise ChangeRefused('Describe the reason.', 'reason_note')
    return reason, note


# ── Making the change ──────────────────────────────────────────────────────────

def _action_type(kind: ChangeKind) -> ActionType:
    return ActionType.objects.get_or_create(code=kind.code, defaults={
        'name': kind.label, 'category': 'movement', 'effects': [{'handler': HANDLER}], 'is_system': True,
        'max_backdate_days': MAX_BACKDATE_DAYS,
    })[0]


def make_change(actor: User, employee: User, kind_key: str, data: dict) -> EmploymentAction:
    """Check and store one change. It is in effect when the returned action has the status applied, otherwise it is scheduled."""
    kind = KINDS.get(kind_key)
    if kind is None:
        raise ChangeRefused('Select a valid change.', 'change')
    refusal = access_refusal(actor, employee, kind)
    if refusal:
        raise ChangeRefused(refusal, http_status=403)
    if not employee.is_active:
        raise ChangeRefused('This employee has left, so their employment can no longer be changed.', http_status=409)
    reason, note = _reason(kind, data)
    day = _effective_date(employee, data.get('effective_date'))
    values = _values(employee, kind, data)
    with transaction.atomic():
        User.objects.select_for_update().get(pk=employee.pk)   # two people saving at once: the second one sees the first one's change
        if _open_changes(employee).filter(action_type__code=kind.code).exists():
            raise ChangeRefused(f'A scheduled {kind.label.lower()} is already waiting for this employee. Cancel it first.', http_status=409)
        action = EmploymentAction.objects.create(
            employee=employee, action_type=_action_type(kind), reason=reason, effective_date=day, created_by=actor, applied_by=actor,
            payload={'values': values, 'before': {field: getattr(employee, field) for field in values}, 'note': note},
            status=EmploymentAction.STATUS_SCHEDULED,
        )
        if day <= timezone.localdate():
            try:
                action = apply_employment_action(action)
            except ActionConflictError as exc:
                raise ChangeRefused(str(exc), http_status=409) from None
        else:
            _audit(action, 'employment_change_scheduled', actor)
    return action


def put_into_effect(action: EmploymentAction) -> dict:
    """The effect of such an action (services_actions.EFFECT_HANDLERS): stores the new values and returns the ones they replaced."""
    employee = User.objects.select_for_update().get(pk=action.employee_id)
    values, expected = dict(action.payload['values']), action.payload['before']
    if not employee.is_active:
        raise ActionConflictError('The employee has left.')
    if any(getattr(employee, field) != held for field, held in expected.items()):
        raise ActionConflictError('The employee\'s record was changed after this change was scheduled.')
    if 'branch' in values and 'work_location' not in values:
        values['work_location'] = follow_branch_change(employee.work_location, employee.branch, values['branch'])
    before = {field: getattr(employee, field) for field in values}
    for field, value in values.items():
        setattr(employee, field, value)
    update_fields = [*values, 'updated_at']
    if 'branch' in values:
        from apps.branch.models import Branch
        # Headcount, devices and the holiday calendar read the link; the signal fills it only when it is empty.
        employee.branch_fk = Branch.objects.filter(branch_name__iexact=values['branch']).first()
        update_fields.append('branch_fk')
    employee.save(update_fields=update_fields)
    changed = {field: {'from': before[field], 'to': values[field]} for field in values if before[field] != values[field]}
    _audit(action, 'employment_change_applied', action.applied_by, changed)
    return {HANDLER: before}


# ── Scheduled changes ──────────────────────────────────────────────────────────

def _open_changes(employee: User):
    return EmploymentAction.objects.filter(
        employee=employee, status=EmploymentAction.STATUS_SCHEDULED, action_type__code__in=_KIND_BY_CODE).select_related('action_type')


def cancel_change(actor: User, employee: User, action_id) -> EmploymentAction:
    """Call off a change that has not taken effect yet."""
    with transaction.atomic():
        action = _open_changes(employee).select_for_update(of=('self',)).filter(pk=action_id).first()
        if action is None:
            raise ChangeRefused('This change is no longer waiting, so it cannot be cancelled.', http_status=409)
        refusal = access_refusal(actor, employee, _KIND_BY_CODE[action.action_type.code])
        if refusal:
            raise ChangeRefused(refusal, http_status=403)
        _close(action, 'employment_change_cancelled', actor)
    return action


def close_if_impossible(action: EmploymentAction, problem: Exception) -> bool:
    """For the daily job: a scheduled change that no longer fits the record is closed and audited, not tried again every night."""
    if action.action_type.code not in _KIND_BY_CODE or not isinstance(problem, ActionConflictError):
        return False
    _close(action, 'employment_change_not_applied', None, str(problem))
    return True


def _close(action: EmploymentAction, event: str, actor: User | None, problem: str = '') -> None:
    action.status = EmploymentAction.STATUS_CANCELLED
    action.save(update_fields=['status', 'updated_at'])
    _audit(action, event, actor, problem=problem)


def _audit(action: EmploymentAction, event: str, actor: User | None, changed: dict | None = None, problem: str = '') -> None:
    values, before = action.payload['values'], action.payload['before']
    AuditLog.objects.create(
        user=actor, action=event, module='employees', object_id=str(action.employee_id), branch=action.employee.branch or '',
        ip_address=get_context().ip_address,   # none for the daily job
        changes={
            'employee_id': action.employee.employee_id, 'change': action.action_type.name,
            **(changed or {field: {'from': before[field], 'to': values[field]} for field in values}),
            'effective_date': action.effective_date.isoformat(), 'reason': action.reason, 'note': action.payload.get('note', ''),
            **({'problem': problem} if problem else {}),
        },
    )


# ── Action History ─────────────────────────────────────────────────────────────

def _history_row(action: EmploymentAction) -> dict:
    kind = _KIND_BY_CODE[action.action_type.code]
    values, before = action.payload['values'], action.payload['before']
    parts = [f'{before[field] or "—"} → {values[field] or "—"}' for field in kind.fields if field in values]
    return {
        'action_type': kind.label, 'reason_display': f'{", ".join(parts)} ({kind.reasons.get(action.reason, action.reason)})',
        'position_title': '', 'org_unit_name': '', 'status_display': '', 'effective_from': action.effective_date.isoformat(),
    }


def applied_rows(employee: User) -> list[dict]:
    done = EmploymentAction.objects.filter(
        employee=employee, status=EmploymentAction.STATUS_APPLIED, action_type__code__in=_KIND_BY_CODE).select_related('action_type')
    return [_history_row(action) for action in done]


def scheduled_rows(viewer: User, employee: User) -> list[dict]:
    """Changes that take effect later. They are listed after the current record and may still be cancelled."""
    return [{
        **_history_row(action), 'status_display': 'Scheduled', 'is_current': False, 'effective_to': '9999-12-31', 'scheduled_change_id': str(action.pk),
        'can_cancel': access_refusal(viewer, employee, _KIND_BY_CODE[action.action_type.code]) is None,
    } for action in _open_changes(employee).order_by('effective_date')]
