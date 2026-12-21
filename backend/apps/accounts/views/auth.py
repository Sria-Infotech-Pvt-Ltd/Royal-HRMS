
from __future__ import annotations

from core.access import can_manage_branch, can_manage_team
import csv
import io
import logging

import jwt

import os
import re
import secrets
import string
from collections import defaultdict
from datetime import date, datetime, timedelta

import requests as http_req

PHONE_RE = re.compile(r'^(?:\+?91)?\d{10}$')
_PHONE_FORMAT_CHARS_RE = re.compile(r'[\s\-()./]')
NAME_RE = re.compile(r"^[A-Za-z0-9]+(?:[ '\-][A-Za-z0-9]+)*$")
EMAIL_RE = re.compile(
    r'^[A-Za-z0-9][A-Za-z0-9._%+-]*@[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?'
    r'(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?)+$'
)


def _is_valid_phone(raw: str) -> bool:
    """True if raw is a 10-digit number, with formatting (spaces/-/()/. /) and
    an optional +91/91 prefix stripped out first."""
    return bool(PHONE_RE.match(_PHONE_FORMAT_CHARS_RE.sub('', raw)))

from django.conf import settings
from django.core import signing
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.http import HttpResponse, StreamingHttpResponse
from django.db.models.deletion import ProtectedError
from django.db.models import Count, Exists, F, Max, OuterRef, Q
from django.utils import timezone
from rest_framework import status
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import AllowAny, BasePermission, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from core.file_validation import validate_file_content as _validate_file_content
from core.pagination import paginate, paginated_data
from core.permissions import HasSettingsPermission, effective_permission_codenames, has_perm as _has_perm
from core.responses import error, first_error, get_client_ip, success
from core.template_context import (
    candidate_context as _candidate_template_context,
    expense_context as _expense_template_context,
    leave_request_context as _leave_request_template_context,
    universal_context as _universal_template_context,
)
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.authentication import JWTAuthentication   


from apps.accounts.models import (
    ApprovalWorkflowRule,
    AuditLog,
    Company,
    CompanyDirector,
    CompanyGSTRegistration,
    Document,
    EmailTemplate,
    EmailTemplateAttachment,
    EmailTemplateCategory,
    EmployeeApprovalOverride,
    EmployeeCodeSettings,
    HireAction,
    JobTemplate,
    OnboardingFieldConfig,
    OnboardingSection,
    OrgUnit,
    OTPVerification,
    PasswordResetToken,
    Permission,
    Placement,
    Position,
    PromotionRecord,
    SMTPSettings,
    User,
)
from apps.accounts.serializers import (
    ApprovalWorkflowRuleUpdateSerializer,
    AuditLogSerializer,
    ChangePasswordSerializer,
    CompanyDirectorSerializer,
    CompanyGSTRegistrationSerializer,
    CompanySerializer,
    DocumentSerializer,
    EmailTemplateAttachmentSerializer,
    EmailTemplateCategorySerializer,
    EmailTemplatePreviewSerializer,
    EmailTemplateSerializer,
    EmployeeBulkImportRowSerializer,
    EmployeeCodeSettingsSerializer,
    ForgotPasswordSerializer,
    JobTemplateSerializer,
    LoginSerializer,
    OrgUnitSerializer,
    PermissionSerializer,
    PlacementSerializer,
    PositionSerializer,
    ResetPasswordSerializer,
    SMTPSettingsSerializer,
    SMTPTestSerializer,
    VerifyOTPSerializer,
)
from apps.accounts.services_placement import assign_position, sync_from_position
from apps.accounts.throttles import ForgotPasswordRateThrottle, LoginRateThrottle, OTPVerifyRateThrottle, ResetPasswordRateThrottle
from apps.accounts.tokens import FreshClaimsTokenRefreshSerializer, RoleBasedRefreshToken
from apps.accounts.utils import send_otp_email, send_template_email, send_test_email

logger = logging.getLogger(__name__)

from apps.accounts.views.shared import *  # noqa: F401,F403












# ─── Custom permissions ────────────────────────────────────────────────────────
# (CanManageRoles lives in shared.py — used across auth/roles/smtp/email
# templates/employees_actions/approval_workflow, not just here.)



