"""HR side of "requirements before marking attendance": the settings page, the who-is-missing-what report, waivers and the list
of refused punches. The rules (modes, gate) are in services_requirements.py.

Writes (settings, waivers, revokes) are company-wide and need settings.edit: they are NOT branch-scoped on purpose, so do not
add a scope fallback here. Reads (report, waiver register, blocked attempts) are scoped to the caller's branch / team unless
they hold settings.edit."""
from __future__ import annotations

import datetime

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from apps.attendance.models import AttendanceBlockedAttempt, AttendanceRequirement, AttendanceRequirementWaiver
from apps.attendance.services_requirements import NOT_GATED, ensure_rows, evaluate_many, waived_keys_for
from apps.attendance.services_requirements_registry import NOT_BLOCKABLE, all_requirements, requirement_for

AUDIT_MODULE = 'attendance'
MIN_REASON_LENGTH = 3
MAX_REASON_LENGTH = 300
MIN_BLOCK_NOTICE_DAYS = 3
MAX_WAIVER_DAYS = 180
MAX_DEADLINE_PAST_DAYS = 365
DEFAULT_REVOKE_REASON = 'Revoked by administrator'


class RequirementError(ValueError):
    """A user-facing validation problem (shown as a 400)."""


def _audit(request, action: str, object_id: str, changes: dict, branch: str = '') -> None:
    from apps.accounts.models import AuditLog
    from core.responses import get_client_ip

    AuditLog.objects.create(
        user=request.user, action=action, module=AUDIT_MODULE, object_id=object_id, changes=changes,
        ip_address=get_client_ip(request), branch=branch or '',
    )


def _clean_reason(reason: str) -> str:
    reason = (reason or '').strip()
    if not MIN_REASON_LENGTH <= len(reason) <= MAX_REASON_LENGTH:
        raise RequirementError(f'Please give a reason of {MIN_REASON_LENGTH} to {MAX_REASON_LENGTH} characters.')
    return reason


def scope_q(actor) -> Q:
    """Everyone for settings.edit holders, otherwise the actor's branch / direct reports."""
    from core.access import employees_in_scope
    from core.permissions import has_perm

    return Q() if has_perm(actor, 'settings.edit') else employees_in_scope(actor)


def scoped_employees(actor):
    """Active people the actor may see, without those who are excluded from Time Management: nothing is required of them."""
    from apps.accounts.services_time_exclusion import time_tracked_q

    return get_user_model().objects.filter(time_tracked_q(), is_active=True, login_disabled=False).filter(scope_q(actor)).distinct()


def _custom_fields(key: str) -> dict:
    """What the settings screen needs to edit a requirement HR created: its statement and who it applies to."""
    from apps.attendance.models import AttendanceCustomRequirement
    from apps.attendance.services_requirements_custom import details

    row = AttendanceCustomRequirement.objects.filter(key=key).first() if key.startswith('custom_') else None
    return {'isCustom': True, 'id': str(row.pk), **details(row)} if row else {'isCustom': False}


def settings_view(actor) -> dict:
    rows = ensure_rows()
    employee_ids = list(scoped_employees(actor).values_list('pk', flat=True))
    answers = evaluate_many(employee_ids, list(rows))
    waived = waived_keys_for(employee_ids, timezone.localdate())
    items = []
    for requirement in all_requirements():
        row = rows[requirement.key]
        result = answers[requirement.key]
        applies = [pk for pk, met in result.items() if met is not None]
        unmet = [pk for pk in applies if result[pk] is False and requirement.key not in waived.get(pk, {})]
        items.append({
            'key': requirement.key, 'label': requirement.label, 'mode': row.mode,
            'blockFrom': row.block_from.isoformat() if row.block_from else None,
            'deadline': row.deadline.isoformat() if row.deadline else None,
            'appliesToCount': len(applies), 'unmetCount': len(unmet),
            **_custom_fields(requirement.key),
        })
    from core.permissions import has_perm

    can_edit = bool(has_perm(actor, 'settings.edit') or has_perm(actor, 'attendance_requirement.manage'))
    can_waive = bool(has_perm(actor, 'settings.edit') or has_perm(actor, 'attendance_requirement.waive'))
    return {'items': items, 'notGated': list(NOT_GATED), 'canEdit': can_edit, 'canWaive': can_waive}


