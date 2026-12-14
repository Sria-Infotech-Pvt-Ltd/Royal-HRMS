"""Per-event structural validation and canonical content hashing (port of the reference's ingest_validation)."""
import hashlib
import json
import math
import re
from dataclasses import dataclass

from apps.auto_attendance.services.ingest_policy import (
    ALLOWED_EVENT_KEYS, CLASSIFICATIONS, EVENT_TYPES, REJECTED_DEBUG_VALUES, SOURCES, max_accuracy_m, valid_combination,
)

_UUID_V4 = re.compile(r'^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$')


@dataclass(frozen=True)
class ParsedEvent:
    id: str
    employee_uid: str
    project_id: str
    environment: str
    office_id: str
    office_version: int
    registration_generation: int
    event_type: str
    detected_at_ms: int
    source: str
    classification: str
    latitude: float | None
    longitude: float | None
    accuracy_meters: float | None


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def safe_event_id(raw):
    event_id = raw.get('id') if isinstance(raw, dict) else None
    return event_id if isinstance(event_id, str) and _UUID_V4.match(event_id) else None


def _check_identity_fields(e: dict):
    if not isinstance(e.get('employeeUid'), str) or not 0 < len(e['employeeUid']) <= 128:
        return 'INVALID_EMPLOYEE'
    if not isinstance(e.get('projectId'), str) or not 0 < len(e['projectId']) <= 64:
        return 'INVALID_PROJECT'
    if e.get('environment') not in ('production', 'emulator'):
        return 'INVALID_ENVIRONMENT'
    if not isinstance(e.get('officeId'), str) or not e['officeId'].isdigit() or len(e['officeId']) > 18:
        return 'UNKNOWN_OFFICE'
    version = e.get('officeConfigVersion')
    if not _is_int(version) or not 1 <= version <= 2 ** 62:
        return 'INVALID_OFFICE_VERSION'
    generation = e.get('registrationGeneration')
    if not _is_int(generation) or not 0 <= generation <= 1_000_000_000:
        return 'INVALID_REGISTRATION_GENERATION'
    return None


def _check_kind_fields(e: dict):
    if e.get('type') not in EVENT_TYPES:
        return 'INVALID_EVENT_TYPE'
    if e.get('source') not in SOURCES:
        return 'INVALID_SOURCE'
    if e.get('classification') not in CLASSIFICATIONS:
        return 'INVALID_CLASSIFICATION'
    if not valid_combination(e['source'], e['classification'], e['type']):
        return 'INVALID_CLASSIFICATION_COMBINATION'
    if not _is_int(e.get('detectedAtMs')) or e['detectedAtMs'] <= 0:
        return 'INVALID_TIMESTAMP'
    return None


def _parse_location(e: dict):
    """Returns (latitude, longitude, accuracy, error_code)."""
    has_lat, has_lng = e.get('latitude') is not None, e.get('longitude') is not None
    if has_lat != has_lng:
        return None, None, None, 'INCOMPLETE_COORDINATES'
    latitude = longitude = accuracy = None
    if has_lat:
        lat, lng = e['latitude'], e['longitude']
        if not (_is_number(lat) and _is_number(lng) and -90 <= lat <= 90 and -180 <= lng <= 180):
            return None, None, None, 'INVALID_COORDINATES'
        latitude, longitude = float(lat), float(lng)
    if e.get('accuracyMeters') is not None:
        value = e['accuracyMeters']
        if not _is_number(value) or value < 0 or value > max_accuracy_m():
            return None, None, None, 'INVALID_ACCURACY'
        accuracy = float(value)
    return latitude, longitude, accuracy, None


def parse_event(raw):
    """Returns (ParsedEvent, None) or (None, rejection_code). A bad event never affects its neighbours."""
    if not isinstance(raw, dict):
        return None, 'INVALID_EVENT'
    if set(raw) - ALLOWED_EVENT_KEYS:
        return None, 'UNEXPECTED_FIELD'
    if safe_event_id(raw) is None:
        return None, 'INVALID_EVENT_ID'
    if str(raw.get('source')) in REJECTED_DEBUG_VALUES or str(raw.get('classification')) in REJECTED_DEBUG_VALUES:
        return None, 'DEBUG_EVENT'
    if raw.get('monitoringMode') not in (None, 'EMPLOYEE'):
        return None, 'UNSUPPORTED_MONITORING_MODE'
    code = _check_identity_fields(raw) or _check_kind_fields(raw)
    if code:
        return None, code
    latitude, longitude, accuracy, code = _parse_location(raw)
    if code:
        return None, code
    if 'attempt' in raw and not _is_int(raw['attempt']):
        return None, 'INVALID_EVENT'
    return ParsedEvent(
        raw['id'], raw['employeeUid'], raw['projectId'], raw['environment'], raw['officeId'], raw['officeConfigVersion'],
        raw['registrationGeneration'], raw['type'], raw['detectedAtMs'], raw['source'], raw['classification'],
        latitude, longitude, accuracy,
    ), None


def canonical_hash(e: ParsedEvent) -> str:
    """Identity of an event's IMMUTABLE content (the idempotency comparison). attempt, project, environment excluded."""
    parts = [e.id, e.employee_uid, e.office_id, e.office_version, e.registration_generation, e.event_type, e.detected_at_ms,
             e.source, e.classification, e.latitude, e.longitude, e.accuracy_meters]
    return hashlib.sha256(json.dumps(parts, separators=(',', ':')).encode('utf-8')).hexdigest()
