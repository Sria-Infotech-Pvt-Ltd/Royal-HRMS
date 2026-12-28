"""The Smart Geo rule catalogue and the one function that reads it.

Every limit, window, tolerance and notice text that used to be a constant in code is a rule here. A rule has a default, a
hard range that an administrator cannot leave (so a typo can never switch a protection off) and a group for the admin screen.

Lookup order for a rule: the value saved by an administrator, then a deployment setting of the old name (kept so existing
servers behave the same), then the default. Reads are cached for a few seconds per process; a change made on one server
reaches the others within CACHE_SECONDS.

Deliberately NOT rules: signature text and token scheme names (the phone signs exactly these), event type names, permission
names, and the rules that manual punches always win and that the bridge never edits a punch.
"""
import time
from dataclasses import dataclass
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db import transaction

from apps.auto_attendance.models import AutoAttendanceRules
from apps.auto_attendance.services import audit
from apps.auto_attendance.services.errors import AutoApiError

CACHE_SECONDS = 10
DEFAULT_LOCKING_STATUSES = ('attendance_approved', 'processing', 'payslips_generated', 'query_window_open', 'paid', 'closed')
ALWAYS_LOCKED = ('paid', 'closed')  # a paid or closed cycle can never be unlocked by a rule


@dataclass(frozen=True)
class Rule:
    group: str
    label: str
    default: object
    kind: str = 'int'          # int | text | timezone | statuses
    low: int = 0
    high: int = 0
    setting: str = ''          # old deployment setting that still applies when nothing is saved
    choices: tuple = ()        # allowed values for kind 'choice'


def _int(group, label, default, low, high, setting=''):
    return Rule(group, label, default, 'int', low, high, setting)


