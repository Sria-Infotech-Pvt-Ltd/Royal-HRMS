"""
The three e-mail addresses of an employee, each kept in its own place:

  Login ID        User.email: what they sign in with, and where the system's e-mails go. Changed only with a confirmation
                  (services_contact_change).
  Personal email  EmployeeProfile.personal_email
  Work email      ContactMethod of type work_email (the primary one)

Changing one never changes another. One person may use the same address for more than one of them; two people never share an address.
"""
from __future__ import annotations

from django.utils import timezone

from apps.accounts.models import ContactMethod, EmployeeProfile, User
from apps.accounts.services_contact_change import ContactChangeError, check_email_unique, normalise_email

PERSONAL, WORK = 'personal_email', 'work_email'


def _work_rows():
    return ContactMethod.objects.filter(type=ContactMethod.TYPE_WORK_EMAIL).order_by('-is_primary', '-updated_at')


def work_email(employee: User) -> str:
    row = _work_rows().filter(employee=employee).first()
    return row.value if row else ''


def personal_email(employee: User) -> str:
    return EmployeeProfile.objects.filter(user=employee).values_list('personal_email', flat=True).first() or ''


def clean_address(employee: User | None, field: str, raw) -> str:
    """The address as it is stored ('' clears it). Raises ContactChangeError, naming `field`, when it is not valid or somebody else's."""
    text = str(raw or '').strip()
    if not text:
        return ''
    try:
        address = normalise_email(text)
        check_email_unique(employee, address)
    except ContactChangeError as exc:
        raise ContactChangeError(field, exc.message) from None
    return address


def save_work_email(employee: User, address: str) -> None:
    """Store an address clean_address() returned."""
    if not address:
        _work_rows().filter(employee=employee).delete()
        return
    ContactMethod.objects.update_or_create(
        employee=employee, type=ContactMethod.TYPE_WORK_EMAIL, is_primary=True,
        defaults={'value': address, 'effective_from': timezone.localdate()},
    )


def save_personal_email(employee: User, address: str) -> None:
    EmployeeProfile.objects.update_or_create(user=employee, defaults={'personal_email': address})


def apply_separate_emails(employee: User, data: dict, changes: dict) -> bool:
    """Store the personal and the work e-mail of a request. True when one of them was sent. `changes` gets their names only: the
    addresses are personal data and stay out of the audit log."""
    held = {PERSONAL: personal_email, WORK: work_email}
    save = {PERSONAL: save_personal_email, WORK: save_work_email}
    sent = [field for field in (PERSONAL, WORK) if field in data]
    for field in sent:
        before = held[field](employee)
        if str(data[field] or '').strip().lower() == before.lower():
            continue   # sent back unchanged: an address saved under older rules must not block the rest of the edit
        save[field](employee, clean_address(employee, field, data[field]))
        changes['profile_fields'] = [*changes.get('profile_fields', []), field]
    return bool(sent)
