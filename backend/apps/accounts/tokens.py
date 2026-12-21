from __future__ import annotations

import logging

from core.access import can_manage_branch, can_manage_team
from rest_framework_simplejwt.exceptions import InvalidToken
from rest_framework_simplejwt.serializers import TokenRefreshSerializer
from rest_framework_simplejwt.settings import api_settings
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken

logger = logging.getLogger(__name__)


def _volatile_claims(user) -> dict:
    """
    Claims that can change mid-session (onboarding submitted/approved,
    assessment completed, role reassigned, an HR-side password-reset/
    forced-change flag) — factored out so both RoleBasedRefreshToken.for_user
    (login) and FreshClaimsTokenRefreshSerializer (every subsequent
    /token/refresh/) derive them the exact same way.
    frontend/proxy.ts reads these straight off the signed access token for
    its onboarding/assessment/superuser route gates — see that file's
    getOnboardingStatus/getAssessmentStatus/getCanManageTeam/getCanManageBranch/getIsSuperuser.

    `must_change_password` belongs here too: it used to be set only once in
    RoleBasedRefreshToken.for_user at login, so any HR-side fix to this flag
    (or a stale True value from before a completed password change) stayed
    frozen in an already-issued access/refresh token until the user fully
    logged out and back in — the user would keep being bounced to "change
    your password" even after the DB was already correct.
    """
    from apps.payroll.signoff import has_pending_signoff

    return {
        'onboarding_status':     user.onboarding_status,
        'requires_self_service_onboarding': user.requires_self_service_onboarding,
        'assessment_status':     user.assessment_status,
        'can_manage_team':       can_manage_team(user),
        'can_manage_branch':     can_manage_branch(user),
        'is_superuser':          user.is_superuser,
        'must_change_password':  user.must_change_password,
        # A payroll attendance sign-off is waiting on this person: proxy.ts then opens Approvals for them even without an
        # approval permission, so the sign-off email never points at a page they are kept out of.
        'has_payroll_signoff':   has_pending_signoff(user),
    }


class RoleBasedRefreshToken(RefreshToken):
    @classmethod
    def for_user(cls, user) -> RoleBasedRefreshToken:
        token = super().for_user(user)

        token['full_name']            = user.full_name
        token['email']                = user.email
        token['employee_id']          = user.employee_id or ''
        token['department']           = user.department or ''
        token['branch']               = user.branch or ''
        from core.permissions import effective_permission_codenames
        # A superuser holds every permission, and the whole list (130+ codes, about 4.1 KB) made the token cookie bigger than the 4096 bytes
        # browsers accept: they silently dropped it, so sign-in "worked" but every call then returned 401. The is_superuser claim already
        # says everything the route guard needs (proxy.ts), and the API checks permissions from the database, not from this claim.
        token['permissions'] = [] if user.is_superuser else effective_permission_codenames(user)
        for key, value in _volatile_claims(user).items():
            token[key] = value

        return token


class FreshClaimsTokenRefreshSerializer(TokenRefreshSerializer):
    """
    SimpleJWT's default refresh just copies whatever custom claims were
    already baked into the presented refresh token — with
    ROTATE_REFRESH_TOKENS=True that means onboarding_status/assessment_status/
    can_manage_team/is_superuser would otherwise stay frozen at whatever
    they were at login for the entire 7-day refresh-token lifetime, no
    matter how many times the token rotates. Since proxy.ts's route gates
    read these straight off the access token, that staleness would either
    wrongly keep bouncing an already-onboarded user back to /onboarding,
    or (going the other way) fail to promote a newly-approved/completed
    status until the user logs in again. Re-derives just these volatile
    claims from the current User row on every refresh; everything
    else (role, permissions, email, ...) is left as SimpleJWT's default
    copy-from-refresh-token behaviour, since those rarely change mid-session
    and a role/permission change already forces re-login in this app.
    """

    def validate(self, attrs):
        # Must decode the presented refresh token BEFORE calling
        # super().validate() below — with BLACKLIST_AFTER_ROTATION=True,
        # that call blacklists this exact token as a side effect, and
        # decoding it again afterward would raise (blacklisted tokens fail
        # verification), silently skipping the freshness overlay via the
        # except-and-return-data fallback below on every single refresh.
        from apps.accounts.models import User

        try:
            decoded = self.token_class(attrs['refresh'])
            user = User.objects.get(pk=decoded[api_settings.USER_ID_CLAIM])
        except Exception:
            user = None

        # A refresh must not outlive what ended the session: sign-in switched off, every session ended (a rotated refresh
        # token is not on the blacklist, so the user row decides), the person has left, or a temporary password expired.
        from apps.accounts.services_account_access import token_refusal
        if user is not None and token_refusal(user, decoded):
            raise InvalidToken('Session expired. Please log in again.')

        data = super().validate(attrs)
        if 'refresh' in data:
            # The presented token is now blacklisted. If this response never reaches the browser, the browser can still
            # present it for a short while (services_refresh_grace).
            from apps.accounts.services_refresh_grace import note_rotation
            note_rotation(RefreshToken(attrs['refresh'], verify=False))   # it passed full verification just above

        if user is None:
            # Decoding/lookup failure here shouldn't fail a refresh that
            # SimpleJWT's own validation already accepted — just skip the
            # freshness overlay and return the tokens as SimpleJWT built them.
            return data
        return _with_fresh_claims(data, user)


def _with_fresh_claims(data: dict, user) -> dict:
    """The refreshed tokens in `data` with the volatile claims re-read from `user` (see FreshClaimsTokenRefreshSerializer)."""
    fresh = _volatile_claims(user)

    access = AccessToken(data['access'])
    for key, value in fresh.items():
        access[key] = value
    data['access'] = str(access)

    if 'refresh' in data:
        new_refresh = RefreshToken(data['refresh'])
        for key, value in fresh.items():
            new_refresh[key] = value
        # Rotation resets the expiry to the full 7 days; a "Remember me"-off session keeps its short life instead.
        from apps.accounts.services_session import is_persistent, SESSION_ONLY_REFRESH_LIFETIME
        if not is_persistent(new_refresh):
            new_refresh.set_exp(lifetime=SESSION_ONLY_REFRESH_LIFETIME)
        data['refresh'] = str(new_refresh)

    return data


def reissue_within_grace(raw_token: str) -> dict | None:
    """
    New tokens for a refresh token that was rotated moments ago but whose new cookies never reached the browser, or None.

    Rotated again exactly like an ordinary refresh, with the same freshness overlay. The token is already blacklisted, so
    nothing more is blacklisted here. Every other refusal still applies (services_refresh_grace, token_refusal).
    """
    from apps.accounts.models import User
    from apps.accounts.services_account_access import token_refusal
    from apps.accounts.services_refresh_grace import recently_rotated

    token = recently_rotated(raw_token)
    if token is None:
        return None
    user = User.objects.filter(pk=token.get(api_settings.USER_ID_CLAIM)).first()
    if user is None or token_refusal(user, token):
        return None
    data = {'access': str(token.access_token)}
    token.set_jti()
    token.set_exp()
    token.set_iat()
    data['refresh'] = str(token)
    logger.info('Refresh token reused within the grace period after a lost rotation, user %s', user.pk)
    return _with_fresh_claims(data, user)