CATALOGUE: dict[str, Rule] = {
    # Upload limits
    'max_batch_events': _int('Upload limits', 'Events in one upload', 50, 1, 200),
    'max_request_kb': _int('Upload limits', 'Size of one upload (KiB)', 128, 16, 1024),
    'rate_window_seconds': _int('Upload limits', 'Rate-limit window (seconds)', 300, 60, 3600),
    'max_requests_per_window': _int('Upload limits', 'Uploads per device per window', 30, 1, 600),
    'max_events_per_window': _int('Upload limits', 'Events per device per window', 1000, 10, 20000),
    'max_events_per_day': _int('Upload limits', 'Events per device per day', 5000, 100, 100000),
    'native_challenge_global_limit': _int('Upload limits', 'Device challenges per 5 minutes, all callers', 3000, 10, 100000),
    # Time rules
    'clock_skew_minutes': _int('Time rules', 'Phone clock difference allowed (minutes)', 10, 1, 60),
    'future_no_flag_seconds': _int('Time rules', 'Future time that is not flagged (seconds)', 60, 0, 600),
    'max_event_age_days': _int('Time rules', 'Oldest event accepted (days)', 400, 1, 800),
    'late_delivery_hours': _int('Time rules', 'Delivery delay that is flagged (hours)', 24, 1, 168),
    'challenge_ttl_seconds': _int('Time rules', 'Challenge lifetime (seconds)', 120, 30, 600),
    'device_token_minutes': _int('Time rules', 'Upload token lifetime (minutes)', 15, 1, 60),
    'default_timezone': Rule('Time rules', 'Time zone for a branch without one', 'Asia/Kolkata', 'timezone'),
    # Location rules
    'max_accuracy_m': _int('Location rules', 'Largest location error accepted (metres)', 10000, 100, 50000),
    'low_accuracy_m': _int('Location rules', 'Location error treated as unreliable (metres)', 500, 50, 5000),
    'initial_inside_tolerance_m': _int('Location rules', 'Margin for an arrival seen at start-up (metres)', 25, 0, 500),
    'slack_min_m': _int('Location rules', 'Smallest margin around the fence (metres)', 100, 0, 1000),
    'slack_radius_percent': _int('Location rules', 'Margin as a share of the fence radius (%)', 25, 0, 100),
    # Lookback windows
    'recovery_lookback_days': _int('Corrections', 'Days back an employee can ask for a recovery', 31, 1, 90),
    'direct_correction_lookback_days': _int('Corrections', 'Days back HR can correct directly', 31, 1, 90),
    'parity_max_days': _int('Corrections', 'Longest range of the parity report (days)', 92, 7, 366),
    # LIVE bridge
    'live_in_time_mode': Rule('Live mode', 'Official IN time: always the arrival at the premises, or the arrival only when the face check follows within the window',
                              'arrival', 'choice', choices=('arrival', 'arrival_within_window')),
    'live_arrival_window_minutes': _int('Live mode', 'Face check this close to arrival uses the arrival time (minutes)', 60, 0, 240,
                                       'AUTO_ATTENDANCE_LIVE_ARRIVAL_WINDOW_MINUTES'),
    'parity_tolerance_minutes': _int('Live mode', 'Difference treated as a match in the parity report (minutes)', 15, 0, 120,
                                    'AUTO_ATTENDANCE_PARITY_TOLERANCE_MINUTES'),
    'live_break_mode': Rule('Live mode', 'Mid-day exits: collapse into one in/out, or write each break as an out/in pair',
                            'collapse', 'choice', choices=('collapse', 'pairs')),
    'live_break_min_minutes': _int('Live mode', 'Shortest outside time written as a break (minutes)', 10, 1, 240),
    'payroll_locking_statuses': Rule('Live mode', 'Payroll states that stop automatic writes', DEFAULT_LOCKING_STATUSES, 'statuses'),
    # Background jobs
    'aggregation_lease_seconds': _int('Background jobs', 'Work lease (seconds)', 120, 30, 900),
    'backoff_base_seconds': _int('Background jobs', 'First retry delay (seconds)', 30, 5, 600),
    'backoff_max_seconds': _int('Background jobs', 'Longest retry delay (seconds)', 3600, 60, 86400),
    'aggregation_batch_limit': _int('Background jobs', 'Days processed per run', 50, 1, 500),
    'reconcile_open_day_minutes': _int('Background jobs', 'Recalculate an open day after (minutes)', 5, 1, 120),
    # Enrolment
    'enrollment_default_window_hours': _int('Enrolment', 'Enrolment code window, default (hours)', 1, 1, 24),
    'enrollment_max_window_hours': _int('Enrolment', 'Enrolment code window, longest (hours)', 24, 1, 72),
    'enrollment_max_attempts': _int('Enrolment', 'Wrong code attempts before it locks', 5, 1, 20),
    # Consent and retention (owner decisions: both start switched off / keep-forever until an administrator sets them)
    'consent_required': Rule('Consent and retention', 'Employees must accept location consent before Smart Geo works', False, 'bool'),
    'consent_text_version': Rule('Consent and retention', 'Version of the consent wording (change it to ask everyone again)', 'v1', 'text', 1, 20),
    'location_retention_days': _int('Consent and retention', 'Erase exact coordinates after this many days (0 = never)', 0, 0, 3650),
    'rejected_retention_days': _int('Consent and retention', 'Delete rejected-event records after this many days (0 = never)', 0, 0, 3650),
    'retention_batch_size': _int('Consent and retention', 'Rows erased per step of the nightly job', 1000, 100, 10000),
    # Push-notification backup for the face-verification reminder (off until an administrator turns it on and Firebase is configured)
    'attendance_notifications_enabled': Rule('Attendance notices', 'Tell the employee on their phone about office arrival, departure and automatic check-in or check-out', False, 'bool'),
    'attendance_notice_max_delay_minutes': _int('Attendance notices', 'Do not announce an event that reached the server later than this (minutes)', 30, 1, 1440),
    'push_reminders_enabled': Rule('Push reminders', 'Send a server push if the face check is still not done', False, 'bool'),
    'push_first_delay_minutes': _int('Push reminders', 'First push this long after arrival (minutes)', 6, 1, 120),
    'push_repeat_minutes': _int('Push reminders', 'Time between pushes (minutes)', 10, 1, 240),
    'push_max_per_day': _int('Push reminders', 'Most pushes per employee per day', 3, 1, 20),
    'push_title': Rule('Push reminders', 'Push title', 'Face verification needed', 'text', 3, 60),
    'push_body': Rule('Push reminders', 'Push text (keep it generic: no names or places)',
                      'You have arrived. Please complete your daily face verification.', 'text', 10, 160),
    # Device key attestation (checked once, when a phone enrols). The app identity and the trusted Google roots are supplied by an
    # administrator; until all three are set the result is recorded as NOT_CONFIGURED and nobody is ever blocked.
    'attestation_mode': Rule('Device attestation', 'Check the device key proof at enrolment', 'record', 'choice', choices=('off', 'record', 'enforce')),
    'attestation_package_name': Rule('Device attestation', 'App package name the device key must belong to', '', 'text', 0, 150),
    'attestation_signing_digests': Rule('Device attestation', 'App signing certificate SHA-256 digests (hex, separated by commas)', '', 'digests'),
    'attestation_trusted_roots': Rule('Device attestation', 'Trusted attestation root certificates (PEM, from Google)', '', 'pem'),
    'attestation_min_security_level': Rule('Device attestation', 'Lowest hardware level accepted', 'tee', 'choice', choices=('tee', 'strongbox')),
    'attestation_require_locked_boot': Rule('Device attestation', 'Require a locked bootloader and verified boot', True, 'bool'),
    # Texts shown to employees
    'notice_shadow': Rule('Notices', 'Notice for employees in Shadow mode',
                          'Official attendance is still recorded through your normal Punch In and Punch Out.', 'text', 10, 300),
    'notice_live': Rule('Notices', 'Notice for employees in Live mode',
                        'Your attendance is recorded automatically after your daily face verification. '
                        'You can still punch in and out yourself; your own punches always take priority.', 'text', 10, 300),
}

