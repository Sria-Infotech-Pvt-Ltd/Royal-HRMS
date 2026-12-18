from rest_framework_simplejwt.authentication import JWTAuthentication as _JWTAuthentication


class CookieJWTAuthentication(_JWTAuthentication):
    """
    Authenticates via two sources in priority order:
    1. httpOnly cookie 'royal_access_token' — web browsers
    2. Authorization: Bearer <token> header — Flutter mobile
    """

    def authenticate(self, request):
        # 1. Cookie (web browsers — token is never readable by JS)
        raw_token = request.COOKIES.get('royal_access_token')

        # 2. Authorization header (Flutter mobile — no cookie support)
        if not raw_token:
            auth_header = request.META.get('HTTP_AUTHORIZATION', '')
            if auth_header.startswith('Bearer '):
                raw_token = auth_header[len('Bearer '):]

        if not raw_token:
            return None

        try:
            validated = self.get_validated_token(raw_token.encode())
            user = self.get_user(validated)
        except Exception:
            return None

        # Not yet approved by HR: only the onboarding portal's own endpoints
        # (core/onboarding_gate.py). Checked here so it covers every API,
        # whichever view, client (web or mobile) or token source.
        # Separated / deactivated-then-reactivated accounts: treated as signed out on every
        # API, whatever the client (see apps/accounts/account_access.py) — the same way an
        # inactive account already is just above, so public endpoints (login) still work
        # with a stale cookie and protected ones answer 401.
        from apps.accounts.account_access import employment_block, token_revoked
        if token_revoked(user, validated) or employment_block(user):
            return None

        from core.onboarding_gate import enforce_onboarding_gate
        enforce_onboarding_gate(user, request.path)
        return user, validated
