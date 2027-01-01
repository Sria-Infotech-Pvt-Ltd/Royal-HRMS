"""Alert HR when an employee keeps failing the daily face verification.

Uses the existing in-app notification system only. The message names the employee and the number of failures: it never
carries face images, embeddings, scores or any other biometric data. One alert per recipient per failure window.
"""
import logging
from datetime import timedelta

from django.db.models import Q
from django.utils import timezone

from apps.accounts.models import User
from apps.attendance.models import FaceVerificationAttempt
from apps.attendance.services_face_antispoofing import ATTEMPT_CAP_WINDOW_SECONDS, AUTO_ATTENDANCE_SOURCE, MAX_FAILED_ATTEMPTS
from apps.auto_attendance.services import audit
from apps.auto_attendance.services.scope import MANAGE, covers_employee

logger = logging.getLogger(__name__)
NOTIFICATION_TYPE = 'attendance'
REFERENCE_PREFIX = 'autogeo-face-failures'


def _recipients(employee) -> list[User]:
    """The employee's approvers (assigned HR, else branch approvers), their own HR, and in-scope Smart Geo managers."""
    from apps.attendance.services_face_approval import approvers_for
    from core.access import users_with_permission

    found = {user.pk: user for user in approvers_for(employee)}
    if employee.hr_id is not None and employee.hr and employee.hr.is_available:
        found[employee.hr.pk] = employee.hr
    managers = User.objects.filter(is_active=True, login_disabled=False).filter(users_with_permission(MANAGE) | Q(is_superuser=True))
    for manager in managers:
        if covers_employee(manager, employee):
            found[manager.pk] = manager
    found.pop(employee.pk, None)
    return list(found.values())


def alert_if_repeated_failures(employee) -> int:
    """Call after a failed daily verification. Notifies once per recipient per window; returns how many were notified.
    Never raises into the verification flow."""
    try:
        window_start = timezone.now() - timedelta(seconds=ATTEMPT_CAP_WINDOW_SECONDS)
        failures = FaceVerificationAttempt.objects.filter(
            employee=employee, source=AUTO_ATTENDANCE_SOURCE, is_match=False, created_at__gte=window_start,
        ).count()
        if failures < MAX_FAILED_ATTEMPTS:
            return 0
        return _notify_all(employee, failures, window_start)
    except Exception:  # noqa: BLE001 - an alert problem must never change the verification answer
        logger.exception('Could not send the repeated daily face verification failure alert')
        return 0


def _notify_all(employee, failures: int, window_start) -> int:
    from apps.notifications.models import Notification
    from apps.notifications.signals import _notify

    reference = f'{REFERENCE_PREFIX}:{employee.pk}'
    sent = 0
    for recipient in _recipients(employee):
        if Notification.objects.filter(user=recipient, notification_type=NOTIFICATION_TYPE, reference_id=reference, created_at__gte=window_start).exists():
            continue
        _notify(
            recipient, 'Repeated daily face verification failures',
            f'{employee.full_name or employee.email} failed the daily face verification {failures} times in '
            f'{ATTEMPT_CAP_WINDOW_SECONDS // 60} minutes. Please check on them.',
            NOTIFICATION_TYPE, 'attendance', reference, created_by=employee, for_approver=True,
        )
        sent += 1
    if sent:
        audit.record(None, 'auto_attendance_face_failures_alerted', object_id=employee.pk, changes={'failures': failures, 'notified': sent})
    return sent
