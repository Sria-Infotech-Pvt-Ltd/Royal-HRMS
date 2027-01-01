"""Disabling and enabling an employee's account, kept apart from employment.

`is_active=False` means the person has left. Disabling a current employee (`User.login_disabled`) is different: they keep their
employment, their seat and every record, but nothing runs for them until the account is enabled again:
  - they cannot sign in, refresh a session, use an access token they already hold, open a live socket or receive a one-time code
    (views/auth.py, authentication.py, tokens.py, ws_auth.py);
  - they are left out of payroll, attendance, leave credit, notices, pickers, approvals, headcount and the Project Budgeting employee
    list. The rule is User.is_available, in a query `is_active=True, login_disabled=False`;
  - the people they lead report to the next head up (_team_and_leave_follow).
Final wages are the one exception: an approved last working day inside the pay period is still paid (services_payroll_status).

A temporary password an administrator gives someone (views_reset_password) is a second state kept here: it expires after
TEMPORARY_PASSWORD_VALIDITY_HOURS, and until the person chooses their own password only the change-password screen is open.
"""
from __future__ import annotations

import logging
from datetime import date

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.accounts.models import AuditLog, OTPVerification, PasswordResetToken, User

logger = logging.getLogger(__name__)

DISABLED_MESSAGE = 'Your account has been disabled. Please contact your HR administrator.'
TEMPORARY_PASSWORD_EXPIRED_MESSAGE = 'Your temporary password has expired. Please contact your HR administrator.'
CHANGE_TEMPORARY_PASSWORD_FIRST = 'Please change your temporary password before continuing.'
TEMPORARY_PASSWORD_VALIDITY_HOURS = 24
REASON_MAX_LENGTH = 500

ACCESS_ENABLED = 'enabled'
ACCESS_DISABLED = 'disabled'
ACCESS_VALUES = (ACCESS_ENABLED, ACCESS_DISABLED)

# What a person signed in with a temporary password may still call (URL names): the change itself, signing out, and
# reading their own profile and theme, which the change-password screen's shell loads.
_OPEN_WITH_TEMPORARY_PASSWORD = frozenset({'change-password', 'logout', 'my-profile', 'my-theme'})


