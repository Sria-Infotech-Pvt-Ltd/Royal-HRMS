from rest_framework.throttling import AnonRateThrottle, SimpleRateThrottle, UserRateThrottle


class LoginRateThrottle(AnonRateThrottle):
    scope = 'login'


class ExternalAPIKeyThrottle(SimpleRateThrottle):
    """
    Keyed by the caller's own API key (request.auth, set by
    ExternalAPIKeyAuthentication), not by IP — an AnonRateThrottle would
    lump every external system in together under whatever anon bucket
    their shared IP happens to hit, and would also mix them in with real
    anonymous traffic (forgot-password attempts, etc.) hitting from the
    same address.
    """
    scope = 'external_api'

    def get_cache_key(self, request, view):
        api_key = getattr(request, 'auth', None)
        if api_key is None:
            return None  # unauthenticated request — let authentication itself reject it
        return self.cache_format % {'scope': self.scope, 'ident': str(api_key.pk)}


class ForgotPasswordRateThrottle(AnonRateThrottle):
    scope = 'forgot_password'


class ResetPasswordRateThrottle(AnonRateThrottle):
    scope = 'reset_password'


class OTPVerifyRateThrottle(AnonRateThrottle):
    scope = 'otp_verify'


class ResendInviteRateThrottle(UserRateThrottle):
    """Keyed by the admin resending, not IP — ResendInviteView is
    authenticated, so AnonRateThrottle (IP-keyed) would be the wrong base:
    it would let one admin's resends count against every other admin
    sharing an office network, and barely limit a single admin at all."""
    scope = 'resend_invite'


class ExternalWebhookThrottle(ExternalAPIKeyThrottle):
    """Same per-key bucketing as ExternalAPIKeyThrottle, but its own (higher) rate and counter: one project change
    pushes once per affected employee, so a burst from a big project would otherwise eat the polling budget of the
    read-only employees API (shared 'external_api' scope) and get the rest of the burst answered with 429."""
    scope = 'external_webhook'


class AccountAdministrationRateThrottle(UserRateThrottle):
    """Disabling or enabling sign-in, per administrator. The rate lives here, not in settings, so it ships with the view."""
    scope = 'account_administration'
    rate = '30/hour'


class EmployeeExportRateThrottle(UserRateThrottle):
    """Excel files of employee data, per person: far more than anyone needs in an hour, far fewer than a scripted scrape."""
    scope = 'employee_export'
    rate = '60/hour'


class ConfirmationRateThrottle(UserRateThrottle):
    """Applying a confirmation or resending its letters, per person: each call can give out an ID, a salary or an e-mail."""
    scope = 'confirmation'
    rate = '120/hour'


class EmploymentChangeRateThrottle(UserRateThrottle):
    """Name corrections and employment changes, per person: more than HR makes in an hour, far fewer than a script would."""
    scope = 'employment_change'
    rate = '120/hour'


class ConfirmationPreviewRateThrottle(UserRateThrottle):
    """The live salary breakup is recalculated while somebody types, and each document preview draws a PDF."""
    scope = 'confirmation_preview'
    rate = '600/hour'


class AdminPasswordResetRateThrottle(UserRateThrottle):
    """Resetting another person's password, per administrator: a burst of resets is a takeover pattern, not routine HR work."""
    scope = 'admin_password_reset'
    rate = '20/hour'


class DocumentReadingRateThrottle(UserRateThrottle):
    """Reading an uploaded identity document takes the server seconds of work, so it is limited per person."""
    scope = 'document_reading'
    rate = '60/hour'


class OwnDetailsRateThrottle(UserRateThrottle):
    """Saving one's own government IDs and bank details: a handful of tries a day is normal, and each change reaches HR."""
    scope = 'own_details'
    rate = '20/hour'


class OwnDocumentsRateThrottle(UserRateThrottle):
    """Correcting one's own documents, counted apart from the details above: fixing many documents must not block a bank correction."""
    scope = 'own_documents'
    rate = '40/hour'
