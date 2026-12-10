"""
The Face ID upgrade switches an admin turns on and off in the app (models_face_switches.FaceCaptureSwitches).

Which value counts:
  * The server's FACE_SERVER_CROP_CHECK environment variable, when set to off / record / enforce, wins - the emergency
    override ("off" stops the check whatever the screen says). Empty / unset (the default) = the in-app switch.
    - While the check is not released (SERVER_CHECK_SWITCHABLE False) the override cannot switch it ON either:
      record / enforce is treated as off and logged at ERROR (once per process).
    - Any other value (a typo such as "enforced") is NOT an override: the in-app switch decides, the value is logged
      at ERROR and shown on the settings card (admin_view 'server_check_override_invalid').
    - An active override is logged at WARNING once per process, as evidence of what the server was running with.
  * Otherwise the in-app switch. A missing row means everything OFF. A database error while reading it means the last
    values this process read successfully (logged at ERROR) - everything OFF only if nothing was ever read.
The browser-side switches (HD camera, crop re-detection, eye-distance rule, auto-zoom) are only stored here and handed
to the browser by GET /api/attendance/face-capture-switches/; a NEXT_PUBLIC_FACE_* variable set in a frontend build
still wins there (lib/faceApi/runtimeSwitches.ts).

Values are cached for CACHE_SECONDS and the cache is cleared on every change, so a change reaches every punch within
that time without a restart. Every change writes an AuditLog row (who, what, old -> new, and the reason). A change that
LOWERS protection (a switch going on -> off, or the server check enforce -> record / off or record -> off) needs a
written reason (user decision, Dec 2026: a reason in the audit log, no second approver).
"""
from __future__ import annotations

import logging
from typing import Optional

from django.conf import settings
from django.core.cache import cache
from django.db import DatabaseError, transaction

from core.responses import get_client_ip

logger = logging.getLogger(__name__)

CACHE_KEY = 'attendance:face_capture_switches:v1'
CACHE_SECONDS = 60
AUDIT_ACTION = 'face_capture_switches_changed'
AUDIT_MODULE = 'attendance'

BROWSER_FIELDS = ('hd_camera', 'roi_detect', 'pixel_gate', 'auto_zoom')
EDITABLE_FIELDS = (*BROWSER_FIELDS, 'server_check')

# The server face check makes a punch wait while the picture is checked (about 12 s on a busy laptop in the manual
# test of 2026-12-04). It may only be switched on in the app once that wait is fixed: until then the screen shows the
# control as unavailable and a save is refused, and the FACE_SERVER_CROP_CHECK override cannot switch it on either.
SERVER_CHECK_SWITCHABLE = False
SERVER_CHECK_NOT_RELEASED = 'Not available yet: the punch waits too long while the picture is checked. This is being fixed.'
SERVER_CHECK_NO_MODELS = ('Not available on this server: the face check package or its model files are not installed '
                          '(pip install -r requirements-face-server.txt, then manage.py face_server_models).')

REASON_REQUIRED_MESSAGE = 'Please give a reason for turning this check off.'
MAX_REASON_LENGTH = 500

_DEFAULTS = {'hd_camera': False, 'roi_detect': False, 'pixel_gate': False, 'auto_zoom': False, 'server_check': 'off'}
_MODES = ('off', 'record', 'enforce')        # = FaceCaptureSwitches.SERVER_CHECK_MODES (no model import at load time)
_MODE_STRENGTH = {mode: rank for rank, mode in enumerate(_MODES)}

# The last values this process read from the database: used when a later read fails, so a database hiccup does not
# silently switch every check off (an enforcing check would otherwise fail OPEN).
_last_read: Optional[dict] = None
# (kind, value) pairs already logged by this process - the override messages are written once, not on every punch.
_logged_once: set = set()


class ReasonRequired(ValueError):
    """A change that lowers protection was sent without a reason."""


def _log_once(key: tuple, level: int, message: str, *args) -> None:
    if key not in _logged_once:
        _logged_once.add(key)
        logger.log(level, message, *args)


def _row_values(row) -> dict:
    return {field: getattr(row, field) for field in EDITABLE_FIELDS}


def stored() -> dict:
    """The in-app values (cached). Defaults (all off) when nothing was ever saved. When the database cannot be read:
    the last values this process read, or the defaults if it never read any."""
    global _last_read
    cached = cache.get(CACHE_KEY)
    if isinstance(cached, dict):
        return cached
    from apps.attendance.models import FaceCaptureSwitches

    try:
        row = FaceCaptureSwitches.objects.filter(singleton=True).first()
    except DatabaseError:
        if _last_read is not None:
            logger.error('Face ID upgrade switches could not be read; using the values this process last read.')
            return dict(_last_read)
        logger.error('Face ID upgrade switches could not be read and were never read before; treating them as off.')
        return dict(_DEFAULTS)
    values = _row_values(row) if row else dict(_DEFAULTS)
    _last_read = dict(values)
    cache.set(CACHE_KEY, values, CACHE_SECONDS)
    return values


def _normalise_mode(value) -> str:
    text = str(value or '').strip().lower()
    return text if text in _MODES else 'off'