def validate_setting(item: dict, row: AttendanceRequirement, today: datetime.date) -> None:
    mode, block_from, deadline = item['mode'], item.get('blockFrom'), item.get('deadline')
    if mode not in AttendanceRequirement.MODES:
        raise RequirementError(f'Unknown mode "{mode}". Use off, warn or block.')
    if deadline is not None and deadline < today - datetime.timedelta(days=MAX_DEADLINE_PAST_DAYS):
        raise RequirementError('The deadline is too far in the past.')
    if mode != AttendanceRequirement.MODE_BLOCK:
        return
    if item['key'] in NOT_BLOCKABLE:
        raise RequirementError('Location consent cannot be a condition of marking attendance: use Warn for this requirement.')
    if block_from is None:
        raise RequirementError('Choose the date blocking starts, so people get time to finish first.')
    earliest = today + datetime.timedelta(days=MIN_BLOCK_NOTICE_DAYS)
    unchanged = row.mode == AttendanceRequirement.MODE_BLOCK and row.block_from == block_from
    if block_from < earliest and not unchanged:
        raise RequirementError(
            f'Blocking must start at least {MIN_BLOCK_NOTICE_DAYS} days from today ({earliest.isoformat()} or later), '
            'so people get notice before they are stopped.'
        )


def update_settings(request, items: list) -> dict:
    """Save the submitted rows (all-or-nothing) and audit every change. Raises RequirementError on a bad row."""
    today = timezone.localdate()
    keys = [item['key'] for item in items]
    unknown = [key for key in keys if requirement_for(key) is None]
    if unknown:
        raise RequirementError(f'Unknown requirement: {unknown[0]}.')
    if len(set(keys)) != len(keys):
        raise RequirementError('Each requirement may appear only once.')
    with transaction.atomic():
        rows = ensure_rows()
        for item in items:  # validate everything first, so nothing is saved when any row is wrong
            validate_setting(item, rows[item['key']], today)
        for item in items:
            _save_setting(request, rows[item['key']], item)
    return settings_view(request.user)


def _save_setting(request, row: AttendanceRequirement, item: dict) -> None:
    new = {'mode': item['mode'], 'block_from': item.get('blockFrom'), 'deadline': item.get('deadline')}
    old = {'mode': row.mode, 'block_from': row.block_from, 'deadline': row.deadline}
    if new == old:
        return
    for field, value in new.items():
        setattr(row, field, value)
    row.updated_by = request.user
    row.save()
    changed = {field: [str(old[field]) if old[field] else None, str(new[field]) if new[field] else None] for field in new if old[field] != new[field]}
    _audit(request, 'attendance_requirement_changed', str(row.pk), {'key': row.key, **changed})


def report_rows(actor, search: str, key: str) -> list:
    """[(user, missing keys, waived keys, {key: waiver id})] for scoped people missing at least one active requirement."""
    rows = ensure_rows()
    active = [k for k, row in rows.items() if row.mode != AttendanceRequirement.MODE_OFF]
    if key:
        active = [k for k in active if k == key]
    queryset = scoped_employees(actor).order_by('full_name', 'pk')
    if search:
        queryset = queryset.filter(Q(full_name__icontains=search) | Q(employee_id__icontains=search) | Q(email__icontains=search))
    users = list(queryset.only('pk', 'full_name', 'employee_id'))
    ids = [user.pk for user in users]
    answers = evaluate_many(ids, active)
    waived = waived_keys_for(ids, timezone.localdate())
    result = []
    for user in users:
        unmet = [k for k in active if answers[k].get(user.pk) is False]
        if not unmet:
            continue
        excused = waived.get(user.pk, {})
        result.append((user, [k for k in unmet if k not in excused], [k for k in unmet if k in excused], excused))
    return result