class AccountAccessError(Exception):
    """An account action that cannot go ahead: `message` is safe to show, `status` is the HTTP status to answer with."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.message = message
        self.status = status


# ── Checks on every token ─────────────────────────────────────────────────────────────────────────────────────────────────

def issued_before_revocation(user: User, issued_at) -> bool:
    """True when a token issued at `issued_at` (epoch seconds) predates the last sign-out of every session of this user."""
    revoked = user.sessions_revoked_at
    return revoked is not None and int(issued_at or 0) < int(revoked.timestamp())


def token_refusal(user: User, token) -> str | None:
    """Why a token (access or refresh) of `user` must not be honoured, or None. Reads only the user row already loaded."""
    if not user.is_active:
        return 'inactive'
    if user.login_disabled:
        return 'disabled'
    if issued_before_revocation(user, token.get('iat')):
        return 'revoked'
    if temporary_password_expired(user):
        return 'temporary_password_expired'
    return None


def temporary_password_expired(user: User) -> bool:
    expires = user.temporary_password_expires_at
    return expires is not None and expires <= timezone.now()


def blocked_until_password_change(user: User, request) -> bool:
    """True when `user` signed in with a temporary password and `request` is not one of the few calls still open to them."""
    if user.temporary_password_expires_at is None:
        return False
    match = getattr(request, 'resolver_match', None)
    return getattr(match, 'url_name', None) not in _OPEN_WITH_TEMPORARY_PASSWORD


# ── Directory status ─────────────────────────────────────────────────────────────────────────────────────────────────────

def account_access(user: User) -> str:
    """Enabled or disabled sign-in. Disabled covers an administrator switching it off and a person who has left (no access
    either way); employment status itself is reported separately and never derived from this."""
    return ACCESS_DISABLED if (user.login_disabled or not user.is_active) else ACCESS_ENABLED


def account_access_q(value: str) -> Q:
    if value == ACCESS_DISABLED:
        return Q(login_disabled=True) | Q(is_active=False)
    if value == ACCESS_ENABLED:
        return Q(login_disabled=False, is_active=True)
    raise ValueError(f'Unknown account access value: {value}')


# ── Who may act on whose account ─────────────────────────────────────────────────────────────────────────────────────────

def can_manage_accounts(user: User) -> bool:
    """Acting on ANOTHER person's sign-in is an administrator action: the dedicated permission alone is not trusted (it was
    once found on the plain employee role), so the actor must also be able to edit employee records."""
    from core.permissions import has_perm

    return has_perm(user, 'employees.reset_password') and has_perm(user, 'employees.edit')


HIGHER_ACCESS_MESSAGE = 'You cannot manage the account of someone who holds access you do not have.'


def holds_access_actor_lacks(actor: User, target: User) -> bool:
    """True when `target` holds a sensitive permission `actor` does not (a superuser lacks nothing)."""
    from apps.accounts.services_access_guards import SENSITIVE_PERMISSIONS
    from core.permissions import effective_permission_codenames

    if actor.is_superuser:
        return False
    target_sensitive = set(effective_permission_codenames(target)) & SENSITIVE_PERMISSIONS
    return bool(target_sensitive and target_sensitive - set(effective_permission_codenames(actor)))


def account_action_refusal(actor: User, target: User) -> AccountAccessError | None:
    """Why `actor` may not disable or enable `target`'s sign-in, or None when allowed."""
    from apps.accounts.views.shared import _employee_out_of_branch_scope

    if not can_manage_accounts(actor):
        return AccountAccessError('You do not have permission to manage employee accounts.', 403)
    if _employee_out_of_branch_scope(actor, target):
        return AccountAccessError('Employee not found.', 404)   # same answer as a missing employee
    if target.is_superuser and not actor.is_superuser:
        return AccountAccessError('Only a full-access administrator can manage this account.', 403)
    if holds_access_actor_lacks(actor, target):
        return AccountAccessError(HIGHER_ACCESS_MESSAGE, 403)
    return None


def _is_last_full_access_admin(target: User) -> bool:
    from core.access import users_with_permission
    from core.permissions import has_perm

    if not (target.is_superuser or has_perm(target, 'settings.edit')):
        return False
    others = (
        User.objects.filter(Q(is_superuser=True) | users_with_permission('settings.edit'), is_active=True, login_disabled=False)
        .exclude(pk=target.pk)
    )
    return not others.exists()


def clean_reason(raw) -> str:
    reason = ' '.join(str(raw or '').split())
    if not reason:
        raise AccountAccessError('Please give a reason.')
    if len(reason) > REASON_MAX_LENGTH:
        raise AccountAccessError(f'Keep the reason under {REASON_MAX_LENGTH} characters.')
    return reason


# ── Disable and enable ───────────────────────────────────────────────────────────────────────────────────────────────────

def end_access(user: User) -> dict:
    """Ends everything the account could still use: every session (database-backed, so rotated refresh tokens too), and
    every unused password-reset link and one-time code. Expired, not deleted, so the records stay."""
    from apps.accounts.services_sessions import end_sessions_now

    import time
    from datetime import datetime, timezone as dt_timezone

    now = timezone.now()
    sessions = end_sessions_now([user.pk])
    # Token times are whole seconds: revoke up to the start of the next second, so a session opened in this very second does
    # not come back if the account is enabled again. Nobody can sign in while disabled, so this costs nothing.
    User.objects.filter(pk=user.pk).update(
        sessions_revoked_at=datetime.fromtimestamp(int(time.time()) + 1, tz=dt_timezone.utc),
    )
    links = PasswordResetToken.objects.filter(user=user, is_used=False, expires_at__gt=now).update(expires_at=now)
    codes = OTPVerification.objects.filter(user=user, is_used=False, expires_at__gt=now).update(expires_at=now)
    return {'sessions_ended': sessions, 'reset_links_expired': links, 'codes_expired': codes}


