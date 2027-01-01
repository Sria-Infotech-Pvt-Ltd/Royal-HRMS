"""How far Smart Geo roll-out has got: who is switched on, who has registered a phone, and who was emailed a phone code.

Counts cover every active employee of the branch (or of all branches the admin may manage), not one page of the list. "Emailed"
means the mail server accepted the message; the app cannot know whether a person opened it, so the screen says "emailed", never "read".
"""
from django.contrib.auth import get_user_model
from django.utils import timezone

from apps.accounts.models import AuditLog
from apps.accounts.services_time_exclusion import time_tracked_q
from apps.auto_attendance.models import AutoDeviceRegistry, EmployeeAutoEligibility
from apps.auto_attendance.services import audit, enrollment_email

EMAIL_ACTION = 'auto_attendance_enrollment_emailed'
EMAIL_NEVER = 'not_emailed'


def latest_code_emails(employee_ids) -> dict:
    """{employee id (text): {"status": "sent"|"failed"|"no_email", "at": datetime}} for the most recent code email of each person."""
    rows = (
        AuditLog.objects.filter(module=audit.MODULE, action=EMAIL_ACTION, object_id__in=[str(pk) for pk in employee_ids])
        .order_by('object_id', '-created_at').distinct('object_id').values_list('object_id', 'changes', 'created_at')
    )
    return {object_id: {'status': (changes or {}).get('email_status', EMAIL_NEVER), 'at': created_at} for object_id, changes, created_at in rows}


def is_code_waiting(registry) -> bool:
    return bool(registry and registry.enrollment_code_hash and registry.enrollment_expires_at and registry.enrollment_expires_at > timezone.now())


def enrollment_summary(branches: list, branch_id=None) -> dict:
    """Counts for the given branches (the ones the admin may manage, or the one chosen). `branch_id` is only echoed back."""
    people = list(get_user_model().objects.filter(time_tracked_q(), is_active=True, login_disabled=False, branch_fk__in=branches).only('pk', 'email'))
    ids = [person.pk for person in people]
    switched_on = set(EmployeeAutoEligibility.objects.filter(employee_id__in=ids, effective_to__isnull=True, is_enabled=True).values_list('employee_id', flat=True))
    registries = {registry.employee_id: registry for registry in AutoDeviceRegistry.objects.filter(employee_id__in=switched_on)}
    emails = latest_code_emails(switched_on)

    phone = {'registered': 0, 'suspended': 0, 'codeWaiting': 0, 'noPhone': 0}
    mail = {'emailed': 0, 'failed': 0, 'noAddress': 0, 'notEmailed': 0}
    for person in people:
        if person.pk not in switched_on:
            continue
        registry = registries.get(person.pk)
        state = registry.state if registry else AutoDeviceRegistry.STATE_NONE
        if state == AutoDeviceRegistry.STATE_ACTIVE:
            phone['registered'] += 1
            continue
        if state == AutoDeviceRegistry.STATE_SUSPENDED:
            phone['suspended'] += 1
            continue
        phone['codeWaiting' if is_code_waiting(registry) else 'noPhone'] += 1
        # Only people who still need to register are counted for the email: someone who already has a phone needs no code.
        last = emails.get(str(person.pk))
        if not (person.email or '').strip():
            mail['noAddress'] += 1
        elif last is None:
            mail['notEmailed'] += 1
        elif last['status'] == enrollment_email.STATUS_SENT:
            mail['emailed'] += 1
        elif last['status'] == enrollment_email.STATUS_FAILED:
            mail['failed'] += 1
        else:
            mail['noAddress'] += 1
    return {
        'branchId': branch_id,
        'people': len(people), 'switchedOn': len(switched_on), 'switchedOff': len(people) - len(switched_on),
        'phone': phone, 'codeEmail': mail,
    }