_cache: dict = {'at': 0.0, 'values': {}}


def clear_cache() -> None:
    _cache['at'] = 0.0
    _cache['values'] = {}


def _saved() -> dict:
    now = time.monotonic()
    if now - _cache['at'] > CACHE_SECONDS:
        row = AutoAttendanceRules.objects.filter(pk=1).first()
        _cache['values'], _cache['at'] = (dict(row.values) if row else {}), now
    return _cache['values']


def get(name: str):
    """The effective value of one rule."""
    rule = CATALOGUE[name]
    saved = _saved()
    if name in saved:
        return saved[name]
    if rule.setting and hasattr(settings, rule.setting):
        return getattr(settings, rule.setting)
    return rule.default


def _check_statuses(name: str, value) -> list[str]:
    from apps.payroll.models import PayrollCycle
    known = {code for code, _ in PayrollCycle.STATUS_CHOICES}
    if not isinstance(value, (list, tuple)) or not all(isinstance(item, str) for item in value):
        raise AutoApiError('INVALID_RULE', f'{name} must be a list of payroll states.', 400)
    if not set(value) <= known:
        raise AutoApiError('INVALID_RULE', f'{name} contains an unknown payroll state.', 400)
    if not set(ALWAYS_LOCKED) <= set(value):
        raise AutoApiError('INVALID_RULE', f'{name} must always include paid and closed.', 400)
    return sorted(set(value))


def _check_pem(rule: Rule, value) -> str:
    from cryptography import x509

    text = value.strip() if isinstance(value, str) else None
    if text is None or len(text) > 30000:
        raise AutoApiError('INVALID_RULE', f'{rule.label} must be certificate text of at most 30000 characters.', 400)
    if text:
        try:
            certificates = x509.load_pem_x509_certificates(text.encode('ascii'))
        except (ValueError, UnicodeEncodeError):
            raise AutoApiError('INVALID_RULE', f'{rule.label} is not valid certificate text.', 400)
        if not 1 <= len(certificates) <= 10:
            raise AutoApiError('INVALID_RULE', f'{rule.label} must hold 1 to 10 certificates.', 400)
    return text


