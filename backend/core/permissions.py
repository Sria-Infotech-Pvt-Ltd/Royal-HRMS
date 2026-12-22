import contextvars

from asgiref.sync import iscoroutinefunction, markcoroutinefunction
from django.conf import settings
from django.db import connection
from django.db.models.signals import post_delete, post_save
from rest_framework.permissions import BasePermission

_SAFE_METHODS = frozenset(('GET', 'HEAD', 'OPTIONS'))


# ── Per-request role-permission memo ──────────────────────────────────────────
# A list screen used to ask the database "does this role hold X?" once per
# row (has_perm in a serializer / per-row approval check). While a read-only
# request (GET/HEAD/OPTIONS) is being handled, RequestPermissionMemoMiddleware
# turns that into one query per role: the role's codenames are loaded once
# and every later check of the same role in that request is answered from
# that set. The answer is exactly what the per-check query would return
# (the role's RolePermission rows, nothing is cached across requests).
# Outside such a request — writes, Celery tasks, management commands,
# WebSocket consumers, tests calling services directly — the memo is off and
# every check queries the database as before.
_ROLE_CODENAMES_MEMO: contextvars.ContextVar = contextvars.ContextVar('hrms_role_codenames_memo', default=None)


def role_holds(role, *codenames: str) -> bool:
    """True if `role` has a RolePermission for any of `codenames` — the same as
    role.role_permissions.filter(permission__codename__in=codenames).exists()
    (no superuser / settings.edit bypass; callers add those themselves)."""
    memo = _ROLE_CODENAMES_MEMO.get()
    if memo is None:
        return role.role_permissions.filter(permission__codename__in=codenames).exists()
    key = (getattr(connection, 'schema_name', None), role.pk)
    held = memo.get(key)
    if held is None:
        held = memo[key] = frozenset(role.role_permissions.values_list('permission__codename', flat=True))
    return not held.isdisjoint(codenames)


def _clear_role_codenames_memo(**kwargs) -> None:
    memo = _ROLE_CODENAMES_MEMO.get()
    if memo:
        memo.clear()


# A role's permissions changing in the middle of a request (not expected in a
# read-only request) drops the memo, so no later check sees the old set.
post_save.connect(_clear_role_codenames_memo, sender='accounts.RolePermission',
                  dispatch_uid='core.permissions.role_codenames_memo.save')
post_delete.connect(_clear_role_codenames_memo, sender='accounts.RolePermission',
                    dispatch_uid='core.permissions.role_codenames_memo.delete')


class RequestPermissionMemoMiddleware:
    """Enables the role-permission memo above for the duration of one
    read-only request; always off for writes and after the response.

    Sync and async capable: under ASGI (daphne) the memo is set in the
    request's own task context, which the sync view thread inherits."""

    sync_capable = True
    async_capable = True

    def __init__(self, get_response):
        self.get_response = get_response
        self._is_async = iscoroutinefunction(get_response)
        if self._is_async:
            markcoroutinefunction(self)

    def __call__(self, request):
        if self._is_async:
            return self._acall(request)
        _ROLE_CODENAMES_MEMO.set({} if request.method in _SAFE_METHODS else None)
        try:
            return self.get_response(request)
        finally:
            _ROLE_CODENAMES_MEMO.set(None)

    async def _acall(self, request):
        _ROLE_CODENAMES_MEMO.set({} if request.method in _SAFE_METHODS else None)
        try:
            return await self.get_response(request)
        finally:
            _ROLE_CODENAMES_MEMO.set(None)


def has_perm(user, codename: str) -> bool:
    """
    True if user's role carries the given permission codename.

    Single shared implementation — this used to be copy-pasted independently
    across 36 view/serializer files and had drifted into three incompatible
    behaviors: superuser-bypass checked before vs. after the role-null guard
    (so a superuser with no linked Role row passed in some views and was
    denied in others), and some copies missing the superuser bypass
    entirely. Always use this instead of redefining _has_perm locally.
    """
    if not user:
        return False
    # Superuser bypass checked BEFORE the role check — a superuser account
    # with no linked Role row must still pass; otherwise the missing-role
    # guard below would deny it first and this bypass would never run.
    if getattr(user, 'is_superuser', False):
        return True
    if not user.role:
        return False
    # Branch-restricted roles (Branch Admin: role.can_manage_branch) never get
    # company-wide DATA access. has_perm(user, 'settings.edit') is used throughout
    # the codebase as "sees every branch" (employees, attendance, leave, payroll,
    # org chart, dashboards, ...), so for these roles it answers False and every
    # such check falls back to the user's own branch. The role still holds
    # settings.edit: it keeps granting their other permissions below, and the
    # settings screens they manage check can_edit_settings() instead.
    if codename == 'settings.edit' and getattr(user.role, 'can_manage_branch', False):
        return False
    # settings.edit is this codebase's universal "sees/does everything"
    # signal — checking it here (permission-based) instead of a hardcoded
    # role name means any role actually granted settings.edit gets the same
    # bypass, and revoking it from system_admin would actually revoke it.
    return role_holds(user.role, codename, 'settings.edit')