def disable_login(target: User, actor: User, reason, ip_address=None) -> User:
    reason = clean_reason(reason)
    if target.pk == actor.pk:
        raise AccountAccessError('You cannot disable your own account.')
    with transaction.atomic():
        target = User.objects.select_for_update().get(pk=target.pk)
        if not target.is_active:
            raise AccountAccessError('This employee has left; their sign-in already ended with their employment.', 409)
        if target.login_disabled:
            raise AccountAccessError('This account is already disabled.', 409)
        if _is_last_full_access_admin(target):
            raise AccountAccessError('You cannot disable the only administrator with full access.', 409)
        target.login_disabled = True
        target.login_disabled_reason = reason
        target.login_disabled_at = timezone.now()
        target.login_disabled_by = actor
        target.save(update_fields=['login_disabled', 'login_disabled_reason', 'login_disabled_at', 'login_disabled_by', 'updated_at'])
        ended = end_access(target)
        _audit(actor, target, 'employee_account_disabled', ip_address, {
            'account_access': {'from': ACCESS_ENABLED, 'to': ACCESS_DISABLED}, 'reason': reason, **ended,
        })
        transaction.on_commit(lambda: _team_and_leave_follow(target, None))
    return target


def enable_login(target: User, actor: User, reason, ip_address=None) -> User:
    reason = clean_reason(reason)
    with transaction.atomic():
        target = User.objects.select_for_update().get(pk=target.pk)
        if not target.login_disabled:
            raise AccountAccessError('This account is already enabled.', 409)
        disabled_at = target.login_disabled_at
        previous = {'disabled_at': target.login_disabled_at.isoformat() if target.login_disabled_at else None,
                    'disabled_reason': target.login_disabled_reason}
        target.login_disabled = False
        target.login_disabled_reason = ''
        target.login_disabled_at = None
        target.login_disabled_by = None
        # Sessions ended while disabled stay ended (sessions_revoked_at is kept): the person signs in afresh.
        target.save(update_fields=['login_disabled', 'login_disabled_reason', 'login_disabled_at', 'login_disabled_by', 'updated_at'])
        _audit(actor, target, 'employee_account_enabled', ip_address, {
            'account_access': {'from': ACCESS_DISABLED, 'to': ACCESS_ENABLED}, 'reason': reason, 'previous': previous,
        })
        transaction.on_commit(lambda: _team_and_leave_follow(target, timezone.localdate(disabled_at) if disabled_at else None))
    return target


def _team_and_leave_follow(target: User, disabled_on: date | None) -> None:
    """What follows once the switch is saved: the team's manager and, for an account enabled again (`disabled_on` is set), a yearly leave
    credit it missed. A failure here is logged; it never undoes the switch."""
    from apps.accounts.services_org_chart_managers import resync_team_of
    from apps.hrms.services_annual_leave import restore_annual_leave

    try:
        with transaction.atomic():
            resync_team_of(target)
            if disabled_on is not None:
                restore_annual_leave(target, disabled_on, timezone.localdate())
    except Exception:
        logger.exception('The team or leave credit of account %s could not be brought in line', target.pk)


def last_enabled_on(user: User) -> date | None:
    """The day a disabled account was last enabled again: the days before it are not absences."""
    entry = AuditLog.objects.filter(action='employee_account_enabled', object_id=str(user.pk)).order_by('-created_at').first()
    return timezone.localdate(entry.created_at) if entry else None


def _audit(actor: User, target: User, action: str, ip_address, changes: dict) -> None:
    """Module 'employees' with the employee's id, so the entry shows in the employee record's audit trail."""
    AuditLog.objects.create(
        user=actor, action=action, module='employees', object_id=str(target.pk), changes=changes,
        branch=target.branch or '', ip_address=ip_address,
    )


def access_details(target: User) -> dict:
    """The disable record, for people who may manage accounts (the employee record shows it to them)."""
    disabled_by = target.login_disabled_by
    return {
        'login_disabled': target.login_disabled,
        'login_disabled_reason': target.login_disabled_reason if target.login_disabled else '',
        'login_disabled_at': target.login_disabled_at,
        'login_disabled_by_name': (disabled_by.full_name or disabled_by.email) if disabled_by else None,
        'temporary_password_pending': target.temporary_password_expires_at is not None,
    }
