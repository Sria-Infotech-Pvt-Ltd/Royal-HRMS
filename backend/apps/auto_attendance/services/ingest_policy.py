"""Ingestion policy constants, identical to the reference's documented decisions (device clocks/locations are untrusted)."""
import math
from datetime import datetime, timezone

from apps.auto_attendance.services import rules

# Wire-format facts the phone app depends on stay fixed. Every limit and tolerance below is a rule (services/rules.py) an administrator can change.
SCHEMA_VERSION = 1
DAY_WINDOW_SECONDS = 24 * 60 * 60  # the daily event cap is by definition per 24 hours
MIN_DETECTED_AT_MS = int(datetime(2025, 1, 1, tzinfo=timezone.utc).timestamp() * 1000)


def max_batch_events() -> int:
    return rules.get('max_batch_events')


def max_request_bytes() -> int:
    return rules.get('max_request_kb') * 1024


def rate_window_seconds() -> int:
    return rules.get('rate_window_seconds')


def max_requests_per_window() -> int:
    return rules.get('max_requests_per_window')


def max_events_per_window() -> int:
    return rules.get('max_events_per_window')


def max_events_per_day() -> int:
    return rules.get('max_events_per_day')


def clock_skew_tolerance_ms() -> int:
    return rules.get('clock_skew_minutes') * 60_000


def future_no_flag_ms() -> int:
    return rules.get('future_no_flag_seconds') * 1000


def max_event_age_ms() -> int:
    return rules.get('max_event_age_days') * 86_400_000


def late_delivery_flag_ms() -> int:
    return rules.get('late_delivery_hours') * 3_600_000


def max_accuracy_m() -> int:
    return rules.get('max_accuracy_m')


def low_accuracy_m() -> int:
    return rules.get('low_accuracy_m')


def initial_inside_tolerance_m() -> int:
    return rules.get('initial_inside_tolerance_m')

EVENT_TYPES = ('CHECK_IN', 'CHECK_OUT')
SOURCES = ('GEOFENCE_TRANSITION', 'INITIAL_LOCATION_CHECK', 'BOOT_RECONCILIATION')
CLASSIFICATIONS = ('BOUNDARY_TRANSITION', 'INITIAL_PRESENCE', 'RECONCILIATION')
REJECTED_DEBUG_VALUES = ('INJECTED_TEST',)
ALLOWED_EVENT_KEYS = frozenset({
    'id', 'employeeUid', 'projectId', 'environment', 'officeId', 'officeConfigVersion', 'registrationGeneration', 'type',
    'detectedAtMs', 'source', 'classification', 'monitoringMode', 'latitude', 'longitude', 'accuracyMeters', 'attempt',
})
LATE_DELIVERY_FLAG = 'LATE_DELIVERY'


def slack_meters(radius_meters: float) -> float:
    """Android geofence events lag the real crossing and use low-power fixes: allow a generous margin."""
    return max(float(rules.get('slack_min_m')), rules.get('slack_radius_percent') / 100 * radius_meters)


def valid_combination(source: str, classification: str, event_type: str) -> bool:
    """Which (source, classification, type) combinations the native layer can actually produce."""
    if source == 'GEOFENCE_TRANSITION':
        return classification == 'BOUNDARY_TRANSITION'
    if source == 'INITIAL_LOCATION_CHECK':
        return classification == 'INITIAL_PRESENCE' and event_type == 'CHECK_IN'
    if source == 'BOOT_RECONCILIATION':
        return classification == 'RECONCILIATION'
    return False


def distance_meters(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Great-circle distance (haversine)."""
    radius = 6_371_000
    d_lat, d_lng = math.radians(lat2 - lat1), math.radians(lng2 - lng1)
    a = math.sin(d_lat / 2) ** 2 + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(d_lng / 2) ** 2
    return 2 * radius * math.asin(min(1.0, math.sqrt(a)))
