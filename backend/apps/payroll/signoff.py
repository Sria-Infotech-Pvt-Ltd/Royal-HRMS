"""What "a manager has a payroll attendance sign-off to do" means — defined once.

The sign-off email and bell, the daily reminder, the Attendance Approval list and the `has_payroll_signoff` access-token claim
(which lets the frontend route guard open Approvals for that person) all use pending_signoffs(), so a manager is never emailed
about a sign-off they cannot find and open. When these used separate rules, managers got a reminder every day and saw nothing.
"""
from __future__ import annotations

SIGNOFF_PATH = '/dashboard/approvals?section=attendance'


def pending_signoffs():
    """Sign-off rows still waiting on their manager: the cycle is awaiting attendance approval, the row is not yet approved, and
    the manager's account is active."""
    from apps.payroll.models import ManagerAttendanceApproval, PayrollCycle

    return ManagerAttendanceApproval.objects.filter(
        approved_at__isnull=True,
        cycle__status=PayrollCycle.STATUS_ATTENDANCE_PENDING,
        manager__is_active=True,
    )


def has_pending_signoff(user) -> bool:
    if not user or not getattr(user, 'pk', None):
        return False
    return pending_signoffs().filter(manager=user).exists()


def signoff_link_html() -> str:
    """A link straight to the sign-off screen for the email, or '' when the company portal URL is not set (the email then still
    names the screen in words)."""
    from apps.accounts.services_frontend_url import PortalUrlNotConfigured, frontend_url

    try:
        url = frontend_url(SIGNOFF_PATH)
    except PortalUrlNotConfigured:
        return ''
    return f'<p><a href="{url}">Open Attendance Approval</a></p>'
