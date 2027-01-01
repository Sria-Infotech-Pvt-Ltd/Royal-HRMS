"""Reminder POLICY (served to the phone, which owns the local notifications) and the server-side admin escalation.

Defaults chosen (all configurable in AutoAttendanceSettings) and why:
- arrival reminder 10 min before shift start / on arrival: matches the approved 08:50 example;
- repeats every 5 min, at most 2 (09:05, 09:10): persistent without nagging;
- escalation 15 min after max(arrival, shift start): the approved 09:15 example, anchored to a late arrival's actual time;
- follow-ups every 30 min, daily cap 8: bounded, no continuous alarms;
- one 5-minute snooze. Sound/vibration are only PERMISSIONS the phone may use; silent mode and DND are never overridden.
Local Android notifications are the primary mechanism. FCM is not used or required.
"""
import logging
from datetime import datetime, time, timedelta

from django.db.models import Q
from django.utils import timezone

from apps.auto_attendance.models import AutoAttendanceSettings, AutoAttendanceEvent, AutoDailyAuthorization, AutoDailySummary, EmployeeAutoEligibility
from apps.auto_attendance.services import geofence
from apps.auto_attendance.services.device_lifecycle import get_registry
from apps.auto_attendance.services.work_day import not_applicable_reason

logger = logging.getLogger(__name__)
DEFAULT_SHIFT_START = time(9, 0)


def shift_start() -> time:
    from apps.attendance.services_attendance import _get_settings

    cfg = _get_settings()
    hours = getattr(cfg, 'working_hours', None) if cfg else None
    return getattr(hours, 'shift_start', None) or DEFAULT_SHIFT_START


def reminder_policy() -> dict:
    config = AutoAttendanceSettings.load()
    return {
        'shiftStart': shift_start().strftime('%H:%M'), 'arrivalReminderLeadMinutes': config.arrival_reminder_lead_minutes,
        'shiftStartReminderEnabled': config.shift_start_reminder_enabled, 'repeatIntervalMinutes': config.repeat_interval_minutes,
        'maxRepeatCount': config.max_repeat_count, 'escalationAfterMinutes': config.escalation_after_minutes,
        'followUpIntervalMinutes': config.follow_up_interval_minutes, 'dailyReminderLimit': config.daily_reminder_limit,
        'snoozeMinutes': config.snooze_minutes, 'maxSnoozesPerDay': 1, 'allowSound': config.allow_sound,
        'allowVibration': config.allow_vibration, 'overridesSilentMode': False,
        'cancelOn': ['VERIFIED', 'LEFT_BEFORE_VERIFICATION', 'LOGOUT', 'DEVICE_REVOKED', 'INELIGIBLE', 'SHIFT_COMPLETE', 'LEAVE', 'HOLIDAY', 'WEEKLY_OFF', 'WFH'],
        'resumeOn': ['RETURN_BEFORE_VERIFICATION'],
    }


def _latest_event_type(employee_id, working_date) -> str | None:
    event = AutoAttendanceEvent.objects.filter(employee_id=employee_id, working_date=working_date).order_by('-detected_at').first()
    return event.event_type if event else None


def official_face_punch_at(employee_id, working_date):
    """When the employee made their FIRST face-verified punch of their own today (web, mobile or voice), or None.

    It only stops the reminders and lets the phone say "you already punched in at HH:MM". It is NOT the Smart Geo daily check:
    that one also proves the registered phone and the place, so an official punch never authorizes the phone and never changes
    what Smart Geo records. Punches written by Smart Geo itself (source 'geo') are left out, so the bridge can never silence its
    own reminder.
    """
    from apps.attendance.models import AttendancePunch

    return (AttendancePunch.objects.filter(employee_id=employee_id, punched_at__date=working_date, face_verified=True)
            .exclude(source='geo').order_by('punched_at').values_list('punched_at', flat=True).first())


def has_official_face_punch(employee_id, working_date) -> bool:
    return official_face_punch_at(employee_id, working_date) is not None


def _is_pending(summary: AutoDailySummary, today) -> bool:
    """Arrival observed, no daily verification, employee currently believed inside (leaving cancels; returning resumes)."""
    if summary.first_observed_at is None or AutoDailyAuthorization.objects.filter(employee_id=summary.employee_id, working_date=today).exists():
        return False
    if has_official_face_punch(summary.employee_id, today):
        return False   # they already proved their face through a normal punch today: do not keep asking
    return _latest_event_type(summary.employee_id, today) == 'CHECK_IN'


def _still_applicable(employee, today) -> bool:
    row = EmployeeAutoEligibility.objects.filter(employee=employee, effective_to__isnull=True).first()
    if not employee.is_available or row is None or not row.is_enabled:
        return False
    if not geofence.is_configured(row.monitoring_branch):  # no active fence: nothing to verify against, so no escalation
        return False
    if get_registry(employee).state != 'active':
        return False
    return not_applicable_reason(employee, today) is None


def _due(summary: AutoDailySummary, config: AutoAttendanceSettings, now) -> bool:
    # The shift start is a local (IST) wall-clock time. `now` is UTC, so its tzinfo must never be reused here.
    start = timezone.make_aware(datetime.combine(summary.working_date, shift_start()), timezone.get_current_timezone())
    anchor = max(summary.first_observed_at, start)
    return now >= anchor + timedelta(minutes=config.escalation_after_minutes)


def escalate_pending_verifications(now=None) -> dict:
    """Notify approvers ONCE per employee-day about an unverified arrival. Safe under concurrency (conditional update)."""
    from apps.attendance.services_face_approval import approvers_for
    from apps.notifications.signals import _notify

    config = AutoAttendanceSettings.load()
    if not config.is_enabled:
        return {'escalated': 0, 'skipped': 'FEATURE_DISABLED'}
    now = now or timezone.now()
    today = timezone.localdate()
    sent = 0
    pending = AutoDailySummary.objects.filter(working_date=today, escalated_at__isnull=True, first_observed_at__isnull=False).select_related('employee')
    for summary in pending:
        if not (_is_pending(summary, today) and _due(summary, config, now) and _still_applicable(summary.employee, today)):
            continue
        claimed = AutoDailySummary.objects.filter(pk=summary.pk, escalated_at__isnull=True).update(escalated_at=now)
        if not claimed:
            continue  # another worker escalated it first
        employee = summary.employee
        for approver in approvers_for(employee):
            _notify(
                approver, 'Attendance verification pending',
                f'{employee.full_name or employee.email} arrived at the office but has not completed daily face verification.',
                'attendance', 'attendance', f'autogeo:{employee.pk}:{today}', created_by=employee, for_approver=True,
            )
        sent += 1
    return {'escalated': sent}
