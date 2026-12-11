"""Append-only correction overlay. Raw events are never edited; a correction changes only what the calculation SEES.

Kinds: ADD_EVENT, CORRECT_TIME, EXCLUDE_EVENT, ACKNOWLEDGE, REVERSE (a new row that cancels an earlier one).
A correction is created against a `basis_revision` (a hash of the summary it was reviewed on); if the day changed
since, it is refused with REVISION_CONFLICT so two concurrent corrections cannot silently overwrite each other.
"""
import dataclasses
import hashlib
from datetime import datetime, timezone as dt_timezone

from django.db import transaction

from apps.auto_attendance.calc import AttendanceEventInput, verdict_after_time_correction
from apps.auto_attendance.models import AutoCorrection, AutoDailySummary
from apps.auto_attendance.services import audit
from apps.auto_attendance.services.aggregation_work import mark_dirty
from apps.auto_attendance.services.errors import AutoApiError

KINDS = ('ADD_EVENT', 'CORRECT_TIME', 'EXCLUDE_EVENT', 'ACKNOWLEDGE', 'REVERSE')
MIN_REASON, MAX_REASON = 3, 300


def current_revision(employee_id, working_date) -> str:
    """32-hex revision of the day as last calculated ('0'*32 when nothing was calculated yet)."""
    summary = AutoDailySummary.objects.filter(employee_id=employee_id, working_date=working_date).first()
    digest = summary.result_hash if summary and summary.result_hash else ''
    return hashlib.sha256(f'{digest}|{AutoCorrection.objects.filter(employee_id=employee_id, working_date=working_date).count()}'.encode()).hexdigest()[:32]


def _is_ms(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _validate_payload(kind: str, payload: dict) -> dict:
    bad = AutoApiError('INVALID_CORRECTION', 'The correction is not valid.', 400)
    if kind not in KINDS or not isinstance(payload, dict):
        raise bad
    if kind == 'ADD_EVENT':
        if payload.get('type') not in ('CHECK_IN', 'CHECK_OUT') or not _is_ms(payload.get('detectedAtMs')):
            raise bad
        return {'type': payload['type'], 'detectedAtMs': payload['detectedAtMs']}
    if kind == 'CORRECT_TIME':
        if not isinstance(payload.get('eventId'), str) or not _is_ms(payload.get('detectedAtMs')):
            raise bad
        return {'eventId': payload['eventId'], 'detectedAtMs': payload['detectedAtMs']}
    if kind == 'EXCLUDE_EVENT':
        if not isinstance(payload.get('eventId'), str):
            raise bad
        return {'eventId': payload['eventId']}
    return {}


def _check_time_in_day(clean: dict, working_date) -> None:
    """A corrected or added time must fall within a day either side of the working date (also keeps the engine's input sane)."""
    moment = clean.get('detectedAtMs')
    if moment is None:
        return
    midnight_ms = int(datetime(working_date.year, working_date.month, working_date.day, tzinfo=dt_timezone.utc).timestamp() * 1000)
    if abs(moment - midnight_ms) > 2 * 24 * 3600 * 1000:
        raise AutoApiError('INVALID_CORRECTION', 'The correction is not valid.', 400)


@transaction.atomic
def append_correction(*, employee, working_date, kind, payload, reason, basis_revision, created_by, request=None, ip_address=None) -> AutoCorrection:
    """Append one correction (idempotency comes from the revision check: a replay carries a stale revision)."""
    reason = (reason or '').strip()
    if not MIN_REASON <= len(reason) <= MAX_REASON:
        raise AutoApiError('INVALID_REASON', 'A reason of 3 to 300 characters is required.', 400)
    clean = _validate_payload(kind, payload)
    _check_time_in_day(clean, working_date)
    if current_revision(employee.pk, working_date) != basis_revision:
        raise AutoApiError('REVISION_CONFLICT', 'The attendance for this day changed. Review it again.', 409)
    row = AutoCorrection.objects.create(
        employee=employee, working_date=working_date, kind=kind, payload=clean, reason=reason, basis_revision=basis_revision,
        created_by=created_by, request=request,
    )
    mark_dirty(employee.pk, working_date)
    audit.record(created_by, 'auto_attendance_correction_added', object_id=row.pk, changes={'kind': kind, 'working_date': str(working_date)}, ip_address=ip_address)
    return row


@transaction.atomic
def reverse_correction(correction_id, *, by, reason: str, ip_address=None) -> AutoCorrection:
    original = AutoCorrection.objects.select_for_update().filter(pk=correction_id).first()
    if original is None or original.kind == 'REVERSE':
        raise AutoApiError('NOT_FOUND', 'Correction not found.', 404)
    if original.employee_id == by.pk:
        raise AutoApiError('SELF_CORRECTION_NOT_ALLOWED', 'You cannot reverse a correction on your own attendance.', 403)
    if hasattr(original, 'reversed_by'):
        raise AutoApiError('ALREADY_REVERSED', 'This correction was already reversed.', 409)
    row = AutoCorrection.objects.create(
        employee=original.employee, working_date=original.working_date, kind='REVERSE', payload={}, reason=(reason or '').strip()[:300] or 'Reversal',
        basis_revision=current_revision(original.employee_id, original.working_date), reverses=original, created_by=by,
    )
    mark_dirty(original.employee_id, original.working_date)
    audit.record(by, 'auto_attendance_correction_reversed', object_id=row.pk, changes={'reverses': str(original.pk)}, ip_address=ip_address)
    return row


def effective_events(employee_id, working_date, events: list[AttendanceEventInput], *, office_id: str, version: int) -> list[AttendanceEventInput]:
    """The device events as the calculation should see them after the active (non-reversed) corrections."""
    rows = list(AutoCorrection.objects.filter(employee_id=employee_id, working_date=working_date).order_by('created_at'))
    reversed_ids = {row.reverses_id for row in rows if row.kind == 'REVERSE'}
    active = [row for row in rows if row.kind != 'REVERSE' and row.pk not in reversed_ids]
    by_id = {event.id: event for event in events}
    for row in active:
        if row.kind == 'EXCLUDE_EVENT':
            by_id.pop(row.payload['eventId'], None)
        elif row.kind == 'CORRECT_TIME' and row.payload['eventId'] in by_id:
            source = by_id[row.payload['eventId']]
            verdict = verdict_after_time_correction(source.validation_status, list(source.validation_flags or ()))
            by_id[source.id] = dataclasses.replace(
                source, detected_at_ms=row.payload['detectedAtMs'], admin_origin='TIME_CORRECTED',
                validation_status=verdict['validation_status'], validation_flags=tuple(verdict['validation_flags']),
            )
        elif row.kind == 'ADD_EVENT':
            by_id[f'corr:{row.pk}'] = AttendanceEventInput(
                id=f'corr:{row.pk}', employee_uid=str(employee_id), office_id=office_id, office_config_version=version,
                type=row.payload['type'], detected_at_ms=row.payload['detectedAtMs'], source='GEOFENCE_TRANSITION',
                classification='BOUNDARY_TRANSITION', validation_status='ACCEPTED', validation_flags=(),
                admin_origin='ADDED', received_at_ms=int(row.created_at.timestamp() * 1000),
            )
    return list(by_id.values())


def to_ms(moment: datetime) -> int:
    return int(moment.astimezone(dt_timezone.utc).timestamp() * 1000)
