"""
My Attendance service layer.

Three services, each with a single responsibility:

  PunchService               — clock-in / clock-out business logic
  AttendanceProcessorService — converts raw punches into one AttendanceRecord per day
  AttendanceDashboardService — reads processed records for API responses (zero calculations)

The dashboard never touches AttendancePunch.  All computation happens in the
processor, which runs synchronously after every web punch.
"""
from __future__ import annotations

import logging
from datetime import date, datetime, time, timedelta
from typing import Optional
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone

from core.date_utils import format_date_display

_IST = ZoneInfo('Asia/Kolkata')

from apps.attendance.models import (
    AttendancePunch,
    AttendanceRecord,
    AttendanceSettings,
    PunchRulesPolicy,
)

logger = logging.getLogger(__name__)

# ─── Helpers ──────────────────────────────────────────────────────────────────

def pair_punches(punches: list) -> list[list]:
    """
    The ONE way a day's punches become In-to-Out pairs, used by the live timer and by the saved attendance record, so the two
    can never disagree. `punches` must be in time order. Each pair is [in_time, out_time]; out_time is None while still in.

    Normal days are one In then one Out per pair. Two cases come from approved corrections and HR edits, which add a punch next
    to an existing one:
      - a second In while a session is already open keeps the EARLIER In (the employee came early but punched late: the
        corrected start counts, not the late punch);
      - an Out with no session open, straight after a closed pair, extends that pair to the LATER Out (a corrected, later
        punch-out), and is ignored if it is not later.
    """
    pairs: list[list] = []
    open_in = None
    for punch in punches:
        if punch.punch_type == AttendancePunch.PUNCH_IN:
            if open_in is None:
                open_in = punch.punched_at
        elif open_in is not None:
            pairs.append([open_in, punch.punched_at])
            open_in = None
        elif pairs and punch.punched_at > pairs[-1][1]:
            pairs[-1][1] = punch.punched_at
    if open_in is not None:
        pairs.append([open_in, None])
    return pairs


def break_minutes_from(cfg) -> int:
    """Minutes the company takes off a finished day for the break (0 when none is configured)."""
    if cfg and hasattr(cfg, 'working_hours'):
        return cfg.working_hours.break_duration_minutes or 0
    return 0



def _get_settings() -> Optional[AttendanceSettings]:
    from core.cache_service import AttendanceSettingsCacheService
    return AttendanceSettingsCacheService.get()


def _minutes_to_display(minutes: int) -> str:
    """Converts 547 → '9h 07m' (format the frontend expects)."""
    if not minutes:
        return '—'
    h = minutes // 60
    m = minutes % 60
    return f'{h}h {m:02d}m'


def _time_to_display(t: Optional[time]) -> Optional[str]:
    """Converts time(9, 3) → '09:03'."""
    return t.strftime('%H:%M') if t else None


def _forgives_late(cfg) -> bool:
    """True when the company's late-mark rule excuses a late arrival once the full-day hours are worked (on by default)."""
    rules = getattr(cfg, 'late_mark_rules', None) if cfg else None
    return bool(rules and rules.forgive_late_when_full_hours)


def _calendar_short_minutes(status_key: str, rec) -> int:
    """The shortfall to show on a calendar day: only for a Present / Late day (a Half Day or Absent day has its own status)."""
    if rec is None or status_key not in (AttendanceRecord.STATUS_PRESENT, AttendanceRecord.STATUS_LATE):
        return 0
    return int(getattr(rec, 'short_minutes', 0) or 0)


def _short_display(minutes: int):
    """1h 20m / 40m for the "hours not completed" tag; None when there is no shortfall."""
    if not minutes:
        return None
    hours, rest = divmod(minutes, 60)
    return f'{hours}h {rest:02d}m' if hours else f'{rest}m'


def _ist_time(dt: datetime) -> time:
    """Return the IST wall-clock time for a UTC-aware datetime from punched_at.

    punched_at is stored as UTC (timezone.now()).  shift_start / shift_end in
    AttendanceWorkingHours are plain IST times.  Comparing them correctly requires
    converting the punch timestamp to IST before extracting the time component.
    """
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=ZoneInfo('UTC'))
    return dt.astimezone(_IST).time()


# ══════════════════════════════════════════════════════════════════════════════
#  PunchService
# ══════════════════════════════════════════════════════════════════════════════

