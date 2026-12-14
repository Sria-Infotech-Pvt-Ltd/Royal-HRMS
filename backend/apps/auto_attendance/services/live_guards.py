"""Read-only safety checks for the future LIVE bridge (see LIVE_MODE_DESIGN.md). Nothing here writes data or is called by a live path yet."""
from datetime import date

from apps.attendance.models import AttendanceFaceVerificationRules
from apps.auto_attendance.services import rules

# The payroll states that stop automatic writes are the rule `payroll_locking_statuses` (default and reasoning: services/rules.py;
# paid and closed can never be removed). The existing recalculation job locks only paid/closed; the bridge is stricter on purpose.


def payroll_period_locked(day: date) -> bool:
    """True when any payroll cycle covering `day` has already approved its attendance. Not scoped by branch or pay group: deny when unsure."""
    from apps.payroll.models import PayrollCycle
    return PayrollCycle.objects.filter(
        status__in=rules.get('payroll_locking_statuses'), cycle_start__lte=day, cycle_end__gte=day,
    ).exists()


def working_hours_cross_midnight() -> bool:
    """True when the company's working hours end at or before they start (an overnight policy). The official processor groups punches by
    calendar date, so the bridge does not write for it (decision 2026-12-14: overnight stays flagged for review, no official punches)."""
    from apps.attendance.services_attendance import _get_settings

    cfg = _get_settings()
    hours = getattr(cfg, 'working_hours', None) if cfg else None
    start, end = getattr(hours, 'shift_start', None), getattr(hours, 'shift_end', None)
    return bool(start and end and end <= start)


def daily_verification_covers_auto() -> bool:
    """The organisation-wide flag (decision D3). Off when no rules row exists."""
    return AttendanceFaceVerificationRules.objects.filter(daily_verification_covers_auto=True).exists()
