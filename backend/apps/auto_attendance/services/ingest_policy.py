"""Ingestion policy constants, identical to the reference's documented decisions (device clocks/locations are untrusted)."""
import math
from datetime import datetime, timezone

SCHEMA_VERSION = 1
MAX_BATCH_EVENTS = 50
MAX_REQUEST_BYTES = 128 * 1024
RATE_WINDOW_SECONDS = 5 * 60
MAX_REQUESTS_PER_WINDOW = 30
MAX_EVENTS_PER_WINDOW = 1000
MAX_EVENTS_PER_DAY = 5000
DAY_WINDOW_SECONDS = 24 * 60 * 60

CLOCK_SKEW_TOLERANCE_MS = 10 * 60 * 1000
FUTURE_NO_FLAG_MS = 60 * 1000
MIN_DETECTED_AT_MS = int(datetime(2025, 1, 1, tzinfo=timezone.utc).timestamp() * 1000)
MAX_EVENT_AGE_MS = 400 * 24 * 60 * 60 * 1000
LATE_DELIVERY_FLAG_MS = 24 * 60 * 60 * 1000

MAX_ACCURACY_M = 10_000
LOW_ACCURACY_M = 500
INITIAL_INSIDE_TOLERANCE_M = 25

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
    return max(100.0, 0.25 * radius_meters)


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
