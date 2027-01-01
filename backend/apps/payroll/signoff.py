"""What "a manager has a payroll attendance sign-off to do" means — defined once.

The sign-off email and bell, the daily reminder, the Attendance Approval list and the `has_payroll_signoff` access-token claim
(which lets the frontend route guard open Approvals for that person) all use pending_signoffs(), so a manager is never emailed
about a sign-off they cannot find and open. When these used separate rules, managers got a reminder every day and saw nothing.
"""
from __future__ import annotations

SIGNOFF_PATH = '/dashboard/approvals?section=attendance'

# Branch HR's L2 attendance sign-off without the rest of payroll.edit (settings, processing, marking paid): see can_hr_sign_off.
SIGNOFF_PERMISSION = 'payroll.attendance_signoff'


def holds_signoff_permission(user) -> bool:
    from core.permissions import has_perm

    return bool(user and getattr(user, 'pk', None)) and has_perm(user, SIGNOFF_PERMISSION)


def _is_own_branch_cycle(user, cycle) -> bool:
    """The cycle belongs to the person's branch. A company-wide cycle (no branch) never does. Branches are matched by name, the
    same way payroll scopes a cycle's employees (_eligible_employees_qs)."""
    branch = getattr(cycle, 'branch', None)
    return bool(branch and branch.branch_name and (user.branch or '').strip() == branch.branch_name)


def can_hr_sign_off(user, cycle) -> bool:
    """Whether a person may give the HR (L2) attendance sign-off on this cycle. payroll.edit holders and superusers keep exactly
    the rights they had; someone holding only payroll.attendance_signoff may sign a cycle of their own branch and nothing else."""
    from core.permissions import has_perm

    if not user or not getattr(user, 'pk', None):
        return False
    if getattr(user, 'is_superuser', False) or has_perm(user, 'payroll.edit'):
        return True
    return has_perm(user, SIGNOFF_PERMISSION) and _is_own_branch_cycle(user, cycle)


def can_override_l1(user) -> bool:
    """Whether a person may give the L1 (manager) attendance sign-off on behalf of managers who have not signed yet: a super
    admin only (admin request, 2026-12-08). payroll.edit is not enough: HR still waits for the managers, or signs L1 directly
    only on a cycle that has no manager to wait for. See apps.payroll.attendance_override."""
    return bool(user and getattr(user, 'pk', None) and getattr(user, 'is_superuser', False))


def approval_reason_required(user) -> bool:
    """A super admin's attendance approval, at L1 or L2, must say why (admin request, 2026-12-08). Managers and HR may still add
    an optional note. Enforced by AttendanceApprovalView; the Approvals screen marks the reason with a star."""
    return bool(user and getattr(user, 'pk', None) and getattr(user, 'is_superuser', False))


def signs_as_branch_hr(user, cycle) -> bool:
    """True when the person's only route to this cycle is the branch sign-off permission, so what they see must be limited to
    the cycle's branch (payroll.edit holders keep their wider view)."""
    from core.permissions import has_perm

    if not user or getattr(user, 'is_superuser', False) or has_perm(user, 'payroll.edit'):
        return False
    return can_hr_sign_off(user, cycle)


def pending_signoffs():
    """Sign-off rows still waiting on their manager: the cycle is awaiting attendance approval, the row is not yet approved, and
    the manager's account is active."""
    from apps.payroll.models import ManagerAttendanceApproval, PayrollCycle

    return ManagerAttendanceApproval.objects.filter(
        approved_at__isnull=True,
        cycle__status=PayrollCycle.STATUS_ATTENDANCE_PENDING,
        manager__is_active=True, manager__login_disabled=False,
    )


def awaits_signoff_from(cycle, *, has_open_own_row: bool, is_hr: bool, has_manager_rows: bool, l2_only: bool = False) -> bool:
    """Whether a person can act now on this attendance-pending cycle, by the rules AttendanceApprovalView applies: their own
    sign-off row is still open; or they are HR (payroll.edit) and the cycle is waiting on HR, either for the final L2 sign-off
    once L1 is complete, or for L1 itself when the cycle has no manager rows at all (HR then signs L1 directly). The Approvals
    overview counts these as "for me to act on"; a cycle still waiting on other managers is visible to HR but not theirs yet.
    `l2_only` is branch HR holding only payroll.attendance_signoff: they give the L2 sign-off, never the L1 stand-in."""
    if has_open_own_row:
        return True
    if not is_hr:
        return False
    if cycle.attendance_approved_by_l1_id:
        return not cycle.attendance_approved_by_l2_id
    return not has_manager_rows and not l2_only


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
