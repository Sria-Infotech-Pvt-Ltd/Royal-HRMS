"""Is Smart Geo Attendance applicable to this employee on this day? Reuses AIRA's own holiday, weekly-off, leave and
WFH lookups; changes nothing about them. A non-applicable day still stores evidence, it just is not credited."""
from datetime import date

NOT_APPLICABLE_REASONS = ('ON_APPROVED_LEAVE', 'WFH_APPROVED', 'HOLIDAY', 'WEEKLY_OFF')


def not_applicable_reason(employee, working_date: date) -> str | None:
    """The reason the day is not an office working day for this employee, or None when it is."""
    from apps.accounts.services_time_exclusion import is_time_excluded
    from apps.hrms.models import REQ_APPROVED, LeaveRequest, WorkFromHomeRequest

    if is_time_excluded(employee, working_date):
        return 'TIME_EXCLUDED'
    if LeaveRequest.objects.filter(
        employee=employee, status=REQ_APPROVED, start_date__lte=working_date, end_date__gte=working_date,
    ).exists():
        return 'ON_APPROVED_LEAVE'
    if WorkFromHomeRequest.approved_for(employee, working_date) is not None:
        return 'WFH_APPROVED'
    from core.cache_service import HolidayCacheService, WeeklyOffCacheService

    branch_name = getattr(employee, 'branch', '') or ''
    if working_date in HolidayCacheService.get_holiday_dates(working_date, working_date, branch_name):
        return 'HOLIDAY'
    if working_date.strftime('%A').lower() in WeeklyOffCacheService.get_effective(employee, working_date):
        return 'WEEKLY_OFF'
    return None