# ─── Authentication ────────────────────────────────────────────────────────────

class LoginView(APIView):
    permission_classes      = [AllowAny]
    authentication_classes  = []
    throttle_classes        = [LoginRateThrottle]

    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        if not serializer.is_valid():
            return error(first_error(serializer.errors), data=serializer.errors)

        email    = serializer.validated_data['email']
        password = serializer.validated_data['password']

        return self._authenticate(request, email, password, serializer.validated_data['remember_me'])

    def _authenticate(self, request, email, password, remember_me=True):
        from apps.accounts.services_login_security import record_account_locked, spend_password_check_time

        # Unknown email, wrong password and a locked account all get the same answer in about the same time, so this form cannot be
        # used to learn which addresses have accounts. The owner of a locked account is told by email (record_account_locked).
        invalid = error('Invalid email or password.', http_status=status.HTTP_401_UNAUTHORIZED)
        user = User.objects.filter(email__iexact=email).first()
        if user is None:
            spend_password_check_time(password)
            return invalid

        if user.is_locked():
            spend_password_check_time(password)  # a locked account never has its real password checked
            ip = get_client_ip(request)
            logger.warning('Sign-in refused for locked user %s from %s', user.pk, ip)
            AuditLog.objects.create(user=user, action='login_refused_locked', module='accounts', ip_address=ip)
            return invalid

        if not user.check_password(password):
            was_locked = user.locked_until is not None
            user.increment_failed_login()
            ip = get_client_ip(request)
            logger.warning('Failed login attempt for user %s from %s (attempt %d)', user.pk, ip, user.failed_login_attempts)
            AuditLog.objects.create(user=user, action='login_failed', module='accounts', ip_address=ip,
                                    changes={'attempt': user.failed_login_attempts})
            if not was_locked and user.locked_until is not None and user.is_active:   # no email to a former employee
                record_account_locked(user, ip)
            return invalid

        if not user.is_active:
            # Only someone who knows the password learns the account is deactivated.
            return error(
                'Your account has been deactivated. Please contact the administrator.',
                http_status=status.HTTP_403_FORBIDDEN,
            )

        # Sign-in switched off by an administrator (employment unchanged), and an administrator's temporary password past its
        # expiry: told only after the right password, like a deactivated account above.
        from apps.accounts.services_account_access import (
            DISABLED_MESSAGE, TEMPORARY_PASSWORD_EXPIRED_MESSAGE, temporary_password_expired,
        )
        if user.login_disabled:
            AuditLog.objects.create(user=user, action='login_refused_disabled', module='accounts', ip_address=get_client_ip(request))
            return error(DISABLED_MESSAGE, http_status=status.HTTP_403_FORBIDDEN)
        if temporary_password_expired(user):
            return error(TEMPORARY_PASSWORD_EXPIRED_MESSAGE, http_status=status.HTTP_403_FORBIDDEN)

        ip = get_client_ip(request)
        user.reset_failed_login(ip_address=ip)
        from apps.accounts.services_onboarding import on_first_login
        on_first_login(user)

        refresh = RoleBasedRefreshToken.for_user(user)
        from apps.accounts.services_session import apply_remember_choice
        apply_remember_choice(refresh, remember_me)

        AuditLog.objects.create(
            user=user, action='login', module='accounts', ip_address=ip,
        )
        logger.info('User %s logged in from %s', user.pk, ip)

        from apps.accounts.services_session import login_user_payload, set_auth_cookies
        resp = success('Login successful.', data={'user': login_user_payload(user)})
        set_auth_cookies(resp, refresh, request)
        if settings.DEBUG:
            for name, morsel in resp.cookies.items():
                attrs = '; '.join(filter(None, [
                    f'Max-Age={morsel["max-age"]}',
                    f'Path={morsel["path"]}',
                    f'Domain={morsel["domain"]}' if morsel['domain'] else 'Domain=(not set)',
                    'Secure' if morsel['secure'] else 'Secure=(not set)',
                    'HttpOnly' if morsel['httponly'] else None,
                    f'SameSite={morsel["samesite"]}' if morsel['samesite'] else None,
                ]))
                logger.debug('[cookie-debug] Set-Cookie: %s=[token]; %s', name, attrs)
        return resp


