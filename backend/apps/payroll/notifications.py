"""
Payroll approval notifications — bell + email fired at the two key
gate transitions: cycle creation (notify L1 managers) and all-L1-complete
(notify HR / L2 approvers).
"""
from __future__ import annotations

from core.access import users_with_permission
import logging
import threading

from core.date_utils import format_date_display

logger = logging.getLogger(__name__)


def _company_name() -> str:
    try:
        from apps.accounts.models import Company
        company = Company.objects.first()
        return company.company_name if company else ''
    except Exception:
        return ''


def _notify(user, title: str, message: str, ref_id: str = '') -> None:
    if not user:
        return
    try:
        from apps.notifications.models import Notification
        from apps.notifications.signals import _category_enabled, _push_live
        if not _category_enabled(user, 'payroll'):
            return
        # Every notice sent from here asks the person to sign off a cycle, so it opens the approver screen
        # (Approvals > Attendance Approval), not the person's own payslips.
        notification = Notification.objects.create(
            user=user, title=title, message=message,
            notification_type='payroll_approval', module='payroll',
            reference_id=ref_id, is_for_approver=True,
        )
        _push_live(notification)
    except Exception:
        logger.exception('Failed to create payroll notification for user %s', getattr(user, 'id', None))


def _send_email(user, template_name: str, context: dict) -> None:
    if not user or not getattr(user, 'email', ''):
        return

    def _send():
        try:
            from apps.accounts.utils import send_template_email
            send_template_email(
                recipient_email=user.email,
                template_name=template_name,
                context={**context, 'company_name': _company_name()},
                module='payroll',
            )
        except Exception:
            logger.exception('Failed to send payroll email "%s" to %s', template_name, user.email)

    threading.Thread(target=_send, daemon=True).start()


def l1_email_context(manager, cycle, signoff_link: str) -> dict:
    """Context for the 'payroll_l1_approval_required' template — the first notice and the daily reminder send the same email."""
    return {
        'manager_name': manager.full_name or manager.email,
        'month':        cycle.cycle_start.strftime('%B %Y'),
        'cycle_start':  format_date_display(cycle.cycle_start),
        'cycle_end':    format_date_display(cycle.cycle_end),
        'pay_date':     format_date_display(cycle.pay_date),
        'signoff_link': signoff_link,
    }


def notify_l1_approval_required(cycle) -> None:
    """
    Notify only the managers this cycle's attendance sign-off is waiting on
    (apps.payroll.signoff — the same rows the Attendance Approval list shows).
    Called immediately when a payroll cycle is created.
    """
    from apps.payroll.signoff import pending_signoffs, signoff_link_html
    manager_rows = pending_signoffs().filter(cycle=cycle).select_related('manager')

    month_label = cycle.cycle_start.strftime('%B %Y')
    ref_id = str(cycle.id)
    signoff_link = signoff_link_html()

    for approval in manager_rows:
        manager = approval.manager
        _notify(
            manager,
            'Payroll Approval Required',
            f'Attendance sign-off needed for {month_label} payroll. Please review and approve your team\'s attendance.',
            ref_id,
        )
        _send_email(manager, 'payroll_l1_approval_required', l1_email_context(manager, cycle, signoff_link))


def notify_l2_approval_required(cycle) -> None:
    """
    Notify all payroll.edit holders in the branch that all L1 managers have
    approved and the cycle is ready for HR sign-off.
    """
    from django.contrib.auth import get_user_model
    User = get_user_model()

    hr_qs = User.objects.filter(users_with_permission('payroll.edit'), is_active=True).distinct()
    if cycle.branch:
        hr_qs = hr_qs.filter(branch=cycle.branch.branch_name)

    month_label = cycle.cycle_start.strftime('%B %Y')
    ref_id = str(cycle.id)

    for hr_user in hr_qs:
        _notify(
            hr_user,
            'Payroll Ready for HR Sign-off',
            f'All managers have approved attendance for {month_label}. The cycle is ready for your L2 sign-off.',
            ref_id,
        )
        _send_email(hr_user, 'payroll_l2_approval_required', {
            'hr_name':     hr_user.full_name or hr_user.email,
            'month':       month_label,
            'cycle_start': format_date_display(cycle.cycle_start),
            'cycle_end':   format_date_display(cycle.cycle_end),
            'pay_date':    format_date_display(cycle.pay_date),
        })
