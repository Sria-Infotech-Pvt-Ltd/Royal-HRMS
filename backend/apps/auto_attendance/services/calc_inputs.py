"""Loads one employee-day from the database into the pure calculation engine's input (read-only)."""
from datetime import date, datetime, timedelta, timezone as dt_timezone

from django.utils import timezone

from apps.auto_attendance.calc import (
    AttendanceEventInput, CalculationInput, EligibilityTimeline, EligibilityTransition, OfficeVersionGeometry,
)
from apps.auto_attendance.models import AutoAttendanceEvent, AutoDailyAuthorization, BranchGeofenceVersion, EmployeeAutoEligibility
from apps.auto_attendance.services import corrections
from apps.auto_attendance.services.eligibility import history_transitions

DEFAULT_TIMEZONE = 'Asia/Kolkata'
CONTEXT_DAYS = 1  # events of the previous and next working day are loaded so overnight presence can carry over / close


def _ms(moment: datetime) -> int:
    return int(moment.astimezone(dt_timezone.utc).timestamp() * 1000)


def resolve_branch_id(employee_id, working_date: date):
    """The branch the day belongs to: the day's activation, else its first event, else the eligibility row covering it."""
    auth = AutoDailyAuthorization.objects.filter(employee_id=employee_id, working_date=working_date).first()
    if auth is not None:
        return auth.branch_id
    event = AutoAttendanceEvent.objects.filter(employee_id=employee_id, working_date=working_date).order_by('detected_at').first()
    if event is not None:
        return event.branch_id
    # End of the LOCAL working day (IST), not UTC midnight: UTC would count up to 5.5 hours of the next day.
    end_of_day = timezone.make_aware(datetime.combine(working_date + timedelta(days=1), datetime.min.time()), timezone.get_current_timezone())
    row = EmployeeAutoEligibility.objects.filter(employee_id=employee_id, effective_from__lt=end_of_day).order_by('-effective_from').first()
    return row.monitoring_branch_id if row else None


def _event_inputs(employee_id, working_date, branch_id) -> list[AttendanceEventInput]:
    rows = AutoAttendanceEvent.objects.filter(
        employee_id=employee_id, branch_id=branch_id,
        working_date__range=(working_date - timedelta(days=CONTEXT_DAYS), working_date + timedelta(days=CONTEXT_DAYS)),
    )
    return [
        AttendanceEventInput(
            id=str(row.pk), employee_uid=str(employee_id), office_id=str(branch_id), office_config_version=row.geofence_version_id,
            type=row.event_type, detected_at_ms=_ms(row.detected_at), received_at_ms=_ms(row.received_at), source=row.source,
            classification=row.classification, validation_status=row.validation_status, validation_flags=tuple(row.validation_flags),
            location_check=row.location_check, latitude=row.latitude, longitude=row.longitude, accuracy_meters=row.accuracy_meters,
            registration_generation=row.registration_generation,
        )
        for row in rows
    ]


def build_input(employee_id, working_date: date, as_of: datetime):
    """The engine input for the day, or None when the day has no branch context at all (nothing to calculate)."""
    branch_id = resolve_branch_id(employee_id, working_date)
    if branch_id is None:
        return None
    versions = list(BranchGeofenceVersion.objects.filter(branch_id=branch_id))
    tz = versions[0].timezone if versions else DEFAULT_TIMEZONE
    events = corrections.effective_events(
        employee_id, working_date, _event_inputs(employee_id, working_date, branch_id), office_id=str(branch_id),
        version=versions[-1].pk if versions else 1,
    )
    transitions = history_transitions(employee_id)
    timeline = EligibilityTimeline('BASELINE', [EligibilityTransition(t['effective_at_ms'], t['is_active']) for t in transitions]) if transitions else None
    auths = AutoDailyAuthorization.objects.filter(
        employee_id=employee_id, working_date__range=(working_date - timedelta(days=CONTEXT_DAYS), working_date + timedelta(days=CONTEXT_DAYS)),
    )
    return CalculationInput(
        employee_uid=str(employee_id), office_id=str(branch_id), timezone=tz, dates=[working_date.isoformat()],
        calculation_as_of_ms=_ms(as_of), events=events, eligibility=timeline,
        office_versions={v.pk: OfficeVersionGeometry(float(v.latitude), float(v.longitude), float(v.radius_meters)) for v in versions},
        verified_from_ms_by_date={a.working_date.isoformat(): _ms(a.verified_at) for a in auths},
    ), branch_id
