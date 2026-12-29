"""The server's side of the Smart Geo setup checklist for one employee, so the app (and support) can see in one place what is still missing.

Only facts the server knows are reported here. What only the phone can know (location permission, background location, precise location,
notifications, battery optimisation, Google Play services, mock-location, time and time zone) is checked in the app, and listed in
MOBILE_PERMISSIONS_PROMPT.md. Nothing here changes any state, and no check reveals a location, a token or a person's data.

Each check: {code, ok, required, hint}. `required` checks stop Smart Geo from working; the others only reduce what the employee is told.
"""
from apps.auto_attendance.models import AutoPushToken
from apps.auto_attendance.services import consent, geofence, push_sender

DEVICE_REGISTERED, DEVICE_ACTIVE, CONSENT_GIVEN = 'DEVICE_REGISTERED', 'DEVICE_ACTIVE', 'CONSENT_GIVEN'
BRANCH_FENCE_READY, PUSH_ADDRESS_REGISTERED, PUSH_AVAILABLE_ON_SERVER = 'BRANCH_FENCE_READY', 'PUSH_ADDRESS_REGISTERED', 'PUSH_AVAILABLE_ON_SERVER'
DAILY_FACE_CHECK_DONE = 'DAILY_FACE_CHECK_DONE'


def _check(code: str, is_ok: bool, is_required: bool, hint: str) -> dict:
    return {'code': code, 'ok': bool(is_ok), 'required': is_required, 'hint': hint}


def build(employee, eligibility, registry, daily_authorization) -> list[dict]:
    """The checklist, in the order a person fixes things."""
    return [
        _check(CONSENT_GIVEN, not consent.blocks(employee), True, 'Accept the location notice in the app.'),
        _check(DEVICE_REGISTERED, registry.state != 'none', True, 'Ask HR for an enrolment code and register this phone.'),
        _check(DEVICE_ACTIVE, registry.state == 'active', True,
               'Sign in again on the registered phone. If this phone was removed, ask HR for a new code.'),
        _check(BRANCH_FENCE_READY, geofence.is_configured(eligibility.monitoring_branch), True, 'HR must set the office location for your branch.'),
        _check(PUSH_ADDRESS_REGISTERED, AutoPushToken.objects.filter(employee=employee).exists(), False,
               'Open the app once with notifications allowed so reminders can reach this phone.'),
        _check(PUSH_AVAILABLE_ON_SERVER, push_sender.get_sender() is not None, False, 'Phone reminders are not switched on for the company yet.'),
        _check(DAILY_FACE_CHECK_DONE, daily_authorization is not None, False, 'Do today\'s face check in the app when you reach the office.'),
    ]


def summary(checks: list[dict]) -> dict:
    """`isReady` = every required check passes (the optional ones never block)."""
    missing = [item['code'] for item in checks if item['required'] and not item['ok']]
    return {'isReady': not missing, 'missingRequired': missing, 'checks': checks}
