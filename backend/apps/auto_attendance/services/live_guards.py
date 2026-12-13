"""Read-only safety checks for the future LIVE bridge (see LIVE_MODE_DESIGN.md). Nothing here writes data or is called by a live path yet."""
from datetime import date

from apps.attendance.models import AttendanceFaceVerificationRules

# A payroll cycle in any of these states has already taken (or is taking) the month's attendance, so automatic writes must stop.
# Verified in apps/payroll/models.py: draft and attendance_pending still allow attendance changes; attendance_approved is the
# first state after attendance is signed off. The existing recalculation job locks only paid/closed; the bridge is stricter on purpose.
LOCKING_CYCLE_STATUSES = (
    'attendance_approved', 'processing', 'payslips_generated', 'query_window_open', 'paid', 'closed',
)


def payroll_period_locked(day: date) -> bool:
    """True when any payroll cycle covering `day` has already approved its attendance. Not scoped by branch or pay group: deny when unsure."""
    from apps.payroll.models import PayrollCycle
    return PayrollCycle.objects.filter(
        status__in=LOCKING_CYCLE_STATUSES, cycle_start__lte=day, cycle_end__gte=day,
    ).exists()


def daily_verification_covers_auto() -> bool:
    """The organisation-wide flag (decision D3). Off when no rules row exists."""
    return AttendanceFaceVerificationRules.objects.filter(daily_verification_covers_auto=True).exists()
