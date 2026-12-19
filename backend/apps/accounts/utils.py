from __future__ import annotations

import logging
import re
import secrets
import string
from datetime import date, datetime, timedelta
from email.utils import formataddr

from django.conf import settings
from django.core.mail import EmailMultiAlternatives, get_connection

logger = logging.getLogger(__name__)

_OTP_ALPHABET: str = string.digits


# ─── Financial Year helpers ───────────────────────────────────────────────────

def get_fy_start_year(today: date, start_month_name: str) -> int:
    """Return the calendar year in which the current financial year started.

    If today is on or after the configured start month, the FY started this
    calendar year.  Otherwise it started last calendar year.
    """
    start_month = datetime.strptime(start_month_name, '%B').month
    return today.year if today.month >= start_month else today.year - 1


def _fy_label(start_year: int) -> str:
    return f'FY {start_year}-{str(start_year + 1)[2:]}'


def get_financial_years(today: date, start_month_name: str) -> dict:
    """Return previous, current, and next FY display strings."""
    current_start = get_fy_start_year(today, start_month_name)
    return {
        'previous_financial_year': _fy_label(current_start - 1),
        'current_financial_year':  _fy_label(current_start),
        'next_financial_year':     _fy_label(current_start + 1),
    }


def get_financial_year_bounds(today: date, start_month_name: str) -> tuple[date, date]:
    """Return the (first day, last day) of the financial year containing `today`."""
    start_month = datetime.strptime(start_month_name, '%B').month
    start_year = get_fy_start_year(today, start_month_name)
    return date(start_year, start_month, 1), date(start_year + 1, start_month, 1) - timedelta(days=1)


