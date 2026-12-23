"""The sanitized event list of one Smart Geo attendance day, built once and shared by every history endpoint.

Only what the employee needs to understand the day: id, type, time, source, status, verification, branch, server receipt time, and
whether the event took part in the calculation. NEVER coordinates, accuracy, geofence versions, device identifiers, keys, signatures,
hashes or validation-flag text. Refused events are stored separately (AutoRejectedEvent) without type or branch, so they are only
counted, never listed.
"""
from zoneinfo import ZoneInfo

from apps.auto_attendance.models import AutoAttendanceEvent
from apps.auto_attendance.services.history_metrics import iso

_STATUS = {'ACCEPTED': 'ACCEPTED', 'FLAGGED': 'FLAGGED'}


def load_rows(employee_id, working_date, branch_id) -> list[dict]:
    """The date's stored events (one query), oldest first. Events of another branch are not part of this day's calculation."""
    queryset = AutoAttendanceEvent.objects.filter(employee_id=employee_id, working_date=working_date)
    if branch_id is not None:
        queryset = queryset.filter(branch_id=branch_id)
    return list(queryset.order_by('detected_at', 'id').values(
        'id', 'event_type', 'source', 'detected_at', 'received_at', 'validation_status', 'branch_id', 'branch__branch_name'))


def sanitize(rows: list[dict], used_ids: set[str], verified_from_ms: int | None, zone: ZoneInfo) -> list[dict]:
    """`verificationStatus` is VERIFIED only for an accepted event at/after the day's face verification; accepted alone never is."""
    result = []
    for row in rows:
        detected_ms = int(row['detected_at'].timestamp() * 1000)
        status = _STATUS.get(row['validation_status'], 'REJECTED')
        verified = status == 'ACCEPTED' and verified_from_ms is not None and detected_ms >= verified_from_ms
        result.append({
            'id': str(row['id']), 'eventType': row['event_type'], 'eventTimestamp': iso(row['detected_at'], zone),
            'eventSource': row['source'], 'eventStatus': status, 'verificationStatus': 'VERIFIED' if verified else 'UNVERIFIED',
            'branch': {'id': str(row['branch_id']), 'name': row['branch__branch_name']}, 'receivedAt': iso(row['received_at'], zone),
            'countsInCalculation': str(row['id']) in used_ids,
        })
    return result