REFRESH_REJECTED_NO_COOKIE = 'no_refresh_cookie'


def _refresh_rejection_reason(refresh_str: str) -> str:
    """
    A safe, fixed reason code for a refused refresh, for the log only (never the token, the user or the error text):
    `already_rotated` = the token was used (or signed out) before, which is what a second tab or a lost response looks like;
    `expired`; `invalid` = malformed, wrong signature or any other failure. Called only after the refresh already failed, so
    it has no side effects.
    """
    try:
        RefreshToken(refresh_str)
    except TokenError as exc:
        if 'blacklisted' in str(exc).lower():
            return 'already_rotated'
        # SimpleJWT words an expired token and a forged one alike, so check the signature on its own with expiry ignored.
        try:
            from rest_framework_simplejwt.state import token_backend as backend
            jwt.decode(refresh_str, backend.get_verifying_key(refresh_str), algorithms=[backend.algorithm],
                       options={'verify_exp': False})
            return 'expired'
        except Exception:   # a logging helper must never turn a clean 401 into a 500
            return 'invalid'
    return 'invalid'


class TokenRefreshAPIView(APIView):
    """Silent token refresh. Reads the httpOnly refresh cookie → sets new httpOnly cookies."""
    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        from apps.accounts.services_session import REFRESH_COOKIE
        refresh_str = (
            request.COOKIES.get(REFRESH_COOKIE)
            or request.data.get('refresh')
        )
        if not refresh_str:
            logger.warning('Token refresh rejected: reason=%s', REFRESH_REJECTED_NO_COOKIE)
            return error('Session expired. Please log in again.', http_status=status.HTTP_401_UNAUTHORIZED)

        serializer = FreshClaimsTokenRefreshSerializer(data={'refresh': refresh_str})
        try:
            serializer.is_valid(raise_exception=True)
            validated = serializer.validated_data
        except (TokenError, InvalidToken):
<<<<<<< HEAD
            logger.warning('Token refresh rejected: reason=%s', _refresh_rejection_reason(refresh_str))
            return error('Token is invalid or expired.', http_status=status.HTTP_401_UNAUTHORIZED)
=======
            # Rotated moments ago but the new cookies never arrived (a reload mid-refresh): accepted for a short while.
            from apps.accounts.tokens import reissue_within_grace
            validated = reissue_within_grace(refresh_str)
            if validated is None:
                return error('Token is invalid or expired.', http_status=status.HTTP_401_UNAUTHORIZED)
>>>>>>> origin/New-AI
        from apps.accounts.services_session import is_persistent, set_access_cookie, set_refresh_cookie
        # Keep the "Remember me" choice: a session-only sign-in must not turn into a 7-day cookie when it refreshes.
        # The rotated refresh token carries the claim; without rotation, the presented token still does.
        persistent = is_persistent(RefreshToken(validated.get('refresh', refresh_str), verify=False))
        resp = success('Token refreshed successfully.', data={})
        set_access_cookie(resp, validated['access'], persistent)
        if 'refresh' in validated:
            set_refresh_cookie(resp, validated['refresh'], persistent)
        return resp


class LogoutView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        from apps.accounts.services_session import REFRESH_COOKIE, delete_auth_cookies
        refresh_str = request.COOKIES.get(REFRESH_COOKIE)
        if refresh_str:
            from apps.accounts.services_refresh_grace import forget_rotation
            forget_rotation(refresh_str)   # a signed-out token gets no grace period either
            try:
                RefreshToken(refresh_str).blacklist()
            except TokenError:
                pass  # Already expired — proceed with logout

        AuditLog.objects.create(
            user=request.user, action='logout', module='accounts',
            ip_address=get_client_ip(request),
        )
        logger.info('User %s logged out', request.user.pk)
        # Smart Geo Attendance: signing out ends the durable device authorization too (no-op for anyone without a device).
        from apps.auto_attendance.services.device_lifecycle import suspend_for_session_end
        suspend_for_session_end([request.user.pk])
        resp = success('Logged out successfully.')
        delete_auth_cookies(request, resp)
        return resp


