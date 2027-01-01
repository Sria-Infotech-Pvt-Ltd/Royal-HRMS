"""An employee asking HR for a new phone registration code (for example after losing a phone).

The request never creates or sends a code: it only leaves a note (with the employee's reason) for HR, so knowing a password is not enough to enrol a phone.
HR sees the request on the Smart Geo screen and gives the code the usual way. The note is an audit entry; a request counts as open
until HR next gives that employee a code (the later `auto_attendance_enrollment_opened` entry closes it), so no extra table is needed.
"""
import logging

from django.db import transaction
from django.db.models import Q

from apps.accounts.models import AuditLog, User
from apps.auto_attendance.services import audit
from apps.auto_attendance.services.eligibility import is_currently_eligible
from apps.auto_attendance.services.errors import AutoApiError
from apps.auto_attendance.services.scope import MANAGE, covers_employee

logger = logging.getLogger(__name__)
NOTIFICATION_TYPE = 'attendance'
REFERENCE_PREFIX = 'autogeo-phone-code-request'

REQUESTED_ACTION = 'auto_attendance_phone_code_requested'
OPENED_ACTION = 'auto_attendance_enrollment_opened'


def open_requests(employee_ids) -> dict:
    """{employee id (str): {'at': when they asked, 'reason': why}} for those whose latest request is newer than the latest code HR gave.

    The reason is the employee's own free text: show it as plain text only, never as HTML, and keep it out of logs.
    """
    ids = [str(employee_id) for employee_id in employee_ids]
    latest: dict[str, dict] = {}
    rows = AuditLog.objects.filter(module=audit.MODULE, object_id__in=ids, action__in=(REQUESTED_ACTION, OPENED_ACTION)).order_by('created_at')
    for object_id, action, created_at, changes in rows.values_list('object_id', 'action', 'created_at', 'changes'):
        latest.setdefault(object_id, {})[action] = (created_at, (changes or {}).get('reason'))
    open_items = {}
    for object_id, entries in latest.items():
        asked = entries.get(REQUESTED_ACTION)
        if asked is not None and (OPENED_ACTION not in entries or entries[OPENED_ACTION][0] < asked[0]):
            open_items[object_id] = {'at': asked[0], 'reason': asked[1]}
    return open_items


def open_request_times(employee_ids) -> dict:
    """{employee id (str): when they asked} for those whose latest request is newer than the latest code HR gave them."""
    return {object_id: item['at'] for object_id, item in open_requests(employee_ids).items()}


def _managers_for(employee) -> list[User]:
    """The Smart Geo managers who can give this employee a code: active, holding the manage permission (or superuser), and in scope."""
    from core.access import users_with_permission

    managers = User.objects.filter(is_active=True, login_disabled=False).filter(users_with_permission(MANAGE) | Q(is_superuser=True))
    return [manager for manager in managers if manager.pk != employee.pk and covers_employee(manager, employee)]


def notify_managers(employee) -> int:
    """Tell the managers a new-code request is waiting (web bell and phone push). The reason is the employee's own free text and is
    left out of the notice: managers read it on the Smart Geo screen. Never raises into the request."""
    try:
        from apps.notifications.signals import _notify

        reference = f'{REFERENCE_PREFIX}:{employee.pk}'
        recipients = _managers_for(employee)
        for manager in recipients:
            _notify(
                manager, 'New phone code requested',
                f'{employee.full_name or employee.employee_id or "An employee"} asked for a new Smart Geo phone code. Open Settings > Smart Geo to give one.',
                NOTIFICATION_TYPE, 'attendance', reference, created_by=employee, category='attendance',
            )
        return len(recipients)
    except Exception:  # noqa: BLE001 - an alert problem must never change the employee's answer
        logger.exception('Could not notify managers of a phone code request')
        return 0


def request_code(employee, reason, ip_address=None) -> dict:
    if not is_currently_eligible(employee):
        raise AutoApiError('EMPLOYEE_NOT_ELIGIBLE', 'Smart Geo Attendance is not enabled for you. Please contact HR.', 403)
    with transaction.atomic():
        User.objects.select_for_update().get(pk=employee.pk)  # two requests at once must not both pass the check below
        already = open_request_times([employee.pk]).get(str(employee.pk))
        if already is not None:  # asking again must not flood HR; the first request (and its reason) is still waiting
            return {'status': 'already_requested', 'requestedAt': already}
        audit.record(employee, REQUESTED_ACTION, object_id=employee.pk, changes={'reason': reason}, ip_address=ip_address)
    notify_managers(employee)
    return {'status': 'requested', 'requestedAt': open_request_times([employee.pk])[str(employee.pk)]}
