"""
Sign-in protections that are not about checking the password itself:

- the same answer and roughly the same time for an unknown email as for a wrong password, so the sign-in form cannot be used to
  find out which email addresses have accounts;
- a record and an email to the owner when repeated failures lock an account, so a lockout caused by someone else guessing the
  password is noticed (the sign-in page itself no longer says an account is locked).
"""
from __future__ import annotations

import logging

from django.contrib.auth.hashers import check_password, make_password
from django.utils import timezone

logger = logging.getLogger(__name__)

_DUMMY_HASH: str | None = None


def spend_password_check_time(password: str) -> None:
    """Run one password hash check against a throwaway hash, so a sign-in for an unknown email costs as long as a real one."""
    global _DUMMY_HASH
    if _DUMMY_HASH is None:
        _DUMMY_HASH = make_password('not-a-real-password')
    check_password(password, _DUMMY_HASH)


def record_account_locked(user, ip_address: str | None) -> None:
    """Audit the lockout and email the owner. A failed email is logged and recorded, never raised: the lock itself already happened."""
    from apps.accounts.models import AuditLog, Company
    from apps.accounts.utils import send_template_email

    AuditLog.objects.create(
        user=user, action='account_locked', module='accounts', ip_address=ip_address,
        changes={'failed_attempts': user.failed_login_attempts, 'locked_until': user.locked_until.isoformat() if user.locked_until else None},
    )
    company = Company.objects.first()
    now = timezone.localtime()
    unlock_at = timezone.localtime(user.locked_until) if user.locked_until else now
    try:
        send_template_email(
            user.email, 'account_locked',
            {
                'employee_name': user.full_name,
                'locked_at': now.strftime('%d %b %Y, %H:%M'),
                'unlock_at': unlock_at.strftime('%d %b %Y, %H:%M'),
                'attempts': user.failed_login_attempts,
                'ip_address': ip_address or 'unknown',
                'company_name': company.company_name if company else '',
            },
            module='accounts',
        )
    except Exception:
        logger.exception('Could not send the account-locked email to user %s', user.pk)
