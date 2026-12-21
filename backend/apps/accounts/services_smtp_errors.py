"""
Plain-language SMTP failure messages for the people who manage the mail settings (Settings -> SMTP test, Email Logs resend),
and the Gmail username rule checked before a configuration is saved or tested.

Classification reuses the import invitation policy (services_employee_import_invite_policy.classify), so the categories are
decided in one place; only the wording differs here, because Retry / Resend Invite advice does not fit these screens. An
exception's own text is never put in the message: it can carry an e-mail address or server details.

A connection closed with no reply is told apart from "could not be reached": the server was reached and then hung up. Gmail
does this at sign-in when it refuses sign-ins for an account from the sender's network; it answers a wrong password with 535.
"""
from __future__ import annotations

import smtplib

from apps.accounts.services_employee_import_invite_policy import classify

GMAIL_HOSTS = frozenset({'smtp.gmail.com', 'smtp.googlemail.com'})

GMAIL_USERNAME_REQUIRED = (
    'Gmail needs the full e-mail address as the username (for example name@gmail.com or name@yourcompany.com).'
)
_GMAIL_LOGIN_HINT = (
    ' For Gmail, use the full e-mail address as the username and a 16-character app password '
    '(Google Account, Security, App passwords).'
)
_DISCONNECTED = (
    'The mail server closed the connection without replying. If this happens at sign-in, the provider is refusing '
    'sign-ins for this account from this network, and a correct password does not help. Check the account\'s security '
    'alerts, try again later, or send through another network or mail provider.'
)
_MESSAGES = {
    'smtp_auth': 'The mail server rejected the username or password.',
    'recipient_refused': 'The mail server refused the recipient address.',
    'smtp_rejected': 'The mail server refused the message.',
    'smtp_timeout': 'The mail server did not answer in time. Check the host and port, then try again.',
    'smtp_connection': 'The mail server could not be reached. Check the host, the port and the TLS setting.',
    'smtp_not_configured': 'No active SMTP configuration exists. Add and activate one in Settings, SMTP.',
}
_UNEXPECTED = 'The e-mail could not be sent. Check the SMTP configuration and try again.'


def is_gmail_host(host: str | None) -> bool:
    return (host or '').strip().lower() in GMAIL_HOSTS


def gmail_username_problem(host: str | None, username: str | None) -> str | None:
    """The error for a Gmail configuration whose username is not a full e-mail address, or None when there is none."""
    if is_gmail_host(host) and '@' not in (username or ''):
        return GMAIL_USERNAME_REQUIRED
    return None


def describe_smtp_error(exc: Exception, host: str | None = None) -> str:
    """One sentence or two for the person fixing the mail settings, saying what went wrong and what to do."""
    if isinstance(exc, smtplib.SMTPServerDisconnected):
        return _DISCONNECTED
    code, _is_transient = classify(exc)
    message = _MESSAGES.get(code, _UNEXPECTED)
    if code == 'smtp_auth' and is_gmail_host(host):
        message += _GMAIL_LOGIN_HINT
    return message