class PunchService:
    """
    Handles Clock In and Clock Out with geofence validation.

    Rules enforced:
    - Cannot punch IN when already clocked in.
    - Cannot punch OUT when not clocked in.
    - Office mode: employee must be within branch geofence (if configured).
    - Full audit trail stored on every punch (GPS, IP, device, distance).
    - After each successful punch the processor runs to keep AttendanceRecord current.
    """

    @classmethod
    def _check_punch_sequence(cls, employee, today, punch_type: str) -> None:
        """Raises ValueError (user-facing) when this punch would break the In/Out order or the daily punch cap.

        PunchRulesPolicy.max_punch_count is admin-editable and validated (punch_mode='single' forces it to 1)."""
        if punch_type == AttendancePunch.PUNCH_IN and cls._is_clocked_in(employee, today):
            raise ValueError(
                'You are already clocked in. Please clock out before clocking in again.'
            )
        if punch_type == AttendancePunch.PUNCH_OUT and not cls._is_clocked_in(employee, today):
            raise ValueError(
                'You are not currently clocked in. Please clock in first.'
            )
        daily_cap = cls.daily_punch_cap()
        if daily_cap is not None:
            today_punch_count = AttendancePunch.objects.filter(
                employee=employee, punched_at__date=today,
            ).count()
            if today_punch_count >= daily_cap:
                raise ValueError(
                    f'You have reached the maximum number of punches for today '
                    f'({daily_cap}).'
                )

    @classmethod
    def record_punch(cls, employee, punch_data: dict) -> AttendancePunch:
        """
        Unified entry point for Clock In and Clock Out.

        punch_data keys (all from validated serializer):
          punch_type      — 'IN' | 'OUT'
          source          — 'web' | 'mobile' | 'voice' (self-service only; never exempts a face check)
          attendance_mode — 'office' | 'wfh' | 'field' | ...
          latitude        — float or None
          longitude       — float or None
          accuracy        — float or None
          device_time     — datetime or None
          device_name     — str
          device_id       — str
          browser         — str
          operating_system— str
          face_embedding  — list[float] or None (web/voice only — see FaceVerificationService)
          liveness_passed — bool or None (only meaningful alongside face_embedding)
          liveness_score  — float or None (only meaningful alongside face_embedding)
          capture_session_id — str (client-generated UUID per camera session; used
                                for FaceVerificationService's anti-replay check)
          is_secure       — bool (injected by the view from request.is_secure())
          ip_address      — str or None  (injected by the view from request)

        Raises ValueError with a user-facing message on validation failure.
        Raises PermissionError with a user-facing message on geofence or
        face-verification failure.
        """
        from apps.attendance.services_geofencing import GeofencingService
        from apps.attendance.services_face_antispoofing import FaceAntiSpoofingGuard
        from apps.attendance.services_face_matching import FaceVerificationBlockedError, FaceVerificationService

        now        = timezone.now()
        today      = timezone.localdate()   # IST calendar date — not now.date() (UTC)
        punch_type = punch_data['punch_type']
        source     = punch_data.get('source', AttendancePunch.SOURCE_WEB)
        mode       = punch_data.get('attendance_mode', AttendancePunch.MODE_OFFICE)

        # ── Employment stage: nobody may punch before joining, with no joining date, or after an approved last day ──
        from apps.accounts.services_lifecycle_status import ACTION_PUNCH, block_message
        blocked = block_message(employee, ACTION_PUNCH)
        if blocked:
            raise ValueError(blocked)

        # ── HR's "requirements before marking attendance" (profile photo, ...): only a BLOCK-mode, unmet, un-waived one refuses ──
        from apps.attendance.services_requirements import enforce_on_punch
        enforce_on_punch(employee, punch_data)

        # ── Consecutive punch validation and daily punch-count cap ────────────
        # Checked before the geofence/face-verification work below, since there's no point doing either for a punch
        # that's going to be rejected anyway. Checked AGAIN under a per-employee lock just before the punch is saved
        # (see below), so two simultaneous requests cannot both pass.
        cls._check_punch_sequence(employee, today, punch_type)

        # ── Geofence validation ───────────────────────────────────────────────
        # Runs BEFORE face verification (matches apps/voice_commands
        # /conversation_clock_in_face.py's already-reasoned ordering — see
        # that module's docstring). A punch from outside an office branch's
        # geofence is rejected for that reason specifically, rather than an
        # employee who's simply in the wrong place also having their face
        # capture attempted/fail first and seeing a confusing face-related
        # error that has nothing to do with the actual blocker.
        geo = GeofencingService.validate(
            employee=employee,
            attendance_mode=mode,
            employee_lat=punch_data.get('latitude'),
            employee_lon=punch_data.get('longitude'),
            employee_accuracy=punch_data.get('accuracy'),
        )
        if not geo.is_allowed:
            raise PermissionError(geo.rejection_message)

        # ── Face verification (every source, IN and OUT, when Face ID is on;
        #    see FaceVerificationService.verify_for_punch) ─────────────────────
        face = FaceVerificationService.verify_for_punch(
            employee, source, punch_data.get('face_embedding'),
            capture_session_id=punch_data.get('capture_session_id') or '',
            liveness_passed=punch_data.get('liveness_passed'),
            liveness_score=punch_data.get('liveness_score'),
            is_secure=punch_data.get('is_secure', True),
        )
        if face.required and not face.embedding_provided:
            raise ValueError(face.rejection_message)
        if face.required and face.embedding_provided and not face.is_match:
            if face.blocked:
                raise FaceVerificationBlockedError(face.rejection_message, face.retry_after_seconds)
            raise PermissionError(face.rejection_message)

        # ── Persist punch with full audit trail ───────────────────────────────
        with transaction.atomic():
            # Serialise this employee's punches and re-check the order and cap now that nobody else can slip one in: the
            # checks above ran before the (slower) geofence and face work, so two simultaneous requests could both pass them.
            # Failed face attempts were already saved outside this block, so the lockout still counts them.
            get_user_model().objects.select_for_update().filter(pk=employee.pk).first()
            cls._check_punch_sequence(employee, today, punch_type)
            punch = AttendancePunch.objects.create(
                employee=employee,
                branch=geo.branch,
                punch_type=punch_type,
                punched_at=now,
                device_time=punch_data.get('device_time'),
                source=punch_data.get('source', AttendancePunch.SOURCE_WEB),
                attendance_mode=mode,
                latitude=punch_data.get('latitude'),
                longitude=punch_data.get('longitude'),
                accuracy=punch_data.get('accuracy'),
                calculated_distance=geo.calculated_distance,
                is_inside_geofence=geo.is_inside_geofence,
                ip_address=punch_data.get('ip_address'),
                browser=punch_data.get('browser', ''),
                operating_system=punch_data.get('operating_system', ''),
                device_name=punch_data.get('device_name', ''),
                device_id=punch_data.get('device_id', ''),
                face_verified=face.is_match if face.required else False,
                face_match_distance=face.distance,
                face_fallback=face.fallback,
            )
            if face.fallback:
                _audit_punch_without_face(punch, employee)

        if face.required and face.is_match:
            # This face evidence has now authorised a punch: it can never authorise another (replayed request, or an IN
            # capture reused for the OUT). Marked only after the punch is saved, so a failed save can be retried.
            FaceAntiSpoofingGuard.consume_embedding(employee, punch_data.get('face_embedding'))
            # A very confident, live, in-geofence punch may become an extra face reference (off unless
            # FACE_AUTO_TEMPLATE_LEARNING is on; never raises - see services_face_templates).
            from apps.attendance.services_face_templates import learn_from_verified_punch

            learn_from_verified_punch(
                employee, face.registration_id, punch_data.get('face_embedding'),
                distance=face.distance, anchor_distance=face.anchor_distance,
                liveness_passed=punch_data.get('liveness_passed'),
                capture_session_id=punch_data.get('capture_session_id') or '',
            )

        # WFH-mode punches already resolved WorkFromHomeRequest.approved_for()
        # once above (via GeofencingService._validate_wfh) — passed straight
        # through so process_day() doesn't run that same query again for the
        # same employee/date. Every other mode leaves this unset and
        # process_day() resolves it itself, unchanged.
        process_day_kwargs = {}
        if mode == AttendancePunch.MODE_WFH:
            process_day_kwargs['wfh_request'] = geo.wfh_request

        record = AttendanceProcessorService.process_day(employee, today, **process_day_kwargs)
        _write_punch_audit(punch, record, employee, today)
        logger.info(
            'Punch %s: employee=%s mode=%s geofence=%s distance=%sm',
            punch_type, employee.pk, mode,
            geo.is_inside_geofence, geo.calculated_distance,
        )
        return punch

    @staticmethod
    def daily_punch_cap() -> Optional[int]:
        """Punch events allowed per day by the default active policy (In and Out each count as one); None when no policy is set."""
        policy = PunchRulesPolicy.objects.filter(is_default=True, is_active=True).first()
        return policy.max_punch_count if policy else None

    @classmethod
    def is_day_complete(cls, employee, for_date: date) -> bool:
        """True once the person is punched out and the daily cap leaves no room for another punch (one In and one Out a day)."""
        cap = cls.daily_punch_cap()
        if cap is None or cls._is_clocked_in(employee, for_date):
            return False
        used = AttendancePunch.objects.filter(employee=employee, punched_at__date=for_date).count()
        return used >= cap

    @classmethod
    def get_today_session(cls, employee) -> dict:
        """
        Returns all data needed to render ClockWidget:
          is_clocked_in, punches[], total_seconds, session_seconds
        """
        now   = timezone.now()
        today = timezone.localdate()   # IST calendar date
        cfg   = _get_settings()

        punches = list(
            AttendancePunch.objects
            .select_related('branch')
            .filter(employee=employee, punched_at__date=today)
            .order_by('punched_at')
        )

        is_clocked_in = cls._is_clocked_in(employee, today)

        punch_list = [
            {
                'type':                p.punch_type,
                'time':                p.punch_time_display,
                'location':            _build_location_label(employee, p),
                'attendance_mode':     p.attendance_mode,
                'is_inside_geofence':  p.is_inside_geofence,
                'calculated_distance': float(p.calculated_distance) if p.calculated_distance is not None else None,
            }
            for p in punches
        ]

        total_seconds   = cls._compute_total_seconds(punches, now)
        session_seconds = cls._compute_session_seconds(punches, now, is_clocked_in)

        return {
            'is_clocked_in':   is_clocked_in,
            # True once today's last allowed punch is used and the person is out: screens show "Day Complete", not a Punch button.
            'is_day_complete': cls.is_day_complete(employee, today),
            # The live timer is gross. The saved record takes the company's break off: `break_seconds` is that break and
            # `worked_minutes` is the finished-pairs figure after it, identical to the record's total_working_minutes.
            'break_seconds':   break_minutes_from(cfg) * 60,
            'worked_minutes':  cls._worked_minutes_net(punches, cfg),
            'punches':         punch_list,
            'total_seconds':   total_seconds,
            'session_seconds': session_seconds,
            'date_display':    f"{today.strftime('%A')}, {format_date_display(today)}",
        }

    # ── Private helpers ───────────────────────────────────────────────────────

    @staticmethod
    def _is_clocked_in(employee, for_date: date) -> bool:
        """
        An employee is clocked in if the last punch of the day is an IN.
        """
        last = (
            AttendancePunch.objects
            .filter(employee=employee, punched_at__date=for_date)
            .order_by('-punched_at')
            .values_list('punch_type', flat=True)
            .first()
        )
        return last == AttendancePunch.PUNCH_IN

    @staticmethod
    def _compute_total_seconds(punches: list, now: datetime) -> int:
        """
        Seconds worked today (gross, before the break): every finished pair plus any open session still running.
        """
        total = 0
        for start, end in pair_punches(punches):
            total += int(((end or now) - start).total_seconds())
        return total

    @staticmethod
    def _compute_session_seconds(punches: list, now: datetime, is_clocked_in: bool) -> int:
        """Seconds since the current open session began (the earliest In of it)."""
        if not is_clocked_in:
            return 0
        pairs = pair_punches(punches)
        if pairs and pairs[-1][1] is None:
            return int((now - pairs[-1][0]).total_seconds())
        return 0

    @staticmethod
    def _worked_minutes_net(punches: list, cfg) -> int:
        """
        The same figure the saved attendance record shows: whole minutes of the finished pairs, less the break. Exposed so the
        screen can show, after punch-out, exactly the number the record holds (the live timer is gross, this is net).
        """
        closed = sum(int((end - start).total_seconds() / 60) for start, end in pair_punches(punches) if end is not None)
        return max(0, closed - break_minutes_from(cfg))


