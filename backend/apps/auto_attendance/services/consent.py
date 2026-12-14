"""Employee location consent. Append-only log; the latest row is the state.

Rules (services/rules.py): `consent_required` (default off) makes Smart Geo wait until the employee accepts the CURRENT wording
(`consent_text_version`; changing it asks everyone again). An employee who has withdrawn is never tracked, whatever the switch says.
Withdrawing stops new collection at once; what is already stored follows the retention rules (services/retention.py).
"""
from apps.auto_attendance.models import AutoConsent, AutoPushToken
from apps.auto_attendance.services import audit, rules
from apps.auto_attendance.services.errors import AutoApiError


def latest(employee) -> AutoConsent | None:
    return AutoConsent.objects.filter(employee=employee).order_by('-created_at', '-id').first()


def _granted_current(row: AutoConsent | None) -> bool:
    return row is not None and row.action == AutoConsent.ACTION_GRANTED and row.text_version == rules.get('consent_text_version')


def blocks(employee) -> bool:
    """True when Smart Geo must not run for this employee because of consent."""
    row = latest(employee)
    if row is not None and row.action == AutoConsent.ACTION_WITHDRAWN:
        return True
    return bool(rules.get('consent_required')) and not _granted_current(row)


def assert_given(employee) -> None:
    if blocks(employee):
        raise AutoApiError('CONSENT_REQUIRED', 'Location consent is needed before automatic attendance can run.', 403, retryable=True)


def state_of(row: AutoConsent | None) -> str:
    if row is not None and row.action == AutoConsent.ACTION_WITHDRAWN:
        return 'WITHDRAWN'
    if _granted_current(row):
        return 'GRANTED'
    return 'REQUIRED' if rules.get('consent_required') else 'NOT_REQUIRED'


def view(employee) -> dict:
    row = latest(employee)
    return {
        'required': bool(rules.get('consent_required')), 'textVersion': rules.get('consent_text_version'), 'state': state_of(row),
        'givenVersion': row.text_version if row is not None and row.action == AutoConsent.ACTION_GRANTED else None,
        'decidedAt': row.created_at if row is not None else None,
    }


def grant(employee, text_version: str, ip_address=None) -> dict:
    current = rules.get('consent_text_version')
    if text_version != current:
        raise AutoApiError('CONSENT_VERSION_MISMATCH', 'The consent wording has changed. Please read the latest version.', 409, extra={'textVersion': current})
    if not _granted_current(latest(employee)):
        AutoConsent.objects.create(employee=employee, action=AutoConsent.ACTION_GRANTED, text_version=current)
        audit.record(employee, 'auto_attendance_consent_granted', object_id=employee.pk, changes={'text_version': current}, ip_address=ip_address)
    return view(employee)


def withdraw(employee, ip_address=None) -> dict:
    row = latest(employee)
    if row is None or row.action != AutoConsent.ACTION_WITHDRAWN:
        AutoConsent.objects.create(employee=employee, action=AutoConsent.ACTION_WITHDRAWN, text_version=rules.get('consent_text_version'))
        AutoPushToken.objects.filter(employee=employee).delete()   # no more reminders to a phone that withdrew
        audit.record(employee, 'auto_attendance_consent_withdrawn', object_id=employee.pk, ip_address=ip_address)
    return view(employee)
