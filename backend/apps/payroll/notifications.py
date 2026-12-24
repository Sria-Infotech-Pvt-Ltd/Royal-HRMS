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
from django.utils.html import escape

logger = logging.getLogger(__name__)


def _company_name() -> str:
    try:
        from apps.accounts.models import Company
        company = Company.objects.first()
        return company.company_name if company else ''
    except Exception:
        return ''


def _notify(user, title: str, message: str, ref_id: str = '', is_for_approver: bool = True,
            notification_type: str = 'payroll_approval') -> None:
    if not user:
        return
    try:
        from apps.notifications.models import Notification
        from apps.notifications.signals import _category_enabled, _push_live
        if not _category_enabled(user, 'payroll'):
            return
        # A notice sent from here asks the person to act on a cycle, so it opens an approver or payroll screen, never the person's
        # own payslips. Which one is decided by the frontend (lib/notificationRoutes.ts) from ref_id: a committee: prefix opens
        # Approvals > Payroll Committee, committee-decision: the payroll page; anything else Approvals > Attendance Approval.
        notification = Notification.objects.create(
            user=user, title=title, message=message,
            notification_type=notification_type, module='payroll',
            reference_id=ref_id, is_for_approver=is_for_approver,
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
    approved and the cycle is ready for HR sign-off, plus, for a branch cycle,
    the branch HR who hold payroll.attendance_signoff (they can sign only their own branch).
    """
    from django.contrib.auth import get_user_model
    from apps.payroll.signoff import SIGNOFF_PERMISSION
    User = get_user_model()

    can_sign = users_with_permission('payroll.edit')
    if cycle.branch:
        can_sign |= users_with_permission(SIGNOFF_PERMISSION)
    hr_qs = User.objects.filter(can_sign, is_active=True).distinct()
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


def notify_committee_review_required(cycle) -> None:
    """Bell notice to every payroll committee member who may review this cycle: active, in its Company Code scope, and not the
    person who created or calculated it (apps.payroll.services_committee). Superusers are not listed by permission, so they are
    not notified; they still see the cycle on Approvals > Payroll Committee."""
    from django.contrib.auth import get_user_model
    from apps.payroll.services_committee import COMMITTEE_PERMISSION, REVIEW_REFERENCE_PREFIX, in_branch_scope

    User = get_user_model()
    preparers = [user_id for user_id in (cycle.created_by_id, cycle.processed_by_id) if user_id]
    members = User.objects.filter(users_with_permission(COMMITTEE_PERMISSION), is_active=True).exclude(pk__in=preparers).distinct()
    month_label = cycle.cycle_start.strftime('%B %Y')
    for member in members:
        if not in_branch_scope(member, cycle):
            continue
        _notify(
            member,
            'Payroll Awaiting Committee Approval',
            f'{month_label} payroll has been calculated. Please review it and approve it or send it back.',
            f'{REVIEW_REFERENCE_PREFIX}{cycle.id}',
        )


def notify_committee_decision(cycle, member, *, is_approved: bool, is_complete: bool, note: str) -> None:
    """Tell the people who prepared the cycle (its creator and whoever calculated it) when the committee sends it back, or when the
    last approval needed arrives. A single approval short of the required number sends nothing."""
    from apps.payroll.services_committee import DECISION_REFERENCE_PREFIX

    if is_approved and not is_complete:
        return
    month_label = cycle.cycle_start.strftime('%B %Y')
    member_name = member.full_name or member.email
    if is_approved:
        title = 'Payroll Approved by Committee'
        message = f'The payroll committee approved {month_label} payroll. You can now dispatch the payslips.'
    else:
        title = 'Payroll Sent Back by Committee'
        message = f'{member_name} sent {month_label} payroll back: "{note}". Correct it and recalculate.'

    preparer_ids = {user_id for user_id in (cycle.created_by_id, cycle.processed_by_id) if user_id}
    from django.contrib.auth import get_user_model
    for preparer in get_user_model().objects.filter(pk__in=preparer_ids, is_active=True):
        _notify(preparer, title, message, f'{DECISION_REFERENCE_PREFIX}{cycle.id}', is_for_approver=False)


# ── Payslips and payslip queries ────────────────────────────────────────────────
# Email placeholders are pasted into the HTML body as they are (EmailTemplate.render), so names are escaped here.

MY_PAYSLIPS_PATH = '/dashboard/ess?tab=payslips'


def _portal_link_html(path: str, label: str) -> str:
    """A link into the portal for an email, or '' when the company portal URL is not set (the email still says where to go)."""
    from apps.accounts.services_frontend_url import PortalUrlNotConfigured, frontend_url

    try:
        return f'<p><a href="{frontend_url(path)}">{label}</a></p>'
    except PortalUrlNotConfigured:
        return ''


def _period(cycle) -> str:
    return f'{format_date_display(cycle.cycle_start)} – {format_date_display(cycle.cycle_end)}'


def _deadline(payslip) -> str:
    from django.utils import timezone

    if not payslip.query_deadline:
        return ''
    return format_date_display(timezone.localtime(payslip.query_deadline), '%d-%m-%Y %H:%M')


def _after_commit_in_background(work) -> None:
    """Run `work` on one daemon thread once the current transaction commits (so it reads the committed rows), closing that
    thread's own database connection when it is done."""
    from django.db import connection, transaction

    def _run():
        try:
            work()
        except Exception:
            logger.exception('Payroll background job failed')
        finally:
            connection.close()

    transaction.on_commit(lambda: threading.Thread(target=_run, daemon=True).start())


def email_dispatched_payslips(payslip_ids) -> None:
    """Email each employee their payslip with the PDF attached, one after another (a whole branch's PDFs are not rendered at
    once). One failure is logged and recorded in EmailLog by send_template_email, and the rest still go out. A payslip whose
    email already went out is skipped, so a resend running beside the first send never mails anyone twice.

    The payslip-email switch is checked HERE, in the function that sends, as well as where the work is queued: while payslip
    emails are off (settings.PAYSLIP_EMAIL_ENABLED, temporarily) a job queued earlier, a retry or any other caller sends nothing,
    renders no PDF and opens no mail connection. A payslip dispatched while they were off is never emailed, even once they
    are back on."""
    from apps.accounts.utils import send_template_email
    from apps.payroll.models import EmployeePayslip
    from apps.payroll.services_payslip_email import is_already_emailed, payslip_emails_enabled
    from apps.payroll.services_payslip_pdf import payslip_pdf_file

    if not payslip_emails_enabled():
        logger.info('Payslip emails are switched off (PAYSLIP_EMAIL_ENABLED): %s payslip email(s) not sent', len(payslip_ids))
        return
    company_name = _company_name()
    link = _portal_link_html(MY_PAYSLIPS_PATH, 'Open my payslips')
    for payslip in EmployeePayslip.objects.filter(pk__in=payslip_ids).select_related('employee', 'cycle'):
        employee = payslip.employee
        if not employee.email or payslip.email_skipped_at or is_already_emailed(payslip):
            continue
        try:
            filename, pdf_bytes = payslip_pdf_file(payslip)
            send_template_email(
                recipient_email=employee.email,
                template_name='payslip_dispatched',
                context={
                    'employee_name': escape(employee.full_name or employee.email),
                    'period': _period(payslip.cycle),
                    'pay_date': format_date_display(payslip.cycle.pay_date),
                    'query_deadline': _deadline(payslip) or 'the date shown in the portal',
                    'payslips_link': link,
                    'company_name': company_name,
                },
                extra_attachments=[(filename, pdf_bytes, 'application/pdf')],
                module='payroll',
            )
        except Exception:
            logger.exception('Failed to email dispatched payslip %s', payslip.pk)


def notify_payslips_dispatched(payslip_ids) -> None:
    """Every employee whose payslip was just dispatched: a bell notice now, and an email with their payslip PDF attached once
    the dispatch has committed (rendered and sent on a background thread, so a large branch does not hold up the request).
    While payslip emails are switched off (settings.PAYSLIP_EMAIL_ENABLED) only the bell notice goes out: no email is queued."""
    from apps.payroll.models import EmployeePayslip
    from apps.payroll.services_payslip_email import payslip_emails_enabled

    payslip_ids = list(payslip_ids)
    # TEMPORARY-HIDE-PAYSLIPS: employees cannot open their payslips for now, so they are not told one is ready. Uncomment to
    # send the notice again.
    # for payslip in EmployeePayslip.objects.filter(pk__in=payslip_ids).select_related('employee', 'cycle'):
    #     deadline = _deadline(payslip)
    #     _notify(
    #         payslip.employee, 'Your payslip is ready',
    #         f'Your payslip for {_period(payslip.cycle)} is ready. '
    #         + (f'If anything looks wrong, raise a query by {deadline}.' if deadline else 'If anything looks wrong, raise a query.'),
    #         ref_id=f'payslip:{payslip.pk}', is_for_approver=False, notification_type='payslip_ready',
    #     )
    if payslip_ids and payslip_emails_enabled():
        _after_commit_in_background(lambda: email_dispatched_payslips(payslip_ids))


def email_payslips_again(payslip_ids) -> None:
    """HR's "Resend emails" (views/payslip_emails.py): the dispatch email again, PDF attached, sent on a background thread
    once the request commits. Nothing is queued while payslip emails are switched off (the view refuses before this)."""
    from apps.payroll.services_payslip_email import payslip_emails_enabled

    payslip_ids = list(payslip_ids)
    if payslip_ids and payslip_emails_enabled():
        _after_commit_in_background(lambda: email_dispatched_payslips(payslip_ids))


def notify_payslip_query_raised(query) -> None:
    """The people who may answer this query (apps.payroll.payslip_queries): a bell notice and an email. The query text itself
    stays in the portal, not in the email."""
    from apps.payroll.payslip_queries import QUERIES_PATH, query_answerers

    employee = query.raised_by
    period = _period(query.payslip.cycle)
    who = f'{employee.full_name} ({employee.employee_id})' if employee.employee_id else employee.full_name
    link = _portal_link_html(QUERIES_PATH, 'Open Payslip Queries')
    for answerer in query_answerers(query):
        _notify(
            answerer, 'Payslip query raised', f'{who} raised a query on their payslip for {period}.',
            ref_id=f'payslip-query:{query.pk}', is_for_approver=True, notification_type='payslip_query_raised',
        )
        _send_email(answerer, 'payslip_query_raised', {
            'recipient_name': escape(answerer.full_name or answerer.email),
            'employee': escape(who),
            'period': period,
            'queries_link': link,
        })


def notify_payslip_query_answered(query) -> None:
    """The employee who raised the query: a bell notice and an email. HR's answer itself is read in the portal."""
    employee = query.raised_by
    period = _period(query.payslip.cycle)
    _notify(
        employee, 'Your payslip query was answered', f'HR answered your query on your payslip for {period}.',
        ref_id=f'payslip:{query.payslip_id}', is_for_approver=False, notification_type='payslip_query_answered',
    )
    _send_email(employee, 'payslip_query_answered', {
        'employee_name': escape(employee.full_name or employee.email),
        'period': period,
        'payslips_link': _portal_link_html(MY_PAYSLIPS_PATH, 'Open my payslips'),
    })