class ForgotPasswordView(APIView):
    permission_classes = [AllowAny]
    throttle_classes   = [ForgotPasswordRateThrottle]

    def post(self, request):
        serializer = ForgotPasswordSerializer(data=request.data)
        if not serializer.is_valid():
            return error(first_error(serializer.errors), data=serializer.errors)

        email = serializer.validated_data['email']

        return self._send_otp(email)

    def _send_otp(self, email):
        # A disabled sign-in gets no code: it is answered exactly like an unknown address.
        user = User.objects.filter(email__iexact=email, is_active=True, login_disabled=False).first()
        if not user:
            # Same response regardless of whether the account exists, to
            # prevent attackers from enumerating registered email addresses
            # within a company they've already correctly identified.
            return success('OTP sent to your email address. It is valid for 10 minutes.')

        # A code asked for a moment ago is still on its way. Issuing another would cancel it, and the person would then type the
        # code from the email they are looking at into a form that now expects a different one. Answer the same as a fresh send.
        cooldown = timedelta(seconds=getattr(settings, 'OTP_RESEND_COOLDOWN_SECONDS', 60))
        if OTPVerification.objects.filter(user=user, is_used=False, created_at__gte=timezone.now() - cooldown).exists():
            logger.info('OTP requested again within the cooldown for user %s: keeping the code already sent', user.pk)
            return success('OTP sent to your email address. It is valid for 10 minutes.')

        # A failure below is logged for the administrator, but the caller gets the same answer as for an unknown email: an error
        # that only real accounts can reach would tell an outsider which addresses exist.
        try:
            otp_record, plain_otp = OTPVerification.create_for_user(user)
        except Exception:
            logger.exception('Failed to create OTP for user %s', user.pk)
            return success('OTP sent to your email address. It is valid for 10 minutes.')

        try:
            send_otp_email(user.email, plain_otp, user.full_name)
        except Exception:
            # No email went out, so this code is useless: free the cooldown so the person's next try sends a fresh one.
            OTPVerification.objects.filter(pk=otp_record.pk).update(is_used=True)
            logger.exception('Failed to send OTP email to user %s', user.pk)
            return success('OTP sent to your email address. It is valid for 10 minutes.')

        logger.info('OTP sent to user %s', user.pk)
        return success('OTP sent to your email address. It is valid for 10 minutes.')


class VerifyOTPView(APIView):
    permission_classes = [AllowAny]
    throttle_classes   = [OTPVerifyRateThrottle]

    def post(self, request):
        serializer = VerifyOTPSerializer(data=request.data)
        if not serializer.is_valid():
            return error(first_error(serializer.errors), data=serializer.errors)

        email     = serializer.validated_data['email']
        otp_input = serializer.validated_data['otp']

        return self._verify(email, otp_input)

    def _verify(self, email, otp_input):
        try:
            user = User.objects.get(email__iexact=email, is_active=True, login_disabled=False)
        except User.DoesNotExist:
            # Same answer as a real account with no code pending, so this step cannot be used to test which emails exist.
            return error('No OTP found. Please request a new OTP.')

        otp_obj = (
            OTPVerification.objects
                           .filter(user=user, is_used=False)
                           .order_by('-created_at')
                           .first()
        )

        if not otp_obj:
            return error('No OTP found. Please request a new OTP.')

        # Increment attempts atomically BEFORE verifying to prevent brute-force.
        OTPVerification.objects.filter(pk=otp_obj.pk).update(
            attempts=F('attempts') + 1
        )
        otp_obj.refresh_from_db(fields=['attempts'])

        if not otp_obj.is_valid():
            return error('OTP has expired or maximum attempts exceeded. Please request a new OTP.')

        if not otp_obj.check_otp(otp_input):
            if self._is_replaced_code(user, otp_input, otp_obj):
                return error('That code was replaced when a newer one was sent. Please use the code from your most recent email.')
            return error('Invalid OTP. Please try again.')

        with transaction.atomic():
            otp_obj.is_used = True
            otp_obj.save(update_fields=['is_used'])
            reset_token = PasswordResetToken.create_for_user(user)

        logger.info('OTP verified for user %s', user.pk)
        return success('OTP verified successfully.', data={'reset_token': str(reset_token.id)})


    @staticmethod
    def _is_replaced_code(user, otp_input: str, current) -> bool:
        """True when `otp_input` is one of this person's last few codes that a newer request cancelled (a mix-up, not a guess)."""
        since = timezone.now() - timedelta(minutes=getattr(settings, 'OTP_EXPIRY_MINUTES', 10))
        recent = OTPVerification.objects.filter(user=user, is_used=True, created_at__gte=since).exclude(pk=current.pk).order_by('-created_at')[:3]
        return any(older.check_otp(otp_input) for older in recent)


