"""Employee notices for Smart Geo attendance: office arrival, office departure, automatic check-in and automatic check-out.

One producer for both processing modes, built on the existing notification path (`apps.notifications.signals._notify`, which
creates the in-app notice, honours the person's attendance notification preference and queues the phone push after commit).

* Shadow and live mode both store events at ingest: a NEW stored arrival or departure notifies ("Office arrival" / "Office departure").
* Live mode also writes official punches: a NEW automatic check-in / check-out punch notifies once ("Automatic check-in recorded").
  The notice for the punch is separate from the one for the event because they happen at different times (the check-in follows the
  face check; the check-out follows the day close).

Safety rules (each one has a test):
* Off by default: the rule `attendance_notifications_enabled`. While off nothing here creates anything.
* Only for what was genuinely written: callers register this with `transaction.on_commit`, only on the path that created the row.
  A replay (`ALREADY_ACCEPTED`, `ALREADY_WRITTEN`), a rejected event, a conflict or a rolled-back transaction never reaches it.
* One notice per event or punch: the notice's reference id carries the event or punch id and is checked before creating
  (no new table, no migration). A retry therefore cannot notify twice.
* A repeated arrival (the previous event of that day is also an arrival) or repeated departure is stored but not announced again.
* An event that reaches the server long after it happened (an offline phone) is not announced: the news would be stale.
* Nothing here can raise: a failure is logged without personal data and the attendance work is never affected.
"""
import logging
from datetime import timedelta

from django.utils import timezone

from apps.auto_attendance.models import AutoAttendanceEvent
from apps.auto_attendance.services import rules

logger = logging.getLogger(__name__)

RULE_ENABLED = 'attendance_notifications_enabled'
RULE_MAX_DELAY = 'attendance_notice_max_delay_minutes'
MODULE = 'attendance'
NOTIFICATION_TYPE = 'attendance'

ARRIVAL, DEPARTURE, AUTO_CHECK_IN, AUTO_CHECK_OUT = 'ARRIVAL', 'DEPARTURE', 'AUTO_CHECK_IN', 'AUTO_CHECK_OUT'
_REFERENCE_PREFIX = {ARRIVAL: 'geo-event', DEPARTURE: 'geo-event', AUTO_CHECK_IN: 'geo-punch', AUTO_CHECK_OUT: 'geo-punch'}


def reference_id(kind: str, source_id) -> str:
    """The id stored on the notice, which is also what makes a second notice for the same event or punch impossible."""
    return f'{_REFERENCE_PREFIX[kind]}-{source_id}'


def _clock(moment) -> str:
    return timezone.localtime(moment).strftime('%I:%M %p').lstrip('0')


def _already_sent(employee, reference: str) -> bool:
    from apps.notifications.models import Notification

    return Notification.objects.filter(user=employee, module=MODULE, notification_type=NOTIFICATION_TYPE, reference_id=reference).exists()


def _send(employee, reference: str, title: str, message: str) -> bool:
    """Create the notice (and, through the existing path, its phone push). Returns True when one was created."""
    from apps.notifications.signals import _notify

    if _already_sent(employee, reference):
        return False
    _notify(employee, title, message, NOTIFICATION_TYPE, MODULE, reference_id=reference, category='attendance')
    return True


def _is_repeat(event: AutoAttendanceEvent) -> bool:
    """The event before this one on the same day is the same kind (arrival after arrival, departure after departure)."""
    previous = (AutoAttendanceEvent.objects.filter(employee_id=event.employee_id, working_date=event.working_date, detected_at__lte=event.detected_at)
                .exclude(pk=event.pk).order_by('-detected_at', '-id').values_list('event_type', flat=True).first())
    return previous == event.event_type


def _is_stale(event: AutoAttendanceEvent) -> bool:
    return event.received_at - event.detected_at > timedelta(minutes=rules.get(RULE_MAX_DELAY))


def notice_for_event(event_id) -> bool:
    """After commit of a NEWLY stored arrival or departure. Never raises."""
    try:
        if not rules.get(RULE_ENABLED):
            return False
        event = AutoAttendanceEvent.objects.select_related('employee').filter(pk=event_id).first()
        if event is None or event.validation_status not in ('ACCEPTED', 'FLAGGED') or _is_stale(event) or _is_repeat(event):
            return False
        is_arrival = event.event_type == 'CHECK_IN'
        kind = ARRIVAL if is_arrival else DEPARTURE
        title = 'Office arrival' if is_arrival else 'Office departure'
        # Generic on purpose: the push shows this text on the lock screen, so it names no place (same rule as the face-check reminder).
        message = f'You arrived at the office at {_clock(event.detected_at)}.' if is_arrival else f'You left the office at {_clock(event.detected_at)}.'
        return _send(event.employee, reference_id(kind, event.pk), title, message)
    except Exception as exc:  # noqa: BLE001 - a notice must never touch attendance; type only, no personal data
        logger.warning('Smart Geo event notice failed (%s)', type(exc).__name__)
        return False


def notice_for_punch(punch_id, is_check_in: bool) -> bool:
    """After commit of a NEWLY written automatic check-in or check-out punch (live mode). Never raises."""
    from apps.attendance.models import AttendancePunch

    try:
        if not rules.get(RULE_ENABLED):
            return False
        punch = AttendancePunch.objects.select_related('employee').filter(pk=punch_id).first()
        if punch is None:
            return False
        kind = AUTO_CHECK_IN if is_check_in else AUTO_CHECK_OUT
        title = 'Automatic check-in recorded' if is_check_in else 'Automatic check-out recorded'
        action = 'check-in' if is_check_in else 'check-out'
        message = f'Your attendance {action} was recorded automatically at {_clock(punch.punched_at)}.'
        return _send(punch.employee, reference_id(kind, punch.pk), title, message)
    except Exception as exc:  # noqa: BLE001
        logger.warning('Smart Geo punch notice failed (%s)', type(exc).__name__)
        return False
