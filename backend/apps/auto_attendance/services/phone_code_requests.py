"""An employee asking HR for a new phone registration code (for example after losing a phone).

The request never creates or sends a code: it only leaves a note (with the employee's reason) for HR, so knowing a password is not enough to enrol a phone.
HR sees the request on the Smart Geo screen and gives the code the usual way. The note is an audit entry; a request counts as open
until HR next gives that employee a code (the later `auto_attendance_enrollment_opened` entry closes it), so no extra table is needed.
"""
from apps.accounts.models import AuditLog
from apps.auto_attendance.services import audit
from apps.auto_attendance.services.eligibility import is_currently_eligible
from apps.auto_attendance.services.errors import AutoApiError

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


def request_code(employee, reason, ip_address=None) -> dict:
    if not is_currently_eligible(employee):
        raise AutoApiError('EMPLOYEE_NOT_ELIGIBLE', 'Smart Geo Attendance is not enabled for you. Please contact HR.', 403)
    already = open_request_times([employee.pk]).get(str(employee.pk))
    if already is not None:  # asking again must not flood HR; the first request (and its reason) is still waiting
        return {'status': 'already_requested', 'requestedAt': already}
    audit.record(employee, REQUESTED_ACTION, object_id=employee.pk, changes={'reason': reason}, ip_address=ip_address)
    return {'status': 'requested', 'requestedAt': open_request_times([employee.pk])[str(employee.pk)]}