class ResetPasswordView(APIView):
    permission_classes = [AllowAny]
    throttle_classes   = [ResetPasswordRateThrottle]

    def post(self, request):
        serializer = ResetPasswordSerializer(data=request.data)
        if not serializer.is_valid():
            return error(first_error(serializer.errors), data=serializer.errors)

        reset_token_id  = serializer.validated_data['reset_token']
        new_password    = serializer.validated_data['new_password']

        return self._reset(request, reset_token_id, new_password)

    def _reset(self, request, reset_token_id, new_password):
        try:
            token_obj = PasswordResetToken.objects.select_related('user').get(id=reset_token_id)
        except PasswordResetToken.DoesNotExist:
            return error('Invalid or expired reset token.')

        if not token_obj.is_valid():
            return error('This reset token has already been used or has expired.')

        user = token_obj.user
        is_activation = token_obj.purpose == PasswordResetToken.PURPOSE_INVITE

        # A reset never touches login_disabled: a disabled account stays disabled with its new password.
        update_fields = ['password', 'must_change_password', 'failed_login_attempts', 'locked_until', 'temporary_password_expires_at']
        with transaction.atomic():
            user.set_password(new_password)
            user.must_change_password   = False
            user.failed_login_attempts  = 0
            user.locked_until           = None
            user.temporary_password_expires_at = None
            if is_activation and user.account_activated_at is None:
                user.account_activated_at = timezone.now()
                update_fields.append('account_activated_at')
            user.save(update_fields=update_fields)
            token_obj.is_used = True
            token_obj.save(update_fields=['is_used'])
            from apps.accounts.services_onboarding import on_password_set
            on_password_set(user)

        # A reset is how someone takes back an account they think is compromised: end every session the old password opened,
        # on every device, so whoever stole one cannot keep using it.
        from apps.accounts.services_sessions import end_sessions_now
        end_sessions_now([user.id])

        AuditLog.objects.create(
            user=user, action='account_activated' if is_activation else 'password_reset', module='accounts',
            ip_address=get_client_ip(request),
        )
        try:
            from apps.notifications.signals import _notify
            if is_activation:
                _notify(
                    user, 'Account Activated',
                    'Your account is now active. Welcome aboard!',
                    'account_activated', 'security', str(user.id), category='system',
                )
            else:
                _notify(
                    user, 'Password Reset',
                    'Your password was just reset. If you did not do this, contact HR immediately.',
                    'password_reset', 'security', str(user.id), category='system',
                )
        except Exception:
            logger.exception('Failed to send password-reset notification for user %s', user.pk)
        logger.info('Password reset for user %s', user.pk)
        return success(
            'Your account is now active. Please log in.' if is_activation else
            'Password has been reset successfully. Please log in with your new password.'
        )


class InviteCheckView(APIView):
    """GET /invite/<uuid:token>/ — public, unauthenticated check backing the
    new-hire activation page: is this link still good, and who is it for?
    Marks the invite Opened (first call only) so HR can see "did they even
    open the email" without that being conflated with actually setting a
    password (Activated, which only POST /reset-password/ produces)."""
    permission_classes = [AllowAny]

    def get(self, request, token):
        try:
            token_obj = PasswordResetToken.objects.select_related('user').get(
                id=token, purpose=PasswordResetToken.PURPOSE_INVITE,
            )
        except (PasswordResetToken.DoesNotExist, ValueError):
            return error('This activation link is invalid.', http_status=status.HTTP_404_NOT_FOUND)

        if not token_obj.is_valid():
            return error(
                'This activation link has expired or was already used. Ask HR to resend your invite.',
                http_status=status.HTTP_410_GONE,
            )

        was_unopened = not token_obj.opened_at
        token_obj.mark_opened()
        from apps.accounts.services_onboarding import on_link_opened
        on_link_opened(token_obj.user)
        if was_unopened:
            AuditLog.objects.create(
                user=token_obj.user, action='onboarding_link_opened', module='accounts',
                object_id=str(token_obj.user.id),
            )
        return success('Invite is valid.', data={
            'full_name': token_obj.user.full_name,
            'email':     token_obj.user.email,
        })