def _check_one(name: str, rule: Rule, value):
    if rule.kind == 'choice':
        if value not in rule.choices:
            raise AutoApiError('INVALID_RULE', f'{rule.label} must be one of: {", ".join(rule.choices)}.', 400)
        return value
    if rule.kind == 'bool':
        if not isinstance(value, bool):
            raise AutoApiError('INVALID_RULE', f'{rule.label} must be true or false.', 400)
        return value
    if rule.kind == 'int':
        if isinstance(value, bool) or not isinstance(value, int) or not rule.low <= value <= rule.high:
            raise AutoApiError('INVALID_RULE', f'{rule.label} must be a whole number from {rule.low} to {rule.high}.', 400)
        return value
    if rule.kind == 'text':
        text = value.strip() if isinstance(value, str) else ''
        if not rule.low <= len(text) <= rule.high:
            raise AutoApiError('INVALID_RULE', f'{rule.label} must be {rule.low} to {rule.high} characters.', 400)
        return text
    if rule.kind == 'digests':
        items = [item.strip().lower() for item in str(value).replace(';', ',').replace('\n', ',').split(',') if item.strip()] if isinstance(value, str) else None
        if items is None or len(items) > 5 or any(len(i) != 64 or any(c not in '0123456789abcdef' for c in i) for i in items):
            raise AutoApiError('INVALID_RULE', f'{rule.label} must be up to 5 SHA-256 digests, 64 hex characters each.', 400)
        return ','.join(items)
    if rule.kind == 'pem':
        return _check_pem(rule, value)
    if rule.kind == 'timezone':
        try:
            ZoneInfo(value)
        except Exception:
            raise AutoApiError('INVALID_RULE', f'{rule.label} must be a valid time zone name.', 400)
        return value
    return _check_statuses(name, value)


def _check_relations(effective: dict) -> None:
    pairs = (
        ('low_accuracy_m', 'max_accuracy_m', 'The unreliable-location limit cannot exceed the largest accepted error.'),
        ('backoff_base_seconds', 'backoff_max_seconds', 'The first retry delay cannot exceed the longest.'),
        ('enrollment_default_window_hours', 'enrollment_max_window_hours', 'The default code window cannot exceed the longest.'),
        ('max_events_per_window', 'max_events_per_day', 'Events per window cannot exceed events per day.'),
    )
    for smaller, larger, message in pairs:
        if effective[smaller] > effective[larger]:
            raise AutoApiError('INVALID_RULE', message, 400)
    floor = retention_floor_days(effective)
    for name in ('location_retention_days', 'rejected_retention_days'):
        if 0 < effective[name] < floor:
            raise AutoApiError('INVALID_RULE', f'Erasing sooner than {floor} days is refused: corrections can still reach back that far.', 400)


def retention_floor_days(effective: dict | None = None) -> int:
    """Evidence must outlive every window in which a day can still be corrected or compared (plus a week), so an erase never changes a recalculation."""
    values = effective or effective_values()
    return max(values['recovery_lookback_days'], values['direct_correction_lookback_days'], values['parity_max_days']) + 7


def effective_values() -> dict:
    return {name: get(name) for name in CATALOGUE}


@transaction.atomic
def update_rules(admin, changes: dict, ip_address=None) -> dict:
    """Save changed rules. A value equal to the default is stored as 'back to default'. Unknown names are refused."""
    unknown = set(changes) - set(CATALOGUE)
    if unknown:
        raise AutoApiError('INVALID_RULE', f'Unknown rule: {sorted(unknown)[0]}', 400)
    row = AutoAttendanceRules.objects.select_for_update().get_or_create(pk=1)[0]
    saved = dict(row.values)
    before = {name: get(name) for name in changes}
    for name, value in changes.items():
        if value is None:
            saved.pop(name, None)
        else:
            saved[name] = _check_one(name, CATALOGUE[name], value)
    row.values, row.updated_by = saved, admin
    row.save()
    clear_cache()
    try:
        _check_relations(effective_values())  # raises inside the transaction, so nothing is kept
    except AutoApiError:
        clear_cache()  # the refused values were read into the cache while checking
        raise
    diff = {name: [before[name], get(name)] for name in changes if before[name] != get(name)}
    if diff:
        audit.record(admin, 'auto_attendance_rules_changed', object_id='1', changes=diff, ip_address=ip_address)
    return rules_view()


def rules_view() -> dict:
    saved = _saved()
    return {
        'rules': [
            {'name': name, 'group': rule.group, 'label': rule.label, 'kind': rule.kind, 'value': get(name), 'default': rule.default,
             'isChanged': name in saved, 'min': rule.low if rule.kind in ('int', 'text') else None,
             'max': rule.high if rule.kind in ('int', 'text') else None,
             'choices': list(rule.choices) if rule.kind == 'choice' else None}
            for name, rule in CATALOGUE.items()
        ],
    }
