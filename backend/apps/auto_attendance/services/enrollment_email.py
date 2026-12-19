"""Emails a phone-registration code to the employee. The code is never logged or audited; email failures never lose the code."""
import logging

from django.utils import timezone

from apps.accounts.models import Company
from apps.accounts.utils import send_template_email

logger = logging.getLogger(__name__)

TEMPLATE_NAME = 'smart_geo_enrollment_code'
STATUS_SENT = 'sent'
STATUS_FAILED = 'failed'
STATUS_NO_EMAIL = 'no_email'


def send_enrollment_code_email(employee, admin, code: str, expires_at) -> str:
    """Returns 'sent', 'failed' or 'no_email'. The caller still shows the code to HR whatever this returns."""
    address = (employee.email or '').strip()
    if not address:
        return STATUS_NO_EMAIL
    company = Company.objects.first()
    context = {
        'employee_name': employee.full_name or address,
        'enrollment_code': code,  # redacted from the email log (see _SENSITIVE_CONTEXT_KEYS)
        'expires_at': timezone.localtime(expires_at).strftime('%d-%m-%Y %H:%M'),
        'company_name': company.company_name if company else '',
    }
    try:
        send_template_email(
            recipient_email=address, template_name=TEMPLATE_NAME, context=context, module='auto_attendance', triggered_by=admin,
        )
    except Exception as exc:
        logger.error('Enrollment code email for employee %s failed: %s', employee.employee_id, type(exc).__name__)
        return STATUS_FAILED
    return STATUS_SENT