class AdminResetCheckView(APIView):
    """GET /password-reset-link/<uuid:token>/ — public, unauthenticated
    check backing the reset-link landing page. Mirrors InviteCheckView
    but for PURPOSE_RESET tokens: forgot-password links, and links the
    administrator "Reset Password" action sent before it was removed
    (14 Dec 2026) until they expire — no onboarding-specific
    link-opened tracking, since this employee isn't a new hire."""
    permission_classes = [AllowAny]

    def get(self, request, token):
        try:
            token_obj = PasswordResetToken.objects.select_related('user').get(
                id=token, purpose=PasswordResetToken.PURPOSE_RESET,
            )
        except (PasswordResetToken.DoesNotExist, ValueError):
            return error('This reset link is invalid.', http_status=status.HTTP_404_NOT_FOUND)

        if not token_obj.is_valid():
            return error(
                'This reset link has expired or was already used. Ask HR to reset your password again.',
                http_status=status.HTTP_410_GONE,
            )

        return success('Reset link is valid.', data={
            'full_name': token_obj.user.full_name,
            'email':     token_obj.user.email,
        })


class ChangePasswordView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = ChangePasswordSerializer(data=request.data)
        if not serializer.is_valid():
            return error(first_error(serializer.errors), data=serializer.errors)

        user         = request.user
        old_password = serializer.validated_data['old_password']
        new_password = serializer.validated_data['new_password']

        if not user.check_password(old_password):
            return error('Current password is incorrect.')

        from apps.accounts.services_account_access import TEMPORARY_PASSWORD_EXPIRED_MESSAGE, temporary_password_expired
        if temporary_password_expired(user):
            return error(TEMPORARY_PASSWORD_EXPIRED_MESSAGE, http_status=status.HTTP_403_FORBIDDEN)
        if new_password == old_password:
            return error('Choose a new password that is different from your current one.')
        # The serializer already applied the password rules; this adds the check against the person's own details.
        from django.contrib.auth.password_validation import validate_password
        from django.core.exceptions import ValidationError as DjangoValidationError
        try:
            validate_password(new_password, user=user)
        except DjangoValidationError as exc:
            return error(' '.join(exc.messages))

        # A forced change-on-first-login (temp-password creation flows land
        # here once authenticated) counts as account activation, same as the
        # invite-link flow in ResetPasswordView._reset() above — it's the
        # employee's first real password set, just reached a different way.
        is_first_activation = user.must_change_password and user.account_activated_at is None
        update_fields = ['password', 'must_change_password', 'temporary_password_expires_at']
        user.set_password(new_password)
        user.must_change_password = False
        user.temporary_password_expires_at = None   # the temporary password stops working with the change
        if is_first_activation:
            user.account_activated_at = timezone.now()
            update_fields.append('account_activated_at')
        user.save(update_fields=update_fields)
        from apps.accounts.services_onboarding import on_password_set
        on_password_set(user)

        # End every session the old password opened (this device and any other), so a stolen session cannot outlive the change.
        from apps.accounts.services_sessions import end_sessions_now
        end_sessions_now([user.id])

        AuditLog.objects.create(
            user=user, action='account_activated' if is_first_activation else 'password_changed', module='accounts',
            ip_address=get_client_ip(request),
        )
        logger.info('Password changed for user %s', user.pk)
        resp = success('Password changed successfully. Please log in again with your new password.')
        from apps.accounts.services_session import delete_auth_cookies
        delete_auth_cookies(request, resp)
        return resp