# ══════════════════════════════════════════════════════════════════════════════
#  AttendanceProcessorService
# ══════════════════════════════════════════════════════════════════════════════

class AttendanceProcessorService:
    """
    Converts raw punches into a single AttendanceRecord for (employee, date).

    Called synchronously after every web punch.  For batch/backfill, call
    process_day() directly from a management command.
    """

    # Sentinel distinct from a real "no approved request" answer (None) —
    # lets process_day() tell "caller didn't resolve this" (run the query)
    # apart from "caller already resolved it, and it's None" (skip the
    # query). See PunchService.record_punch()'s wfh_request_kwargs for the
    # one caller that passes an already-resolved value.
    _WFH_REQUEST_NOT_RESOLVED = object()

    @classmethod
    def process_day(cls, employee, for_date: date, wfh_request=_WFH_REQUEST_NOT_RESOLVED) -> AttendanceRecord:
        """Build or update the AttendanceRecord for this employee on this date."""
        cfg         = _get_settings()
        branch_name = getattr(employee, 'branch', '') or ''
        punches     = list(
            AttendancePunch.objects
            .filter(employee=employee, punched_at__date=for_date)
            .order_by('punched_at')
        )

        # Holiday check takes priority over weekly off and punch calculation
        if cls._is_holiday(for_date, branch_name):
            record_data = {
                'status':                AttendanceRecord.STATUS_HOLIDAY,
                'first_punch_in':        None,
                'last_punch_out':        None,
                'total_working_minutes': 0,
                'overtime_minutes':      0,
                'short_minutes':         0,
                'is_late':               False,
                'is_early_exit':         False,
                'note':                  cls._holiday_name(for_date, branch_name),
            }
        # Weekly off with no punches → mark weekly_off, not absent
        elif not punches and cls._is_weekly_off(employee, for_date):
            record_data = {
                'status':                AttendanceRecord.STATUS_WEEKLY_OFF,
                'first_punch_in':        None,
                'last_punch_out':        None,
                'total_working_minutes': 0,
                'overtime_minutes':      0,
                'short_minutes':         0,
                'is_late':               False,
                'is_early_exit':         False,
                'note':                  'Weekly off',
            }
        else:
            record_data = cls._calculate(punches, for_date, cfg)

        # work_mode is orthogonal to status (presence/absence) — a day can be
        # "present" and "wfh" at once — so it's derived here on every
        # (re)build of the record, not just set once at leave-style approval
        # time, the same lookup punch-time geofence validation uses.
        if wfh_request is cls._WFH_REQUEST_NOT_RESOLVED:
            from apps.hrms.models import WorkFromHomeRequest
            wfh_request = WorkFromHomeRequest.approved_for(employee, for_date)
        record_data['work_mode'] = (
            AttendanceRecord.WORK_MODE_WFH if wfh_request else AttendanceRecord.WORK_MODE_OFFICE
        )

        record, _ = AttendanceRecord.objects.update_or_create(
            employee=employee,
            date=for_date,
            defaults=record_data,
        )
        return record

    @staticmethod
    def _is_holiday(for_date: date, branch_name: str = '') -> bool:
        """Return True if for_date is an active holiday for this branch.

        Routed through HolidayCacheService (same cache _holiday_name already
        uses right below) instead of querying Holiday directly — this method
        runs on every punch, and was the one direct DB round-trip left in
        this class for an otherwise rarely-changing table."""
        from core.cache_service import HolidayCacheService
        return for_date in HolidayCacheService.get_holiday_dates(for_date, for_date, branch_name)

    @staticmethod
    def _holiday_name(for_date: date, branch_name: str = '') -> str:
        """Returns the specific holiday's name for for_date, falling back to 'Holiday'."""
        from core.cache_service import HolidayCacheService
        holidays = HolidayCacheService.get_holidays_with_names(for_date, for_date, branch_name)
        return holidays[0]['name'] if holidays else 'Holiday'

    @staticmethod
    def _is_weekly_off(employee, for_date: date) -> bool:
        """
        Return True if `for_date` is a configured weekly off day for `employee`.

        Resolves via the centralized WeeklyOffCacheService.get_effective():
        the employee's own EmployeeWeeklyOffAssignment (if one covers this
        date) takes priority, falling back to the org-wide default (unchanged
        from before this method resolved employee-specific assignments).
        """
        from core.cache_service import WeeklyOffCacheService
        day_name = for_date.strftime('%A').lower()   # 'monday' … 'sunday'
        return day_name in WeeklyOffCacheService.get_effective(employee, for_date)

    # ── Calculation ───────────────────────────────────────────────────────────

    @classmethod
    def _calculate(cls, punches: list, for_date: date, cfg) -> dict:
        """
        Returns a dict suitable for AttendanceRecord.objects.update_or_create(defaults=...).
        """
        if not punches:
            return cls._no_punch_record(for_date, cfg)

        # Pair IN→OUT punches (the same pairing the live timer uses)
        pairs = pair_punches(punches)

        if not pairs:
            return cls._no_punch_record(for_date, cfg)

        first_in = pairs[0][0]
        last_out = pairs[-1][1]

        # Net working minutes: sum all closed pairs only
        closed_minutes = sum(
            int((out - in_).total_seconds() / 60)
            for in_, out in pairs
            if out is not None
        )

        has_open_session  = any(out is None for _, out in pairs)
        has_complete_pair = any(out is not None for _, out in pairs)
        return cls._result_from_totals(
            _ist_time(first_in), _ist_time(last_out) if last_out else None,
            closed_minutes, has_open_session, has_complete_pair, cfg,
        )

    @classmethod
    def evaluate_times(cls, punch_in: Optional[time], punch_out: Optional[time], cfg) -> dict:
        """Same result as a live day, for a day known only by its IN / OUT wall-clock (IST) times - the HR CSV import.

        Uses the same Punch Rules, break deduction, grace and overtime as live punching, so an imported day and a punched
        day with the same hours get the same status. No usable OUT (missing, or not after the IN) is Absent with 0 minutes,
        as the import has always treated it.
        """
        if not punch_in or not punch_out or punch_out <= punch_in:
            return {
                'status': AttendanceRecord.STATUS_ABSENT, 'first_punch_in': punch_in, 'last_punch_out': punch_out,
                'total_working_minutes': 0, 'overtime_minutes': 0, 'short_minutes': 0, 'is_late': False,
                'is_early_exit': False, 'note': '',
            }
        anchor = date(2000, 1, 3)
        closed_minutes = int((datetime.combine(anchor, punch_out) - datetime.combine(anchor, punch_in)).total_seconds() / 60)
        return cls._result_from_totals(punch_in, punch_out, closed_minutes, False, True, cfg)

    @classmethod
    def _result_from_totals(
        cls, first_in: time, last_out: Optional[time], closed_minutes: int,
        has_open_session: bool, has_complete_pair: bool, cfg,
    ) -> dict:
        """Break, late, early exit, status, overtime and note from a day's totals. The one place those rules live."""
        # Deduct break if configured
        net_minutes = max(0, closed_minutes - break_minutes_from(cfg))

        # Determine status
        is_late             = cls._check_late(first_in, cfg)
        is_early_exit       = cls._check_early_exit(last_out, cfg)
        status              = cls._resolve_status(
            net_minutes, is_late, cfg, has_open_session, has_complete_pair
        )

        # Overtime
        ot_minutes = cls._calc_overtime(net_minutes, cfg)

        # Hours not completed: minutes short of the full-day minimum on a finished day (0 while still clocked in).
        min_full = cls._punch_thresholds(cfg)[0]
        short_minutes = max(0, min_full - net_minutes) if has_complete_pair and not has_open_session else 0

        note = ''
        if is_late:
            grace = cfg.working_hours.grace_period_minutes if cfg and hasattr(cfg, 'working_hours') else 0
            note = 'Grace exceeded' if grace else 'Late arrival'
            if status == AttendanceRecord.STATUS_PRESENT:
                note += ' - full hours completed, not counted as a late mark'

        return {
            'status':                status,
            'first_punch_in':        first_in,
            'last_punch_out':        last_out,
            'total_working_minutes': net_minutes,
            'overtime_minutes':      ot_minutes,
            'short_minutes':         short_minutes,
            'is_late':               is_late,
            'is_early_exit':         is_early_exit,
            'note':                  note,
        }

    @staticmethod
    def _no_punch_record(for_date: date, cfg) -> dict:
        """Status for a working day with zero punches."""
        return {
            'status':                AttendanceRecord.STATUS_ABSENT,
            'first_punch_in':        None,
            'last_punch_out':        None,
            'total_working_minutes': 0,
            'overtime_minutes':      0,
            'short_minutes':         0,
            'is_late':               False,
            'is_early_exit':         False,
            'note':                  'No punch recorded',
        }

    @staticmethod
    def _check_late(punch_in_time: time, cfg) -> bool:
        if not cfg or not hasattr(cfg, 'working_hours'):
            return False
        wh = cfg.working_hours
        grace_end = (
            datetime.combine(date.today(), wh.shift_start)
            + timedelta(minutes=wh.grace_period_minutes)
        ).time()
        return punch_in_time > grace_end

    @staticmethod
    def _check_early_exit(punch_out_time: Optional[time], cfg) -> bool:
        if not punch_out_time or not cfg or not hasattr(cfg, 'working_hours'):
            return False
        wh = cfg.working_hours
        grace_minutes = 30
        if hasattr(cfg, 'punch_rules'):
            grace_minutes = cfg.punch_rules.early_exit_grace_minutes
        early_threshold = (
            datetime.combine(date.today(), wh.shift_end)
            - timedelta(minutes=grace_minutes)
        ).time()
        return punch_out_time < early_threshold

    @staticmethod
    def _resolve_status(
        net_minutes: int,
        is_late: bool,
        cfg,
        has_open_session: bool = False,
        has_complete_pair: bool = False,
    ) -> str:
        # Still clocked in — mark present/late immediately, don't wait for hours
        if has_open_session:
            return AttendanceRecord.STATUS_LATE if is_late else AttendanceRecord.STATUS_PRESENT

        min_full, min_half, short_as_half = AttendanceProcessorService._punch_thresholds(cfg)

        if net_minutes >= min_full:
            if is_late and _forgives_late(cfg):
                return AttendanceRecord.STATUS_PRESENT   # arrived late but completed the full hours: a full, on-time-equivalent day
            return AttendanceRecord.STATUS_LATE if is_late else AttendanceRecord.STATUS_PRESENT
        if net_minutes > min_half and not short_as_half:
            # Above the half-day limit but short of a full day: still a present day. The shortfall is recorded as
            # short_minutes ("hours not completed") instead of halving the day.
            return AttendanceRecord.STATUS_LATE if is_late else AttendanceRecord.STATUS_PRESENT
        # At or below the half-day limit (or any short day, when short_hours_as_half_day is on). Someone who physically
        # clocked in and out is floored at half_day, never absent.
        if has_complete_pair:
            return AttendanceRecord.STATUS_HALF_DAY
        return AttendanceRecord.STATUS_ABSENT

    @staticmethod
    def _punch_thresholds(cfg) -> tuple:
        """(full-day minutes, half-day-limit minutes, short days count as half day?) from the saved Punch Rules; the built-in
        defaults only when no settings are saved. The one place these three values are read."""
        pr = getattr(cfg, 'punch_rules', None) if cfg else None
        if pr is None:
            return 480, 240, False
        return (
            int(float(pr.min_hours_full_day) * 60), int(float(pr.min_hours_half_day) * 60),
            bool(getattr(pr, 'short_hours_as_half_day', False)),
        )

    @staticmethod
    def _calc_overtime(net_minutes: int, cfg) -> int:
        if not cfg or not hasattr(cfg, 'overtime_rules'):
            return 0
        threshold = int(float(cfg.overtime_rules.ot_threshold_hours) * 60)
        return max(0, net_minutes - threshold)


