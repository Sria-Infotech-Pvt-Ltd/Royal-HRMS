"""An administrator setting another person's password: Employees > Actions > Change Password
(views_admin_change_password).

The new password is checked against the password rules, hashed by Django, and never stored in plain text, e-mailed or
logged. It is the employee's own (not temporary, no change at the next sign-in); the old password stops working and every
session, refresh token, unused reset link and one-time code of the employee ends. The employee is e-mailed that it changed.
The administrator "Reset Password" action (temporary password or e-mailed link) was removed on 14 Dec 2026.
"""
from __future__ import annotations

import logging

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.utils import timezone

from apps.accounts.models import Company, OTPVerification, PasswordResetToken, User
from apps.accounts.services_account_access import AccountAccessError

logger = logging.getLogger(__name__)


def check_new_password(user: User, password, confirm, missing: str = 'Enter a new password.') -> str:
    """The password and its confirmation, checked against the installation's password rules (Django validators)."""
    password = str(password or '')
    if not password:
        raise AccountAccessError(missing)
    if password != str(confirm or ''):
        raise AccountAccessError('The two passwords do not match.')
    try:
        validate_password(password, user=user)
    except ValidationError as exc:
        raise AccountAccessError(' '.join(exc.messages)) from exc
    return password


def _end_reset_access(target: User) -> dict:
    """Ends every session (database-backed) and every unused password-reset link and one-time code. Activation and onboarding
    links are left alone: a person who has not activated yet still uses their invite."""
    from apps.accounts.services_sessions import end_sessions_now

    now = timezone.now()
    sessions = end_sessions_now([target.pk])
    links = PasswordResetToken.objects.filter(
        user=target, purpose=PasswordResetToken.PURPOSE_RESET, is_used=False, expires_at__gt=now,
    ).update(expires_at=now)
    codes = OTPVerification.objects.filter(user=target, is_used=False, expires_at__gt=now).update(expires_at=now)
    return {'sessions_ended': sessions, 'reset_links_expired': links, 'codes_expired': codes}


def set_password_by_admin(target: User, password: str) -> dict:
    """Change Password (Employees > Actions): the administrator's chosen password becomes the employee's own. It works at once
    on web and mobile, is not temporary and is not changed at the next sign-in. The old password stops working (its hash is
    replaced), and every session and refresh token ends (_end_reset_access). Sign-in access (login_disabled) is untouched."""
    target.set_password(password)
    target.must_change_password = False
    target.temporary_password_expires_at = None
    target.failed_login_attempts = 0
    target.locked_until = None
    target.save(update_fields=[
        'password', 'must_change_password', 'temporary_password_expires_at', 'failed_login_attempts', 'locked_until', 'updated_at',
    ])
    return _end_reset_access(target)


def send_password_changed_email(target: User, actor: User) -> bool:
    """Tells the employee an administrator changed their password, and when. The password is never e-mailed: a mailbox keeps
    it readable for as long as the message exists (the reason 0213 took it out of the reset e-mail)."""
    from apps.accounts.utils import send_template_email

    company = Company.objects.first()
    try:
        send_template_email(
            recipient_email=target.email,
            template_name='password_changed_by_admin',
            context={
                'employee_name': target.full_name or target.email,
                'changed_at': timezone.localtime().strftime('%d %b %Y, %I:%M %p'),
                'company_name': company.company_name if company else '',
            },
            module='accounts',
            triggered_by=actor,
        )
    except Exception:
        logger.exception('Failed to send the password-changed email for user %s', target.pk)
        return False
    return True