def is_branch_restricted(user) -> bool:
    """Branch Admin-type roles (role.can_manage_branch): limited to their own
    branch's employees and data, whatever else the role holds."""
    if not user or getattr(user, 'is_superuser', False):
        return False
    role = getattr(user, 'role', None)
    return bool(role and getattr(role, 'can_manage_branch', False))


def can_edit_settings(user) -> bool:
    """May use the settings screens that require settings.edit (roles, company
    info, escalation rules, ...). Unlike has_perm(user, 'settings.edit'), this is
    True for a Branch Admin whose role holds settings.edit — it is about editing
    settings, not about seeing other branches' data."""
    if not user:
        return False
    if getattr(user, 'is_superuser', False):
        return True
    return bool(user.role and role_holds(user.role, 'settings.edit'))


class RequiresSecureTransport(BasePermission):
    """
    Rejects any request not carrying request.is_secure() == True — for
    endpoints where EVERY request inherently carries a raw biometric face
    descriptor (face registration submit/HR-register; punch verification's
    own embedding leg is conditional per-request, so it checks this itself
    inside FaceVerificationService rather than using this blanket permission).

    Exempt in local/test environments (settings.IS_LOCAL_OR_TEST_ENV — NOT
    settings.DEBUG itself, which Django's test runner force-overrides to
    False for every test run; see that setting's own comment in
    config/settings.py), mirroring the project's own
    `secure=not settings.DEBUG` cookie convention — local development runs
    over plain HTTP and must keep working; SECURE_SSL_REDIRECT already forces
    HTTPS site-wide in a real deployment (config/settings.py), so this is a
    second, explicit, per-endpoint guard rather than the only line of defense.
    """
    message = 'This action requires a secure (HTTPS) connection.'

    def has_permission(self, request, view) -> bool:
        return request.is_secure() or settings.IS_LOCAL_OR_TEST_ENV

class HasSettingsPermission(BasePermission):
    """
    Codename-based gate for settings endpoints.
    Safe methods require settings.view; mutating methods require settings.edit.
    system_admin holds both codenames directly (seeded that way) — no
    role-name special case needed or wanted; a hardcoded bypass here would
    silently stop tracking whatever role actually carries settings.edit.
    """
    message = 'You do not have permission to manage settings.'

    def has_permission(self, request, view) -> bool:
        if not (request.user and request.user.is_authenticated):
            return False
        # Superuser bypass checked BEFORE the role check — a superuser
        # account with no linked Role row (e.g. created outside the normal
        # create_superuser flow) must still pass; otherwise the missing-role
        # guard below would deny it first and this bypass would never
        # actually run for that account.
        if request.user.is_superuser:
            return True
        if not request.user.role:
            return False
        codename = 'settings.view' if request.method in _SAFE_METHODS else 'settings.edit'
        return role_holds(request.user.role, codename)


class HasCompletedOnboarding(BasePermission):
    """
    Blocks employee-portal resources (employee dashboard, leave, etc.) until
    the user has finished onboarding and cleared all assigned assessments.

    This mirrors the redirect gate in the Next.js proxy, so a direct API
    call cannot bypass it. HR and system_admin roles are exempt — they do
    not go through the onboarding/assessment flow themselves.
    """
    message = 'Complete onboarding and your assigned assessments before accessing this resource.'

    def has_permission(self, request, view) -> bool:
        user = request.user
        if not (user and user.is_authenticated):
            return False
        # Superusers, anyone holding employees.view (system_admin, branch_admin,
        # HR — every admin-tier role) and managers are exempt from onboarding:
        # they're never a new hire going through this flow themselves. The same
        # rule is used by the request-wide gate (core/onboarding_gate.py).
        from core.onboarding_gate import onboarding_gate_exempt
        if onboarding_gate_exempt(user):
            return True
        if user.onboarding_status != user.ONBOARDING_COMPLETE:
            return False
        if user.assessment_status == user.ASSESSMENT_PENDING:
            return False
        return True