# Status → hex colour used by CalendarGrid and DayRecordSerializer
# Statuses that mean the person worked the day (see AttendanceDashboardService._classify_day).
_WORKED_STATUSES = (AttendanceRecord.STATUS_PRESENT, AttendanceRecord.STATUS_LATE, AttendanceRecord.STATUS_HALF_DAY)

_STATUS_COLOR: dict[str, str] = {
    AttendanceRecord.STATUS_PRESENT:    '#22c55e',   # green-500
    AttendanceRecord.STATUS_LATE:       '#f59e0b',   # amber-500
    AttendanceRecord.STATUS_ABSENT:     '#ef4444',   # red-500
    AttendanceRecord.STATUS_HALF_DAY:   '#f97316',   # orange-500
    AttendanceRecord.STATUS_WEEKLY_OFF: '#94a3b8',   # slate-400
    AttendanceRecord.STATUS_HOLIDAY:    '#a855f7',   # purple-500
    AttendanceRecord.STATUS_ON_LEAVE:   '#3b82f6',   # blue-500
    AttendanceRecord.STATUS_INCOMPLETE: '#f59e0b',   # amber-500 (same as late)
    AttendanceRecord.STATUS_NOT_EMPLOYED: '#cbd5e1', # slate-300 -- deliberately lighter/more neutral than Weekly Off's slate-400
}