def _waiver_audit_body(waiver: AttendanceRequirementWaiver) -> dict:
    return {
        'employee': str(waiver.employee_id), 'key': waiver.key, 'reason': waiver.reason,
        'waived_by': str(waiver.waived_by_id) if waiver.waived_by_id else None,
        'expires_on': waiver.expires_on.isoformat() if waiver.expires_on else None,
    }


def create_waiver(request, employee, key: str, reason: str, expires_on) -> AttendanceRequirementWaiver:
    today = timezone.localdate()
    if employee.pk == request.user.pk:
        raise RequirementError('You cannot waive a requirement for yourself; ask another administrator.')
    if requirement_for(key) is None:
        raise RequirementError(f'Unknown requirement: {key}.')
    reason = _clean_reason(reason)
    if expires_on is None or expires_on < today or expires_on > today + datetime.timedelta(days=MAX_WAIVER_DAYS):
        raise RequirementError(f'Choose an expiry date from today up to {MAX_WAIVER_DAYS} days ahead.')
    try:
        with transaction.atomic():
            for old in AttendanceRequirementWaiver.objects.select_for_update().filter(employee=employee, key=key, revoked_at__isnull=True):
                if old.expires_on is None or old.expires_on >= today:
                    raise RequirementError('This requirement is already waived for this person. Revoke the current waiver first.')
                _revoke_now(request, old, 'Expired; replaced by a new waiver')
            waiver = AttendanceRequirementWaiver.objects.create(
                employee=employee, key=key, reason=reason, waived_by=request.user, expires_on=expires_on,
            )
            _audit(request, 'attendance_requirement_waived', str(waiver.pk), _waiver_audit_body(waiver), branch=employee.branch)
    except IntegrityError as exc:  # a concurrent request created the live waiver first (partial unique constraint)
        raise RequirementError('This requirement is already waived for this person. Revoke the current waiver first.') from exc
    return waiver


def _revoke_now(request, waiver: AttendanceRequirementWaiver, reason: str) -> bool:
    """Revoke with one conditional UPDATE, so two simultaneous revokes cannot both succeed. True when this call did it."""
    changed = AttendanceRequirementWaiver.objects.filter(pk=waiver.pk, revoked_at__isnull=True).update(
        revoked_at=timezone.now(), revoked_by=request.user, revoke_reason=reason, updated_at=timezone.now(),
    )
    if changed:
        _audit(request, 'attendance_requirement_waiver_revoked', str(waiver.pk), {**_waiver_audit_body(waiver), 'revoke_reason': reason},
               branch=getattr(waiver.employee, 'branch', ''))
    return bool(changed)


def revoke_waiver(request, waiver: AttendanceRequirementWaiver, reason: str | None) -> None:
    if waiver.employee_id == request.user.pk:
        raise RequirementError('You cannot revoke a waiver for yourself; ask another administrator.')
    reason = _clean_reason(reason) if reason else DEFAULT_REVOKE_REASON
    with transaction.atomic():
        if not _revoke_now(request, waiver, reason):
            raise RequirementError('This waiver has already been revoked.')


def waiver_register(actor, status: str):
    """Waivers of the people the actor may see, newest first; status 'active' (default) or 'all'."""
    ids = get_user_model().objects.filter(scope_q(actor)).values('pk')
    queryset = AttendanceRequirementWaiver.objects.filter(employee_id__in=ids).select_related('employee', 'waived_by', 'revoked_by')
    if status != 'all':
        today = timezone.localdate()
        queryset = queryset.filter(revoked_at__isnull=True).filter(Q(expires_on__isnull=True) | Q(expires_on__gte=today))
    return queryset.order_by('-created_at')


def blocked_attempts(actor):
    """Refused punches for the people the actor may see, newest first (select_related: no query per row)."""
    ids = scoped_employees(actor).values('pk')
    return AttendanceBlockedAttempt.objects.filter(employee_id__in=ids).select_related('employee').order_by('-attempted_at')