def _raw_override() -> str:
    return str(getattr(settings, 'FACE_SERVER_CROP_CHECK', '') or '').strip()


def invalid_override() -> str:
    """The FACE_SERVER_CROP_CHECK value when it is set to something other than off / record / enforce, else ''."""
    raw = _raw_override()
    return raw if raw and raw.lower() not in _MODES else ''


def locked_override() -> str:
    """record / enforce when FACE_SERVER_CROP_CHECK asks for it while the check is not released (so it is NOT applied)."""
    value = _raw_override().lower()
    return value if value in ('record', 'enforce') and not SERVER_CHECK_SWITCHABLE else ''


def server_override() -> Optional[str]:
    """What FACE_SERVER_CROP_CHECK imposes: off / record / enforce, or None when unset or invalid (the app decides)."""
    raw = _raw_override()
    if not raw:
        return None
    if invalid_override():
        _log_once(('invalid', raw), logging.ERROR, 'FACE_SERVER_CROP_CHECK=%r is not off, record or enforce: it is '
                  'ignored and the in-app switch decides. Fix the server setting.', raw)
        return None
    value = raw.lower()
    _log_once(('active', value), logging.WARNING, 'Face override active on this server: FACE_SERVER_CROP_CHECK=%s '
              '(the in-app server face check switch is not used).', value)
    if locked_override():
        _log_once(('locked', value), logging.ERROR, 'FACE_SERVER_CROP_CHECK=%s is not applied: the server face check '
                  'is not released yet (SERVER_CHECK_SWITCHABLE), so it stays off.', value)
        return 'off'
    return value


def server_check_mode() -> str:
    """off | record | enforce - what the punch actually does."""
    override = server_override()
    return override if override is not None else _normalise_mode(stored().get('server_check'))


def browser_switches() -> dict:
    """What every signed-in browser needs before a capture: the four distance switches and whether to send the picture."""
    values = stored()
    switches = {field: bool(values.get(field)) for field in BROWSER_FIELDS}
    switches['server_crop'] = server_check_mode() != 'off'
    return switches


def server_check_availability() -> tuple[bool, str]:
    """(can it be switched on in the app, why not). Off is always allowed."""
    if not SERVER_CHECK_SWITCHABLE:
        return False, SERVER_CHECK_NOT_RELEASED
    from apps.attendance.services_face_server_check import _DlibModels

    if _DlibModels.get() is None:
        return False, SERVER_CHECK_NO_MODELS
    return True, ''


def admin_view() -> dict:
    available, reason = server_check_availability()
    return {
        **stored(),
        'server_check_available': available,
        'server_check_unavailable_reason': reason,
        'server_check_effective': server_check_mode(),
        'server_check_overridden_by_server': server_override() is not None,
        # Shown on the settings card: a mistyped server value (ignored; None when fine), and whether the server value
        # asks for record / enforce while the check is not released (so it is not applied and the check stays off).
        'server_check_override_invalid': invalid_override() or None,
        'server_check_override_locked': bool(locked_override()),
    }


def lowers_protection(before: dict, changes: dict) -> bool:
    """True when the change switches any face check off, or moves the server check to a weaker mode."""
    if any(before.get(field) is True and changes.get(field) is False for field in BROWSER_FIELDS):
        return True
    if 'server_check' not in changes:
        return False
    return (_MODE_STRENGTH[_normalise_mode(changes['server_check'])]
            < _MODE_STRENGTH[_normalise_mode(before.get('server_check'))])


def _audit_change(request, row, diff: dict, reason: str) -> None:
    from apps.accounts.models import AuditLog

    changes = {**diff, 'reason': reason} if reason else diff
    AuditLog.objects.create(
        user=request.user, action=AUDIT_ACTION, module=AUDIT_MODULE, object_id=str(row.pk),
        changes=changes, ip_address=get_client_ip(request),
    )


def update(request, changes: dict, reason: str = '') -> dict:
    """Save the changed switches (validated by the caller), clear the cache and audit the change. Returns admin_view().
    Raises ReasonRequired (nothing saved) when the change lowers protection and `reason` is empty."""
    from apps.attendance.models import FaceCaptureSwitches

    reason = (reason or '').strip()[:MAX_REASON_LENGTH]
    with transaction.atomic():
        row, _ = FaceCaptureSwitches.objects.select_for_update().get_or_create(singleton=True)
        before = _row_values(row)
        if not reason and lowers_protection(before, changes):
            raise ReasonRequired(REASON_REQUIRED_MESSAGE)
        for field, value in changes.items():
            setattr(row, field, value)
        row.updated_by = request.user
        row.save()
        diff = {field: [before[field], value] for field, value in changes.items() if before[field] != value}
        if diff:
            _audit_change(request, row, diff, reason)
        # After the commit (also when an outer transaction wraps this), so no reader can re-cache the old values.
        transaction.on_commit(lambda: cache.delete(CACHE_KEY))
    cache.delete(CACHE_KEY)
    if diff:
        logger.info('Face ID upgrade switches changed by user=%s: %s', request.user.pk, sorted(diff))
    return admin_view()