# ══════════════════════════════════════════════════════════════════════════════
#  AttendanceDashboardService
# ══════════════════════════════════════════════════════════════════════════════

class AttendanceDashboardService:
    """
    Reads AttendanceRecord to power the dashboard. Zero calculations here.
    Every value was already computed by the processor.
    """

    @classmethod
    def get_stats(cls, employee, year: int, month: int) -> dict:
        """
        Powers the four stat cards on the My Attendance page.

        Counts every day of the month via the same day-by-day classification
        get_calendar()/get_monthly_summary() use (see _classify_day) — not
        just days that happen to already have an AttendanceRecord row. A day
        with no punch at all only ever gets a stored 'absent' record if
        someone later runs Reprocess; nothing creates one automatically, so
        deriving working_days/lop_pending from `records` alone silently
        dropped every un-punched working day, undercounting both and
        inflating attendance_percentage — the same bug get_monthly_summary
        was fixed for.
        """
        import calendar as _cal
        _, days_in_month = _cal.monthrange(year, month)
        month_start   = date(year, month, 1)
        month_end     = date(year, month, days_in_month)
        today         = timezone.localdate()
        branch_name   = getattr(employee, 'branch', '') or ''
        records_list  = cls._month_records(employee, year, month)
        records       = {r.date: r for r in records_list}
        leave_dates   = cls._leave_dates(employee, month_start, month_end)
        holiday_dates = cls._holiday_dates(month_start, month_end, branch_name)
        off_dates     = cls._weekly_off_dates(employee, month_start, month_end)
        date_of_joining, last_working_day = cls._employment_window(employee)
        shift_end     = cls._today_shift_end()

        working_days = days_present = lop_pending = missing_punch = 0
        late_dates: list[date] = []
        for day_num in range(1, days_in_month + 1):
            cur = date(year, month, day_num)
            if cur > today:
                continue
            rec = records.get(cur)
            key = cls._classify_day(
                cur, rec, holiday_dates, off_dates, leave_dates, today,
                date_of_joining, last_working_day, shift_end,
            )
            if key not in (
                AttendanceRecord.STATUS_WEEKLY_OFF, AttendanceRecord.STATUS_HOLIDAY,
                AttendanceRecord.STATUS_NOT_EMPLOYED, None,
            ):
                working_days += 1
            if key in (AttendanceRecord.STATUS_PRESENT, AttendanceRecord.STATUS_LATE):
                days_present += 1
            elif key == AttendanceRecord.STATUS_ABSENT:
                lop_pending += 1
            elif key == AttendanceRecord.STATUS_INCOMPLETE:
                missing_punch += 1
            if key == AttendanceRecord.STATUS_LATE:
                late_dates.append(cur)

        late_arrivals = sum(1 for r in records_list if r.is_late)
        total_minutes = sum(r.total_working_minutes for r in records_list)
        avg_hours     = round(total_minutes / 60 / max(days_present, 1), 1)

        attendance_pct = (
            round(days_present / working_days * 100)
            if working_days else 0
        )

        # Expected minutes/day comes from the org's configured shift (start,
        # end, break deduction) — not a hardcoded number — falling back to a
        # standard 8h day only when no AttendanceWorkingHours row exists yet.
        settings_obj = _get_settings()
        working_hours = getattr(settings_obj, 'working_hours', None)
        if working_hours:
            shift_minutes = (
                (working_hours.shift_end.hour * 60 + working_hours.shift_end.minute)
                - (working_hours.shift_start.hour * 60 + working_hours.shift_start.minute)
                - working_hours.break_duration_minutes
            )
        else:
            shift_minutes = 8 * 60
        expected_minutes = working_days * max(shift_minutes, 0)
        work_hours_pct = (
            round(total_minutes / expected_minutes * 100)
            if expected_minutes else 0
        )

        # "Regularized" late arrivals: late-arrival dates this month that
        # already have an approved correction request against them.
        from apps.attendance.models import AttendanceCorrection
        late_arrivals_regularized = AttendanceCorrection.objects.filter(
            employee=employee, date__in=late_dates, status=AttendanceCorrection.STATUS_APPROVED,
        ).count() if late_dates else 0

        return {
            'days_present':      days_present,
            'late_arrivals':     late_arrivals,
            'lop_pending':       lop_pending,
            'avg_hours_per_day': avg_hours,
            'attendance_percentage': attendance_pct,
            'working_days':      working_days,
            'missing_punch':     missing_punch,
            'total_work_minutes': total_minutes,
            'work_hours_percentage': work_hours_pct,
            'late_arrivals_regularized': late_arrivals_regularized,
        }

    @classmethod
    def get_week_hours(cls, employee, week_start: date, week_end: date) -> dict:
        """
        Real hours logged this week, summed from actual AttendanceRecord rows
        (`total_working_minutes`) — not a fabricated number. `target_hours`
        is the standard 5-day, 8-hour work week (40h), the same assumption
        used everywhere else in this codebase that a generic target is
        needed; it is not this specific employee's contracted hours (no
        per-employee weekly-hours field exists), so it's a labeled default,
        not a per-person fact.
        """
        records = list(
            AttendanceRecord.objects
            .filter(employee=employee, date__gte=week_start, date__lte=week_end)
        )
        logged_minutes = sum(r.total_working_minutes for r in records)
        # The standard 40h week, less 8h for each holiday / weekly off / leave day (same rule as the timesheet screen).
        from apps.attendance.services_timesheet_week import day_context, expected_hours

        target = float(expected_hours(day_context(employee, week_start)))
        return {
            'hours_logged':  round(logged_minutes / 60, 1),
            'target_hours':  target,
            'week_start':    week_start.isoformat(),
            'week_end':      week_end.isoformat(),
        }

    @classmethod
    def get_monthly_summary(cls, employee, year: int, month: int) -> dict:
        """
        Powers the Monthly Summary grid (6-cell grid on the page).

        Counts every day of the month via the same day-by-day classification
        get_calendar() uses (see _classify_day) — not just days that happen
        to already have an AttendanceRecord row. A day with no punch at all
        only ever gets a stored 'absent' record if someone later runs
        Reprocess; nothing creates one automatically, so summing over
        `records` alone silently dropped every un-punched working day from
        Days Absent while the calendar (which classifies every day, recorded
        or not) correctly showed it red.
        """
        import calendar as _cal
        _, days_in_month = _cal.monthrange(year, month)
        month_start   = date(year, month, 1)
        month_end     = date(year, month, days_in_month)
        today         = timezone.localdate()
        branch_name   = getattr(employee, 'branch', '') or ''
        records       = {r.date: r for r in cls._month_records(employee, year, month)}
        leave_dates   = cls._leave_dates(employee, month_start, month_end)
        holiday_dates = cls._holiday_dates(month_start, month_end, branch_name)
        off_dates     = cls._weekly_off_dates(employee, month_start, month_end)
        date_of_joining, last_working_day = cls._employment_window(employee)
        shift_end     = cls._today_shift_end()

        working_days = days_present = days_absent = leave_days = half_days = 0
        ot_minutes = 0
        for day_num in range(1, days_in_month + 1):
            cur = date(year, month, day_num)
            if cur > today:
                continue
            rec = records.get(cur)
            key = cls._classify_day(
                cur, rec, holiday_dates, off_dates, leave_dates, today,
                date_of_joining, last_working_day, shift_end,
            )
            if key not in (
                AttendanceRecord.STATUS_WEEKLY_OFF, AttendanceRecord.STATUS_HOLIDAY,
                AttendanceRecord.STATUS_NOT_EMPLOYED, None,
            ):
                working_days += 1
            if key in (AttendanceRecord.STATUS_PRESENT, AttendanceRecord.STATUS_LATE):
                days_present += 1
            elif key == AttendanceRecord.STATUS_ABSENT:
                days_absent += 1
            elif key == AttendanceRecord.STATUS_ON_LEAVE:
                leave_days += 1
            elif key == AttendanceRecord.STATUS_HALF_DAY:
                half_days += 1
            if rec:
                ot_minutes += rec.overtime_minutes
        ot_hours_display = _minutes_to_display(ot_minutes) if ot_minutes else '0h'

        return {
            'working_days': working_days,
            'days_present': days_present,
            'days_absent':  days_absent,
            'leave_days':   leave_days,
            'half_days':    half_days,
            'ot_hours':     ot_hours_display,
        }

    @classmethod
    def get_calendar(cls, employee, year: int, month: int) -> dict:
        """
        Returns per-day data keyed by day number (int) for every day of the month.
        Covers weekly-off days, approved leaves, and missing-clock-out (regularization).
        Shape matches CalendarGrid's Record<number, DayRecord>.
        """
        import calendar as _cal
        _, days_in_month = _cal.monthrange(year, month)
        month_start   = date(year, month, 1)
        month_end     = date(year, month, days_in_month)
        today         = timezone.localdate()
        branch_name   = getattr(employee, 'branch', '') or ''
        records       = {r.date: r for r in cls._month_records(employee, year, month)}
        leave_dates   = cls._leave_dates(employee, month_start, month_end)
        holiday_names = cls._holiday_names(month_start, month_end, branch_name)
        holiday_dates = set(holiday_names.keys())
        off_dates     = cls._weekly_off_dates(employee, month_start, month_end)
        pending_dates = cls._pending_correction_dates(employee, year, month)
        date_of_joining, last_working_day = cls._employment_window(employee)
        shift_end     = cls._today_shift_end()
        late_after    = cls._late_after_text()

        days: dict[int, dict] = {}
        for day_num in range(1, days_in_month + 1):
            entry = cls._build_day(
                day_num, year, month, records, leave_dates, off_dates,
                pending_dates, today, holiday_dates, holiday_names,
                date_of_joining, last_working_day, shift_end, late_after,
            )
            if entry is not None:
                days[day_num] = entry
        return {'days': days}

    @classmethod
    def get_history(cls, employee, year: int, month: int) -> list[dict]:
        """
        Returns the AttendanceHistory table rows for the given month,
        newest first.
        """
        records = (
            cls._month_records(employee, year, month)
        )
        rows = []
        for r in sorted(records, key=lambda x: x.date, reverse=True):
            can_regularize = r.status in (
                AttendanceRecord.STATUS_ABSENT,
                AttendanceRecord.STATUS_LATE,
                AttendanceRecord.STATUS_HALF_DAY,
                AttendanceRecord.STATUS_INCOMPLETE,
            ) and not cls._has_pending_correction(employee, r.date)

            rows.append({
                'date':          r.date.strftime('%d %b'),
                'day':           r.date.strftime('%a'),
                'clockIn':       r.clock_in_display or '—',
                'clockOut':      r.clock_out_display or '—',
                'hours':         r.total_hours_display,
                'status':        r.status_display,
                'canRegularize': can_regularize,
            })
        return rows

    @classmethod
    def get_recent_punches(cls, employee, limit: int = 3) -> list[dict]:
        """
        Powers the ESS "Recent punches" card — real IN/OUT events straight
        from AttendancePunch (device/web source, resolved branch or mode
        label), grouped by day, newest day first. Deliberately reads the raw
        punch log rather than AttendanceRecord: the processed record only
        keeps clock_in_display/clock_out_display strings, not which source
        or location each individual punch came from.
        """
        punches = list(
            AttendancePunch.objects
            .filter(employee=employee)
            .select_related('branch')
            .order_by('-punched_at')[:limit * 6]
        )
        by_date: dict[date, list[AttendancePunch]] = {}
        for p in punches:
            local_date = timezone.localtime(p.punched_at, _IST).date()
            by_date.setdefault(local_date, []).append(p)

        rows = []
        for day in sorted(by_date.keys(), reverse=True)[:limit]:
            day_punches = sorted(by_date[day], key=lambda x: x.punched_at)
            first_in = next((p for p in day_punches if p.punch_type == AttendancePunch.PUNCH_IN), None)
            last_out = next((p for p in reversed(day_punches) if p.punch_type == AttendancePunch.PUNCH_OUT), None)
            anchor = first_in or day_punches[0]

            if anchor.attendance_mode == AttendancePunch.MODE_WFH:
                location_label = 'Remote'
            elif anchor.attendance_mode == AttendancePunch.MODE_OFFICE:
                location_label = anchor.branch.branch_name if anchor.branch else '—'
            else:
                location_label = dict(AttendancePunch.ATTENDANCE_MODE_CHOICES).get(anchor.attendance_mode, '—')

            rows.append({
                'date':           day.strftime('%d %b'),
                'location':       location_label,
                'clockIn':        timezone.localtime(first_in.punched_at, _IST).strftime('%H:%M') if first_in else None,
                'clockOut':       timezone.localtime(last_out.punched_at, _IST).strftime('%H:%M') if last_out else None,
                'source':         dict(AttendancePunch.SOURCE_CHOICES).get(anchor.source, anchor.source),
                'status':         'COMPLETE' if last_out else 'PRESENT',
            })
        return rows

    # ── Private ───────────────────────────────────────────────────────────────

    @staticmethod
    def _month_records(employee, year: int, month: int) -> list[AttendanceRecord]:
        return list(
            AttendanceRecord.objects
            .filter(employee=employee, date__year=year, date__month=month)
            .order_by('date')
        )

    @staticmethod
    def _has_pending_correction(employee, for_date: date) -> bool:
        from apps.attendance.models import AttendanceCorrection
        return AttendanceCorrection.objects.filter(
            employee=employee,
            date=for_date,
            status=AttendanceCorrection.STATUS_PENDING,
        ).exists()

    @staticmethod
    def _pending_correction_dates(employee, year: int, month: int) -> set:
        """Single query for all pending corrections in the month (avoids N+1)."""
        from apps.attendance.models import AttendanceCorrection
        return set(
            AttendanceCorrection.objects
            .filter(
                employee=employee,
                date__year=year, date__month=month,
                status=AttendanceCorrection.STATUS_PENDING,
            )
            .values_list('date', flat=True)
        )

    @staticmethod
    def _leave_dates(employee, month_start: date, month_end: date) -> set:
        """Returns set of dates in [month_start, month_end] that have approved leave."""
        from apps.hrms.models import LeaveRequest, STATUS_APPROVED
        leave_dates: set = set()
        for lr in LeaveRequest.objects.filter(
            employee=employee,
            status=STATUS_APPROVED,
            start_date__lte=month_end,
            end_date__gte=month_start,
        ):
            cur = max(lr.start_date, month_start)
            end = min(lr.end_date, month_end)
            while cur <= end:
                leave_dates.add(cur)
                cur += timedelta(days=1)
        return leave_dates

    @staticmethod
    def _weekly_off_dates(employee, month_start: date, month_end: date) -> set[date]:
        """
        Actual calendar dates (not weekday names) that resolve as weekly-off
        for `employee` across [month_start, month_end] — per-day via the
        centralized resolver, since the employee's assigned pattern can change
        mid-month (that's the whole point of effective-dating). One query for
        the employee's assignment rows regardless of days-in-range.
        """
        from core.cache_service import WeeklyOffCacheService
        resolved = WeeklyOffCacheService.get_effective_range(employee, month_start, month_end)
        return {d for d, off_days in resolved.items() if d.strftime('%A').lower() in off_days}

    @staticmethod
    def _holiday_dates(month_start: date, month_end: date, branch_name: str = '') -> set:
        from core.cache_service import HolidayCacheService
        return HolidayCacheService.get_holiday_dates(month_start, month_end, branch_name)

    @staticmethod
    def _holiday_names(month_start: date, month_end: date, branch_name: str = '') -> dict:
        """Returns {date: holiday name} for the range — lets the calendar show which holiday it is."""
        from core.cache_service import HolidayCacheService
        holidays = HolidayCacheService.get_holidays_with_names(month_start, month_end, branch_name)
        return {h['date']: h['name'] for h in holidays}

    @staticmethod
    def _employment_window(employee) -> tuple:
        """(date_of_joining, last_working_day) for clipping the attendance
        window to when `employee` was actually employed. last_working_day
        comes from AlumniRecord (created once a separation is fully
        approved and the account deactivated — see
        apps.hrms.services_separation_v2.create_alumni_record); there is no
        shortcut field for it directly on User. None for either side means
        "no clipping needed" on that end."""
        date_of_joining = getattr(employee, 'date_of_joining', None)
        alumni_record = getattr(employee, 'alumni_record', None)
        last_working_day = alumni_record.last_working_day if alumni_record else None
        return date_of_joining, last_working_day

    @staticmethod
    def _late_after_text() -> Optional[str]:
        """The time after which a punch-in is late ("09:15": shift start plus the grace period), or None with no settings saved."""
        cfg = _get_settings()
        working_hours = getattr(cfg, 'working_hours', None) if cfg else None
        if working_hours is None:
            return None
        grace_end = datetime.combine(date.today(), working_hours.shift_start) + timedelta(minutes=working_hours.grace_period_minutes)
        return grace_end.strftime('%H:%M')

    @staticmethod
    def _today_shift_end() -> Optional[time]:
        """The configured shift end time, used only to decide whether
        *today* can reasonably be marked Absent yet (a day with a punch
        missing when the shift hasn't ended yet is not evidence of
        anything). None if no AttendanceWorkingHours is configured —
        callers must treat that as "no gate" the same as before this
        existed, not as "always gate"."""
        settings_obj  = _get_settings()
        working_hours = getattr(settings_obj, 'working_hours', None)
        return working_hours.shift_end if working_hours else None

    @staticmethod
    def _classify_day(
        cur: date, rec, holiday_dates: set, off_dates: set, leave_dates: set, today: date,
        date_of_joining: date = None, last_working_day: date = None, shift_end: time = None,
    ):
        """Status key for one calendar date, or None for a blank future day
        with no record. Shared by _build_day (get_calendar) and
        get_monthly_summary so the two can never classify the same day
        differently — a day with no AttendanceRecord row is 'absent' here
        exactly as it is on the calendar, not silently skipped.

        date_of_joining/last_working_day clip the window to when the
        employee was actually employed -- a day outside that window was
        never one they could have been expected to work, so it's reported
        as "Not Employed" rather than falling through to Absent (and,
        critically, is excluded from every caller's working_days/
        lop_pending counts the same way a future day already was).
        Checked first/unconditionally, ahead of holiday/weekly-off/leave,
        since none of those are meaningful before someone has even joined.

        shift_end gates ONLY `cur == today` with no record yet: if the
        configured shift hasn't ended, there's no reasonable way a punch
        could be missing yet, so it's treated like a blank future day
        instead of Absent (the reported "flags new joiners as Absent at
        midday" symptom, which actually affects every employee's *today*,
        not just new joiners)."""
        if date_of_joining and cur < date_of_joining:
            return AttendanceRecord.STATUS_NOT_EMPLOYED
        if last_working_day and cur > last_working_day:
            return AttendanceRecord.STATUS_NOT_EMPLOYED
        # A day someone actually worked (a punch, or HR marking it Present / Late / Half Day afterwards) is a worked day even when
        # the calendar calls it a weekly off or holiday. Without this, attendance HR marked for a past Saturday, Sunday or holiday
        # sat in the database but the employee's own calendar still said "Weekly Off". Approved leave keeps its priority below.
        if rec and rec.status in _WORKED_STATUSES and cur not in leave_dates:
            return rec.status
        if cur in holiday_dates or (rec and rec.status == AttendanceRecord.STATUS_HOLIDAY):
            return AttendanceRecord.STATUS_HOLIDAY
        if cur in off_dates or (rec and rec.status == AttendanceRecord.STATUS_WEEKLY_OFF):
            return AttendanceRecord.STATUS_WEEKLY_OFF
        if cur in leave_dates or (rec and rec.status == AttendanceRecord.STATUS_ON_LEAVE):
            return AttendanceRecord.STATUS_ON_LEAVE
        if rec:
            return rec.status
        if cur > today:
            return None
        if cur == today and shift_end and timezone.localtime().time() < shift_end:
            return None
        return AttendanceRecord.STATUS_ABSENT

    @staticmethod
    def _build_day(
        day_num: int, year: int, month: int,
        records: dict, leave_dates: set, off_dates: set,
        pending_dates: set, today: date,
        holiday_dates: set = None,
        holiday_names: dict = None,
        date_of_joining: date = None,
        last_working_day: date = None,
        shift_end: time = None,
        late_after: Optional[str] = None,
    ) -> dict | None:
        """Builds the response dict for one calendar day; returns None for blank future/post-exit days."""
        cur           = date(year, month, day_num)
        rec           = records.get(cur)
        holiday_dates = holiday_dates or set()
        holiday_names = holiday_names or {}

        key = AttendanceDashboardService._classify_day(
            cur, rec, holiday_dates, off_dates, leave_dates, today,
            date_of_joining, last_working_day, shift_end,
        )
        if key is None:
            return None

        reg_required = key == AttendanceRecord.STATUS_INCOMPLETE
        can_reg = (
            key in (
                AttendanceRecord.STATUS_ABSENT, AttendanceRecord.STATUS_LATE,
                AttendanceRecord.STATUS_HALF_DAY, AttendanceRecord.STATUS_INCOMPLETE,
            )
            and cur not in pending_dates
        )
        # Always the canonical label (matches get_history()'s status_display,
        # and the "must match DayStatus in CalendarGrid.tsx" contract on
        # STATUS_DISPLAY_MAP) — a day needing regularization is already
        # conveyed by the separate `regularization_required` flag below, so
        # overriding the label itself to "Missing Clock Out" only meant this
        # endpoint and get_history() reported two different strings for the
        # exact same status.
        label = AttendanceRecord.STATUS_DISPLAY_MAP.get(key, key)
        holiday_name = None
        if key == AttendanceRecord.STATUS_HOLIDAY:
            holiday_name = holiday_names.get(cur) or (rec.note if rec and rec.note else 'Holiday')
        is_late = bool(getattr(rec, 'is_late', False)) if rec else False
        return {
            'date':                    cur.strftime('%Y-%m-%d'),
            'status':                  label,
            'color':                   _STATUS_COLOR.get(key, '#94a3b8'),
            'clockIn':                 rec.clock_in_display if rec else None,
            'clockOut':                rec.clock_out_display if rec else None,
            'hours':                   (rec.total_hours_display
                                        if rec and rec.total_working_minutes else None),
            'note':                    rec.note if rec else None,
            'holiday_name':            holiday_name,
            'canRegularize':           can_reg,
            'regularization_required': reg_required,
            # How the day was worked ('office' | 'wfh'), set from an approved work-from-home request. It is orthogonal to the
            # status (a day can be Late and WFH), so the calendar shows it as a separate tag.
            'work_mode':               rec.work_mode if rec else None,
            # Hours not completed on a finished day that stayed Present / Late (a Half Day already says so by its status).
            'short_minutes':           _calendar_short_minutes(key, rec),
            'short_display':           _short_display(_calendar_short_minutes(key, rec)),
            # Arrived after the grace time. When the full hours were still worked the day counts as Present (the company's "forgive
            # late when full hours" rule), so the status alone no longer says the person was late: `late_forgiven` lets the calendar
            # show a "Late login" tag. Display only: the stored status, and everything that reads it (payroll late marks), is unchanged.
            'is_late':                 is_late,
            'late_forgiven':           is_late and key == AttendanceRecord.STATUS_PRESENT,
            'late_after':              late_after if is_late else None,
        }


