"""An employee asking HR for a new phone registration code (for example after losing a phone).

The request never creates or sends a code: it only leaves a note for HR, so knowing a password is not enough to enrol a phone.
HR sees the request on the Smart Geo screen and gives the code the usual way. The note is an audit entry; a request counts as open
until HR next gives that employee a code (the later `auto_attendance_enrollment_opened` entry closes it), so no extra table is needed.
"""
from apps.accounts.models import AuditLog
from apps.auto_attendance.services import audit
from apps.auto_attendance.services.eligibility import is_currently_eligible
from apps.auto_attendance.services.errors import AutoApiError

REQUESTED_ACTION = 'auto_attendance_phone_code_requested'
OPENED_ACTION = 'auto_attendance_enrollment_opened'


def open_request_times(employee_ids) -> dict:
    """{employee id (str): when they asked} for those whose latest request is newer than the latest code HR gave them."""
    ids = [str(employee_id) for employee_id in employee_ids]
    latest: dict[str, dict] = {}
    rows = AuditLog.objects.filter(module=audit.MODULE, object_id__in=ids, action__in=(REQUESTED_ACTION, OPENED_ACTION)).order_by('created_at')
    for row in rows.values_list('object_id', 'action', 'created_at'):
        object_id, action, created_at = row
        latest.setdefault(object_id, {})[action] = created_at
    open_times = {}
    for object_id, times in latest.items():
        asked = times.get(REQUESTED_ACTION)
        if asked is not None and (OPENED_ACTION not in times or times[OPENED_ACTION] < asked):
            open_times[object_id] = asked
    return open_times


def request_code(employee, ip_address=None) -> dict:
    if not is_currently_eligible(employee):
        raise AutoApiError('EMPLOYEE_NOT_ELIGIBLE', 'Smart Geo Attendance is not enabled for you. Please contact HR.', 403)
    already = open_request_times([employee.pk]).get(str(employee.pk))
    if already is not None:  # asking again must not flood HR; the first request is still waiting
        return {'status': 'already_requested', 'requestedAt': already}
    audit.record(employee, REQUESTED_ACTION, object_id=employee.pk, ip_address=ip_address)
    return {'status': 'requested', 'requestedAt': open_request_times([employee.pk])[str(employee.pk)]}
