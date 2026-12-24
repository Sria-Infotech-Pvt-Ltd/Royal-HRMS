"""
The administrator-controlled mail design: load the saved theme, build a sample mail for the live preview, and send a test mail to the
person who asked. The shell itself lives in email_layouts; this module only connects it to the database, the company record and SMTP.
"""
import logging

from apps.accounts.email_layouts import (
    DEFAULT_THEME, DesignTheme, email_button, email_callout, email_info_card, premium_email_wrapper,
)

logger = logging.getLogger(__name__)

TEST_MAIL_LIMIT_PER_HOUR = 10


def image_url(field) -> str:
    """The public address of a stored picture, or '' when there is none or its file cannot be addressed."""
    try:
        return field.url if field else ''
    except ValueError:
        return ''


def theme_from_row(row) -> DesignTheme:
    return DesignTheme(accent=row.accent_color, hero=row.hero_color, show_band=row.show_title_band, footer_note=row.footer_note,
                       logo_position=row.logo_position, logo_size=row.logo_size, header_style=row.header_style,
                       show_company_name=row.show_company_name, show_header_divider=row.show_header_divider,
                       banner_url=image_url(row.banner_image), footer_url=image_url(row.footer_image))


def load_theme() -> DesignTheme:
    """The saved design, or the built-in default when nobody has saved one yet."""
    from apps.accounts.models import EmailDesign

    row = EmailDesign.objects.first()
    return theme_from_row(row) if row else DEFAULT_THEME


def _sample_body(company_name: str, theme: DesignTheme) -> str:
    return (
        '<p>Hi <strong>Priya Sharma</strong>,</p>'
        f'<p>We are delighted to welcome you to <strong>{company_name}</strong>. Your account is ready, and your first day is just '
        'around the corner.</p>'
        + email_info_card([('Employee ID', 'EMP0142'), ('Designation', 'Senior Software Engineer'),
                           ('Joining date', '05 January 2027'), ('Reporting manager', 'Rahul Verma')])
        + '<p>Please activate your account and complete your onboarding details before you join:</p>'
        + email_button('Activate my account', 'https://example.com/activate', theme.accent)
        + email_callout('This link is valid for 48 hours and can be used once. If it expires, ask HR to resend your invite.',
                        'warning')
        + '<p style="margin-top:24px;">Warm regards,<br><strong>HR Team</strong></p>'
    )


def _template_body(template) -> tuple[str, str]:
    """A real template rendered with placeholder values, so the preview shows what that mail will look like."""
    sample = {str(name).strip('{} '): f'[{str(name).strip("{} ")}]' for name in (template.available_variables or [])}
    return template.render(sample)


def build_preview(theme: DesignTheme, template=None) -> tuple[str, str]:
    """(subject, full HTML) of a sample mail, or of the given template, in the given design and with the company's real branding."""
    from apps.accounts.utils import _get_company_branding

    branding = _get_company_branding()
    company_name = branding[0] or 'Aira HRMS'
    if template is not None:
        subject, body = _template_body(template)
    else:
        subject, body = f'Welcome aboard to {company_name}', _sample_body(company_name, theme)
    return subject, premium_email_wrapper(body, *branding, heading=subject, theme=theme)


def send_test_mail(user, theme: DesignTheme, template=None) -> None:
    """Send the preview to the signed-in user's own address only (never to a typed-in address). Raises on SMTP failure."""
    from apps.accounts.models import EmailLog
    from apps.accounts.utils import _build_message, _get_smtp_connection

    subject, html_body = build_preview(theme, template)
    subject = f'[Design test] {subject}'
    connection, from_email, smtp = _get_smtp_connection()
    try:
        _build_message(subject=subject, html_body=html_body, from_email=from_email, to=[user.email], connection=connection).send(
            fail_silently=False)
    except Exception as exc:
        EmailLog.record(recipient_email=user.email, subject=subject, body_html=html_body, template_name='email_design_test',
                        context={}, module='settings', status=EmailLog.STATUS_FAILED, error_message=str(exc),
                        triggered_by=user, smtp_settings=smtp)
        raise
    EmailLog.record(recipient_email=user.email, subject=subject, body_html=html_body, template_name='email_design_test',
                    context={}, module='settings', status=EmailLog.STATUS_SENT, error_message='', triggered_by=user,
                    smtp_settings=smtp)