# ── Audit helper ──────────────────────────────────────────────────────────────

def _write_punch_audit(punch, record, employee, for_date) -> None:
    """Write CLOCK_IN or CLOCK_OUT audit entry after a successful punch."""
    from apps.attendance.models import AttendanceAuditLog
    from apps.attendance.services_audit_log import write_audit_log

    event = (
        AttendanceAuditLog.EVENT_CLOCK_IN
        if punch.punch_type == AttendancePunch.PUNCH_IN
        else AttendanceAuditLog.EVENT_CLOCK_OUT
    )
    direction = 'in' if punch.punch_type == AttendancePunch.PUNCH_IN else 'out'
    write_audit_log(
        employee=employee,
        date=for_date,
        event=event,
        performed_by=employee,
        record=record,
        new_value=punch.punch_time_display,
        action=f'Employee clocked {direction} via {punch.source}',
    )


# ── Utility ────────────────────────────────────────────────────────────────────

def _build_location_label(employee, punch=None) -> str:
    """Builds a display location string from punch + employee profile."""
    parts = []
    branch_name = ''
    if punch and punch.branch:
        branch_name = punch.branch.branch_name
    elif getattr(employee, 'branch', ''):
        branch_name = employee.branch
    if branch_name:
        parts.append(branch_name)

    mode_labels = {
        'web':       'Web',
        'mobile':    'Mobile',
        'biometric': 'Biometric',
        'manual':    'Manual',
        'system':    'System',
    }
    if punch:
        parts.append(mode_labels.get(punch.source, punch.source.title()))
    return ' · '.join(parts) if parts else 'Web'


def _audit_punch_without_face(punch, employee) -> None:
    """A punch accepted without a face match under the Face ID fallback: always on the audit log, so HR can review it."""
    from apps.accounts.models import AuditLog
    from apps.attendance.services_face_policy import employee_state, registration_mode

    AuditLog.objects.create(
        user=employee, action='punch_without_face_id', module='attendance', object_id=str(punch.pk),
        branch=getattr(employee, 'branch', '') or '',
        changes={
            'employee_id': employee.employee_id, 'punch_type': punch.punch_type,
            'attendance_mode': punch.attendance_mode, 'face_id_state': employee_state(employee),
            'registration_mode': registration_mode(),
        },
    )
