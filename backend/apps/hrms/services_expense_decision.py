"""
An approver's decision on an expense claim: the reason, the audit entries and the employee's email.

Used by ExpenseDetailView (single and bulk approve / reject both send `status` + `remarks`).
"""
import logging

from django.utils.html import escape

from apps.accounts.models import AuditLog
from apps.accounts.utils import send_template_email
from core.template_context import expense_context, universal_context

from .models import STATUS_PENDING, STATUS_REJECTED

logger = logging.getLogger(__name__)

MAX_REMARKS_LENGTH = 1000


class ExpenseDecisionError(ValueError):
    """Something the approver has to correct; the message is shown to them as is."""


def clean_remarks(raw, decision: str) -> str:
    """The approver's remarks, trimmed. Rejecting needs a reason, because the employee is told why."""
    remarks = str(raw or '').strip()
    if decision == STATUS_REJECTED and not remarks:
        raise ExpenseDecisionError('A reason is required to reject an expense.')
    if len(remarks) > MAX_REMARKS_LENGTH:
        raise ExpenseDecisionError(f'Remarks can be at most {MAX_REMARKS_LENGTH} characters.')
    return remarks


def record_decision(expense, decision: str, remarks: str, actor, *, ip_address=None, notified: bool) -> None:
    """Save the decision and its reason on the expense, and write who decided what, when and why."""
    expense.status = decision
    expense.remarks = remarks
    expense.save(update_fields=['status', 'remarks', 'updated_at'])
    branch = expense.employee.branch or ''
    AuditLog.objects.create(
        user=actor, action=f'expense_{decision}', module='expenses', object_id=str(expense.pk),
        changes={
            'expense_number': expense.expense_number,
            'before': {'status': STATUS_PENDING},
            'after': {'status': decision, 'remarks': remarks},
        },
        branch=branch, ip_address=ip_address,
    )
    if not notified:
        # The approver chose "Don't notify the employee": recorded so a missing email is a visible decision.
        AuditLog.objects.create(
            user=actor, action='approval_without_notification', module='expenses', object_id=str(expense.pk),
            changes={'kind': 'expense', 'decision': decision}, branch=branch,
        )


def send_decision_email(expense, template_name: str, extra_context: dict, actor=None) -> None:
    """
    Email the employee the chosen template. Values computed here win over what the client sent (the
    client's copy is only its preview). The saved reason is HTML-escaped: templates insert values as is.
    """
    context = {
        **universal_context(), **extra_context, **expense_context(expense),
        'remarks': escape(expense.remarks) or '—',
    }
    try:
        send_template_email(
            recipient_email=expense.employee.email,
            template_name=template_name,
            context=context,
            module='hrms',
            triggered_by=actor,
        )
    except LookupError:
        logger.warning('Expense %s: unknown/inactive template "%s" - no email sent.',
                       expense.expense_number, template_name)
    except Exception:
        logger.exception('Failed to send "%s" email for expense %s', template_name, expense.expense_number)