def get_backdated_claim_window(today: date, start_month_name: str, lookback_months: int) -> tuple[date, date]:
    """Return the (earliest, latest) date a claim/bill may carry: the current
    financial year plus the last `lookback_months` months of the previous one
    (e.g. FY Apr 2026 - Mar 2027 with 4 months back -> 1 Dec 2025 to 31 Mar 2027)."""
    fy_start, fy_end = get_financial_year_bounds(today, start_month_name)
    month_index = fy_start.year * 12 + (fy_start.month - 1) - lookback_months
    return date(month_index // 12, month_index % 12 + 1, 1), fy_end


def get_company_financial_year_config() -> dict:
    """Return the company FY configuration dict, reading from cache when warm."""
    from core.cache_service import FinancialYearCacheService
    cached = FinancialYearCacheService.get()
    if cached is not None:
        return cached
    from apps.accounts.models import Company
    company = Company.objects.first()
    start_month = company.financial_year_start_month if company else 'April'
    today = date.today()
    data = {
        'financial_year_start_month': start_month,
        **get_financial_years(today, start_month),
    }
    FinancialYearCacheService.set(data)
    return data


# ─── OTP ─────────────────────────────────────────────────────────────────────

def generate_otp(length: int = 6) -> str:
    """Return a cryptographically secure numeric OTP string."""
    return ''.join(secrets.choice(_OTP_ALPHABET) for _ in range(length))


# ─── SMTP connection ──────────────────────────────────────────────────────────

def _get_smtp_connection() -> tuple[object, str, object]:
    """Return (connection, from_email, smtp) using the active SMTPSettings row
    — `smtp` is the row itself, returned so callers can record which config
    was actually used (see EmailLog.smtp_settings) without a second query.

    Raises RuntimeError if no active config exists — callers must handle this
    and return an appropriate error to the user.
    """
    from apps.accounts.models import SMTPSettings  # avoid circular import

    smtp = SMTPSettings.get_active()
    if not smtp:
        raise RuntimeError(
            'No active SMTP configuration found. '
            'Add and activate one in Settings → SMTP.'
        )
    connection = get_connection(
        backend='django.core.mail.backends.smtp.EmailBackend',
        host=smtp.host,
        port=smtp.port,
        username=smtp.username,
        password=smtp.password,
        use_tls=smtp.use_tls,
        fail_silently=False,
    )
    from_email = formataddr((smtp.sender_name, smtp.from_email))
    return connection, from_email, smtp


# ─── Email helpers ────────────────────────────────────────────────────────────

def _html_to_text(html: str) -> str:
    
    return re.sub(r'<[^>]+>', '', html).strip()


def _build_message(
    subject: str,
    html_body: str,
    from_email: str,
    to: list[str],
    connection: object | None = None,
    reply_to: str | None = None,
) -> EmailMultiAlternatives:
    
    msg = EmailMultiAlternatives(
        subject=subject,
        body=_html_to_text(html_body),
        from_email=from_email,
        to=to,
        connection=connection,
        reply_to=[reply_to] if reply_to else None,
    )
    msg.attach_alternative(html_body, 'text/html')
    return msg


def hr_contact_block(name: str, email: str) -> str:
    """The "your HR contact" line candidate-facing emails end with, so the candidate always knows who to write to."""
    if not email:
        return ''
    from django.utils.html import escape
    who = escape(name or email)
    return (f'<p style="margin-top:18px;font-size:13px;color:#555;">Your HR contact: <strong>{who}</strong> '
            f'(<a href="mailto:{escape(email)}">{escape(email)}</a>). Replies to this email go to them.</p>')


# ─── Public send functions ────────────────────────────────────────────────────

def send_otp_email(email: str, otp: str, full_name: str) -> None:

    connection, from_email, _smtp = _get_smtp_connection()
    expiry  = getattr(settings, 'OTP_EXPIRY_MINUTES', 10)
    branding = _get_company_branding()
    company_name = branding[0] or 'Aira HRMS'

    html_body = (
        f'<p>Hi <strong>{full_name}</strong>,</p>'
        f'<p>Your OTP to reset your {company_name} password is:</p>'
        f'<p style="font-size:32px;font-weight:bold;letter-spacing:8px;'
        f'color:#4f46e5;text-align:center;padding:20px 0;'
        f'border:2px dashed #c7d2fe;border-radius:8px;">{otp}</p>'
        f'<p>This OTP is valid for <strong>{expiry} minute(s)</strong>. '
        f'<span style="color:#dc2626;font-weight:bold;">Do not share it with anyone.</span></p>'
        f'<p>If you did not request this reset, please ignore this email or '
        f'contact your system administrator immediately.</p>'
        f'<p style="margin-top:32px;">Regards,<br>'
        f'<strong>HR Team</strong><br>{company_name}</p>'
    )
    html_body = _company_email_wrapper(html_body, *branding, heading='Password reset code')

    msg = _build_message(
        subject=f'Your {company_name} Password Reset OTP',
        html_body=html_body,
        from_email=from_email,
        to=[email],
        connection=connection,
    )
    msg.send(fail_silently=False)


INVITE_VALIDITY_HOURS = 72


def _activation_link(token_id) -> str:
    """Absolute activation URL, https://<portal>/activate/<token>/ (the frontend route app/activate/[token]).

    The portal address is checked every time (services_frontend_url). It used to fall back to the bare path "/activate/<token>/"
    when unset, which mail clients turned into "http://activate/<token>/". Now a missing or unusable address raises
    PortalUrlNotConfigured instead of producing a link that cannot work."""
    from apps.accounts.services_frontend_url import frontend_url

    return frontend_url(f'/activate/{token_id}/')

def _reset_link(token_id) -> str:
    """Same shape as _activation_link, for an admin-triggered password
    reset — a different landing page (/reset-password/, not /activate/)
    since the employee isn't a new hire and shouldn't see onboarding copy."""
    from apps.accounts.models import Company

    company = Company.objects.first()
    base = (company.portal_url if company else '') or ''
    path = f'/reset-password/{token_id}/'
    return f'{base.rstrip("/")}{path}' if base else path


_LINK_HIDDEN_IN_LOG = '[one-time link not stored]'


def hide_link_in_log(html: str, link: str) -> str:
    """The body to store in the email log: the same email with its live one-time link replaced. The mail that is SENT keeps the link."""
    return html.replace(link, _LINK_HIDDEN_IN_LOG)


def send_activation_invite(user, *, created_by=None, extra_html: str = '', bulk_import: bool = False) -> tuple['PasswordResetToken', bool]:  # noqa: F821 - type-hint only, real import below to avoid a cycle
    """Issues a fresh single-use activation invite (replacing any
    outstanding one for this user) and emails the link — the credentials-
    delivery path for every newly hired employee, and also what
    ResendInviteView calls to reissue one. Never emails a password; the new
    hire sets their own via this link (POST /reset-password/, same
    endpoint forgot-password already uses — a PasswordResetToken is a
    PasswordResetToken regardless of purpose).

    Returns (token, True) on success. A send failure is recorded in EmailLog
    (previously this call had no delivery tracking at all) and then
    re-raised — callers decide how to handle it: employees_list.py's
    EmployeeListCreateView.post() catches it and reports a 201 with a
    "could not send" message, while services_onboarding.send_onboarding_email
    catches it to record an EMAIL_FAILED OnboardingEvent and flip the
    Onboarding history panel into its "email_failed" state."""
    from apps.accounts.models import EmailLog, PasswordResetToken

    if bulk_import:
        # The bulk-import hold is enforced HERE, in the function that actually sends, and before anything is written: no token is
        # issued (issuing one would invalidate the employee's current link) and no connection is opened while the switch is off.
        from apps.accounts.services_employee_import_invite_policy import InviteSendingHeld, invites_enabled
        if not invites_enabled():
            raise InviteSendingHeld('Bulk-import invitation emails are switched off (EMPLOYEE_IMPORT_INVITES_ENABLED).')

    # Checked BEFORE the token is issued: issuing one invalidates the employee's current link, and a missing/unusable portal address
    # must not cost them a working link or produce a broken email.
    from apps.accounts.services_frontend_url import frontend_origin
    frontend_origin()

    token = PasswordResetToken.create_for_user(
        user, purpose=PasswordResetToken.PURPOSE_INVITE, validity_hours=INVITE_VALIDITY_HOURS,
    )

    connection, from_email, _smtp = _get_smtp_connection()
    branding = _get_company_branding()
    company_name = branding[0] or 'Aira HRMS'
    link = _activation_link(token.id)
    expiry_hours = INVITE_VALIDITY_HOURS

    html_body = (
        f'<p>Hi <strong>{user.full_name}</strong>,</p>'
        f'<p>Your {company_name} account has been created'
        f'{f" (Employee ID: <strong>{user.employee_id}</strong>)" if user.employee_id else ""}.</p>'
        f'<p>Click below to set your password and activate your account:</p>'
        f'<p style="text-align:center;margin:28px 0;">'
        f'<a href="{link}" style="background:#4f46e5;color:#fff;padding:12px 28px;'
        f'border-radius:6px;text-decoration:none;font-weight:bold;display:inline-block;">'
        f'Set Your Password</a></p>'
        f'<p>This link is valid for <strong>{expiry_hours} hours</strong> and can only be used once. '
        f'If it expires, ask HR to resend your invite.</p>'
        f'{extra_html}'
        f'<p>If you did not expect this email, please contact your HR team.</p>'
        f'<p style="margin-top:32px;">Regards,<br><strong>HR Team</strong><br>{company_name}</p>'
    )
    html_body = _company_email_wrapper(html_body, *branding, heading='Welcome aboard')

    subject = f'Welcome to {company_name} — Activate Your Account'
    msg = _build_message(
        subject=subject,
        html_body=html_body,
        from_email=from_email,
        to=[user.email],
        connection=connection,
    )
    try:
        msg.send(fail_silently=False)
    except Exception as exc:
        logger.exception('Failed to send activation invite to %s', user.email)
        EmailLog.record(
            recipient_email=user.email,
            subject=subject,
            body_html=hide_link_in_log(html_body, link),
            template_name='onboarding_invite',
            module='accounts',
            status=EmailLog.STATUS_FAILED,
            error_message=str(exc),
            triggered_by=created_by,
            smtp_settings=_smtp,
            has_sensitive_context=True,   # holds a live one-time link: Email Logs must never replay it (see services_email_resend)
        )
        raise

    EmailLog.record(
        recipient_email=user.email,
        subject=subject,
        body_html=hide_link_in_log(html_body, link),
        template_name='onboarding_invite',
        module='accounts',
        status=EmailLog.STATUS_SENT,
        error_message='',
        triggered_by=created_by,
        smtp_settings=_smtp,
        has_sensitive_context=True,
    )
    return token, True


def send_test_email(recipient_email: str, smtp_config: dict) -> None:
    
    sender_name = smtp_config.get('sender_name', '').strip()
    raw_from    = smtp_config.get('from_email', smtp_config['username'])
    from_email  = formataddr((sender_name, raw_from))

    connection = get_connection(
        backend='django.core.mail.backends.smtp.EmailBackend',
        host=smtp_config['host'],
        port=smtp_config['port'],
        username=smtp_config['username'],
        password=smtp_config['password'],
        use_tls=smtp_config.get('use_tls', True),
        fail_silently=False,
    )

    branding = _get_company_branding()
    company_name = branding[0] or 'Aira HRMS'
    html_body = (
        f'<p>This is a test email from <strong>{company_name}</strong>.</p>'
        '<p style="color:#16a34a;font-weight:bold;font-size:18px;">'
        '&#10003;&nbsp;Your SMTP configuration is working correctly.</p>'
        f'<p>Regards,<br><strong>{company_name}</strong></p>'
    )
    html_body = _company_email_wrapper(html_body, *branding, heading='SMTP configuration test')

    msg = _build_message(
        subject=f'{company_name} — SMTP Configuration Test',
        html_body=html_body,
        from_email=from_email,
        to=[recipient_email],
        connection=connection,
    )
    msg.send(fail_silently=False)


def registered_office_address(company) -> str:
    """The company's registered office on one line, for the footer of every email: Settings > Company address, city, state and PIN.
    Split at commas first so a place typed into two fields prints once ("Hyderabad, Telangana" + city "Hyderabad" gives one
    "Hyderabad"). Never the communication address: the footer always shows the registered office."""
    seen: set[str] = set()
    parts: list[str] = []
    for field in (company.address, company.city, company.state, company.pin_code):
        for token in (field or '').split(','):
            text = token.strip()
            if text and text.lower() not in seen:
                seen.add(text.lower())
                parts.append(text)
    return ', '.join(parts)


def _get_company_branding() -> tuple[str, str, str, str]:
    """Return (company_name, logo_url, website, address) from the singleton Company row."""
    from apps.accounts.models import Company  # avoid circular import

    company = Company.objects.first()
    if not company:
        return '', '', '', ''

    company_name = company.company_name
    logo_url     = company.logo.url if company.logo else ''
    website      = company.website
    return company_name, logo_url, website, registered_office_address(company)


def _active_layout(template):
    """The template's own block-built design when one is turned on, else None."""
    from apps.accounts.services_email_layout import active_layout

    return active_layout(template)


def _draw_layout(layout, context: dict, trailer_html: str) -> str:
    from apps.accounts.services_email_layout import draw

    return draw(layout.data, context, trailer_html=trailer_html)


def _company_email_wrapper(body: str, company_name: str, logo_url: str,
                           website: str, address: str, heading: str = '', preheader: str = '') -> str:
    """Wrap an email body in the company's premium mail design (apps.accounts.email_layouts). heading is the title band."""
    from apps.accounts.email_layouts import premium_email_wrapper
    from apps.accounts.services_email_design import load_theme

    return premium_email_wrapper(body, company_name, logo_url, website, address, heading=heading, preheader=preheader,
                                 theme=load_theme())


# Deny-list of context keys whose value must never be persisted to EmailLog —
# these carry a real, working credential in the rendered email body, not just
# a reference to one, so logging them verbatim would let anyone holding
# email_logs.view read a live password/OTP/token indefinitely (CLAUDE.md:
# "never log passwords, tokens"). The actual outgoing email is unaffected —
# only what's written to EmailLog is redacted. See send_template_email below.
_SENSITIVE_CONTEXT_KEYS = {
    'password', 'temp_password', 'otp', 'token', 'secret',
    'api_key', 'access_token', 'refresh_token', 'pin',
    'onboarding_link',   # a live, single-use link into the candidate's session: never stored in the email log
    'reset_link',        # a live, single-use password-reset link (admin-triggered reset): never stored in the email log
    'enrollment_code',   # a one-time Smart Geo phone-registration code: never stored in the email log
}


def _redact_context(context: dict) -> dict:
    return {
        k: ('[REDACTED]' if k.lower() in _SENSITIVE_CONTEXT_KEYS else v)
        for k, v in context.items()
    }


def send_template_email(
    recipient_email: str,
    template_name: str,
    context: dict,
    extra_attachments: list[tuple[str, bytes, str]] | None = None,
    module: str = '',
    triggered_by=None,
    reply_to: str | None = None,
    hr_contact: tuple[str, str] | None = None,
) -> None:
    """
    reply_to: where replies go (the acting HR user, for candidate-facing mail). hr_contact: (name, email) shown at the foot of
    the message. Both are optional, so every existing caller behaves exactly as before.
    extra_attachments: optional list of (filename, content_bytes, mime_type) —
    for per-send dynamic attachments (e.g. a calendar invite whose date/time
    differs on every send) that can't be a static EmailTemplateAttachment row.

    module: which app/feature triggered this send (e.g. 'hrms', 'recruitment')
    — recorded on the EmailLog row so the system-wide log can be filtered by
    source. triggered_by: the acting User, if any (most Celery/background call
    sites have none — pass None, which is what the field is nullable for).

    Writes one EmailLog row per attempt (success or failure) before returning
    or re-raising — the raise contract is otherwise byte-for-byte unchanged
    from before this row was added: every exception type this function raises
    today is still raised, via a bare `raise`, never re-wrapped. This matters
    because some callers (e.g. recruitment's SendCandidateEmailView) inspect
    the caught exception's type/attributes to shape their own HTTP response.
    """
    from apps.accounts.models import EmailLog, EmailTemplate  # avoid circular import

    log_context = _redact_context(context)
    has_sensitive = log_context != context

    try:
        tpl = EmailTemplate.objects.prefetch_related('attachments').get(
            name=template_name, is_active=True
        )
    except EmailTemplate.DoesNotExist:
        exc = LookupError(f'Email template "{template_name}" not found or inactive.')
        EmailLog.record(
            recipient_email=recipient_email, subject='', body_html='',
            template_name=template_name, context=log_context, module=module,
            status=EmailLog.STATUS_FAILED, error_message=str(exc),
            triggered_by=triggered_by, has_sensitive_context=has_sensitive,
        )
        raise exc

    subject, html_body = tpl.render(context)
    contact_html = hr_contact_block(*hr_contact) if hr_contact else ''
    layout = _active_layout(tpl)
    if layout is not None:
        # The template has its own block-built design (Email Templates > Design layout): it replaces the company-wide shell.
        html_body = _draw_layout(layout, context, contact_html)
    else:
        html_body = _company_email_wrapper(html_body + contact_html, *_get_company_branding(), heading=subject)

    # Redacted copy of the same content, for the log row only — never sent.
    log_subject, log_body = tpl.render(log_context)
    if layout is not None:
        log_body = _draw_layout(layout, log_context, contact_html)
    else:
        log_body = _company_email_wrapper(log_body + contact_html, *_get_company_branding(), heading=log_subject)

    attachment_names = [att.filename for att in tpl.attachments.all()]
    attachment_names += [a[0] for a in (extra_attachments or [])]

    smtp = None
    try:
        connection, from_email, smtp = _get_smtp_connection()
        msg = _build_message(
            subject=subject,
            html_body=html_body,
            from_email=from_email,
            to=[recipient_email],
            connection=connection,
            reply_to=reply_to,
        )

        for att in tpl.attachments.all():
            with att.file.open('rb') as f:
                msg.attach(att.filename, f.read(), att.mime_type)

        for filename, content, mime_type in (extra_attachments or []):
            msg.attach(filename, content, mime_type)

        msg.send(fail_silently=False)
    except Exception as exc:
        EmailLog.record(
            recipient_email=recipient_email, subject=log_subject, body_html=log_body,
            template_name=template_name, context=log_context, module=module,
            status=EmailLog.STATUS_FAILED, error_message=str(exc),
            triggered_by=triggered_by, smtp_settings=smtp,
            had_attachments=bool(attachment_names),
            attachment_filenames=', '.join(attachment_names),
            has_sensitive_context=has_sensitive,
        )
        raise

    EmailLog.record(
        recipient_email=recipient_email, subject=log_subject, body_html=log_body,
        template_name=template_name, context=log_context, module=module,
        status=EmailLog.STATUS_SENT, error_message='',
        triggered_by=triggered_by, smtp_settings=smtp,
        had_attachments=bool(attachment_names),
        attachment_filenames=', '.join(attachment_names),
        has_sensitive_context=has_sensitive,
    )
    logger.info(
        'Template email "%s" sent to %s.', template_name, recipient_email
    )


def resend_logged_email(email_log, triggered_by=None):
    """
    Replay a previously-failed EmailLog's stored subject/body verbatim.
    Never re-touches EmailTemplate — immune to the template being edited or
    deleted since the original send. Writes a NEW EmailLog row (does not
    mutate `email_log`) and raises on failure, mirroring send_template_email's
    contract. Attachments are never replayed (neither static
    EmailTemplateAttachment rows nor dynamic extra_attachments are available
    at this point) — callers should surface email_log.had_attachments as a
    "not reproduced on resend" note.
    """
    from apps.accounts.models import EmailLog

    smtp = None
    try:
        connection, from_email, smtp = _get_smtp_connection()
        msg = _build_message(
            subject=email_log.subject,
            html_body=email_log.body_html,
            from_email=from_email,
            to=[email_log.recipient_email],
            connection=connection,
        )
        msg.send(fail_silently=False)
    except Exception as exc:
        EmailLog.record(
            recipient_email=email_log.recipient_email, subject=email_log.subject,
            body_html=email_log.body_html, template_name=email_log.template_name,
            context=email_log.context, module=email_log.module,
            status=EmailLog.STATUS_FAILED, error_message=str(exc),
            triggered_by=triggered_by, smtp_settings=smtp,
            had_attachments=email_log.had_attachments,
            attachment_filenames=email_log.attachment_filenames,
            has_sensitive_context=email_log.has_sensitive_context,
            is_resend=True, resend_of=email_log,
        )
        raise

    return EmailLog.record(
        recipient_email=email_log.recipient_email, subject=email_log.subject,
        body_html=email_log.body_html, template_name=email_log.template_name,
        context=email_log.context, module=email_log.module,
        status=EmailLog.STATUS_SENT, error_message='',
        triggered_by=triggered_by, smtp_settings=smtp,
        had_attachments=email_log.had_attachments,
        attachment_filenames=email_log.attachment_filenames,
        has_sensitive_context=email_log.has_sensitive_context,
        is_resend=True, resend_of=email_log,
    )
