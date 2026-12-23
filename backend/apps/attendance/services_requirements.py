"""
"Requirements before marking attendance": modes, waivers and the punch gate. The checks themselves live in
services_requirements_registry.py; HR's settings, report and waivers live in services_requirements_admin.py.

A requirement stops a CLOCK-IN only when ALL of these hold: its mode is BLOCK, today is on or after block_from (or block_from
is empty), it applies to this person, it is not met, and the person has no live waiver. WARN never blocks, OFF does nothing.
Clock-OUT is never blocked (someone already at work must always be able to end the day), and Smart Geo's consent requirement
can never be set to BLOCK.

NOT gated, on purpose (also returned as `notGated` by the settings endpoint): biometric device punches, Smart Geo automatic
attendance, and HR corrections / manual entries. Only self-service punches (web, mobile, voice) go through record_punch.

A check that fails with ANY error never blocks a punch (it is logged and treated as allowed): pay must never be lost to a bug.
"""
from __future__ import annotations

import datetime
import logging

from django.utils import timezone

from apps.attendance.models import AttendanceBlockedAttempt, AttendanceRequirement, AttendanceRequirementWaiver
from apps.attendance.services_requirements_registry import NOT_BLOCKABLE, all_requirements, label_for, requirement_for

logger = logging.getLogger(__name__)

MODES = AttendanceRequirement.MODES
NOT_GATED = ['biometric device punches', 'Smart Geo automatic attendance', 'HR corrections and manual entries']
ATTEMPT_DEDUPE_MINUTES = 10


def ensure_rows() -> dict:
    """{key: AttendanceRequirement} for every built-in and active custom requirement; missing rows are created (mode off) on first use."""
    rows = {row.key: row for row in AttendanceRequirement.objects.all()}
    requirements = all_requirements()
    for requirement in requirements:
        if requirement.key not in rows:
            rows[requirement.key], _ = AttendanceRequirement.objects.get_or_create(key=requirement.key)
    return {requirement.key: rows[requirement.key] for requirement in requirements}


def is_blocking_now(row: AttendanceRequirement, today: datetime.date) -> bool:
    return (
        row.mode == AttendanceRequirement.MODE_BLOCK and row.key not in NOT_BLOCKABLE
        and (row.block_from is None or today >= row.block_from)
    )


def evaluate_many(employee_ids: list, keys: list) -> dict:
    """{key: {employee_id: True | False | None}} - a constant number of queries per key, whatever the number of people."""
    return {key: requirement_for(key).evaluate(list(employee_ids)) for key in keys}


def waived_keys_for(employee_ids: list, today: datetime.date) -> dict:
    """{employee_id: {key: waiver id}} for live waivers (not revoked, not expired) in ONE query. `key in result[id]` works."""
    waived: dict = {}
    rows = AttendanceRequirementWaiver.objects.filter(employee_id__in=employee_ids, revoked_at__isnull=True).order_by('created_at')
    for waiver_id, employee_id, key, expires_on in rows.values_list('pk', 'employee_id', 'key', 'expires_on'):
        if expires_on is None or expires_on >= today:
            waived.setdefault(employee_id, {})[key] = waiver_id
    return waived


def _confirm_fields(key: str) -> dict:
    """A custom requirement is met by the employee confirming HR's statement: tell the screen to show it with a Confirm button."""
    from apps.attendance.models import AttendanceCustomRequirement

    if not key.startswith('custom_'):
        return {}
    statement = AttendanceCustomRequirement.objects.filter(key=key).values_list('statement', flat=True).first()
    return {'isConfirmable': True, 'statement': statement or ''}


def my_checklist(employee) -> dict:
    """The employee's own checklist: only requirements that apply to them and are not OFF. `isBlocked` = cannot clock IN."""
    today = timezone.localdate()
    rows = {key: row for key, row in ensure_rows().items() if row.mode != AttendanceRequirement.MODE_OFF}
    answers = evaluate_many([employee.pk], list(rows))
    waived = waived_keys_for([employee.pk], today).get(employee.pk, {})
    items = []
    for requirement in all_requirements():
        row = rows.get(requirement.key)
        met = answers.get(requirement.key, {}).get(employee.pk)
        if row is None or met is None:
            continue
        is_waived = requirement.key in waived
        items.append({
            'key': requirement.key, 'label': requirement.label, 'fixUrl': requirement.fix_url, 'mode': row.mode,
            **_confirm_fields(requirement.key),
            'isMet': met, 'isWaived': is_waived,
            'isBlocking': bool(is_blocking_now(row, today) and not met and not is_waived),
            'deadline': row.deadline.isoformat() if row.deadline else None,
            'blockFrom': row.block_from.isoformat() if row.block_from else None,
        })
    return {
        'items': items,
        'isBlocked': any(item['isBlocking'] for item in items),
        'hasWarning': any(item['mode'] == AttendanceRequirement.MODE_WARN and not item['isMet'] and not item['isWaived'] for item in items),
    }


def missing_blocking_keys(employee) -> list:
    """Keys that stop this employee clocking in right now (empty = free to punch)."""
    today = timezone.localdate()
    keys = [key for key, row in ensure_rows().items() if is_blocking_now(row, today)]
    if not keys:
        return []
    answers = evaluate_many([employee.pk], keys)
    unmet = [key for key in keys if answers[key].get(employee.pk) is False]
    if not unmet:
        return []
    waived = waived_keys_for([employee.pk], today).get(employee.pk, {})
    return [key for key in unmet if key not in waived]


def refusal_message(keys: list) -> str:
    names = '; '.join(label_for(key) for key in keys) or 'the items HR has asked for'
    return (
        f'You cannot clock in yet. Please finish: {names}. This attempt has been recorded. '
        'You can still open these screens to finish them. If you worked today, ask your manager or HR to add the time '
        'through an attendance correction.'
    )


def punch_block_message(employee) -> str:
    """'' when the employee may clock in; otherwise the refusal message. Never raises."""
    try:
        keys = missing_blocking_keys(employee)
    except Exception:  # noqa: BLE001 - any failure must let the punch through; logged below, never with personal data
        logger.exception('Attendance requirement check failed; the punch is allowed.')
        return ''
    return refusal_message(keys) if keys else ''


def record_blocked_attempt(employee, punch_type: str, source: str, missing_keys: list) -> None:
    """Remember a refused punch (who, when, which kind, what was missing; no location, no face data) so HR can restore it.
    Skipped when the same person already has one of the same kind in the last few minutes (a retry, not a new event)."""
    now = timezone.now()
    since = now - datetime.timedelta(minutes=ATTEMPT_DEDUPE_MINUTES)
    if AttendanceBlockedAttempt.objects.filter(employee=employee, punch_type=punch_type, attempted_at__gte=since).exists():
        return
    AttendanceBlockedAttempt.objects.create(
        employee=employee, attempted_at=now, punch_type=punch_type, source=source or '', missing_keys=missing_keys,
    )


def enforce_on_punch(employee, punch_data: dict) -> None:
    """Called by the punch service: raises ValueError (a clear message) when a requirement blocks this CLOCK-IN."""
    punch_type = punch_data.get('punch_type', '')
    if punch_type != 'IN':
        return
    try:
        keys = missing_blocking_keys(employee)
        if keys:
            record_blocked_attempt(employee, punch_type, punch_data.get('source', ''), keys)
    except Exception:  # noqa: BLE001 - fail open: a bug here must never cost anyone a day's attendance
        logger.exception('Attendance requirement check failed; the punch is allowed.')
        return
    if keys:
        raise ValueError(refusal_message(keys))
