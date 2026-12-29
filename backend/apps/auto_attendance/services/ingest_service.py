"""Trusted event ingestion for a device-authenticated employee (port of the reference ingestion contract).

Each event is judged independently and gets exactly one result; one bad event never blocks its neighbours.
Nothing is acknowledged until its row has committed. Identity is always the device-authenticated employee.
"""
import json
import logging
from datetime import datetime, timezone as dt_timezone
from zoneinfo import ZoneInfo

from django.db import DatabaseError, IntegrityError, transaction
from django.utils import timezone

from apps.auto_attendance.models import AutoAttendanceEvent, BranchGeofenceVersion, EmployeeAutoEligibility
from apps.auto_attendance.services import attendance_notices
from apps.auto_attendance.services.aggregation_work import mark_dirty
from apps.auto_attendance.services.challenges import hit_rate_limit
from apps.auto_attendance.services.config import runtime_identity
from apps.auto_attendance.services.device_crypto import (
    CryptoInputError, batch_proof_message, canonical_events, load_stored_key, parse_device_proof, verify_signature,
)
from apps.auto_attendance.services.device_lifecycle import guard_cache
from apps.auto_attendance.services.eligibility import evaluate_at, history_transitions
from apps.auto_attendance.services.errors import AutoApiError
from apps.auto_attendance.services.ingest_policy import (
    DAY_WINDOW_SECONDS, LATE_DELIVERY_FLAG, MIN_DETECTED_AT_MS, SCHEMA_VERSION, clock_skew_tolerance_ms, future_no_flag_ms,
    late_delivery_flag_ms, max_batch_events, max_event_age_ms, max_events_per_day, max_events_per_window, max_request_bytes,
    max_requests_per_window, rate_window_seconds,
)
from apps.auto_attendance.services.ingest_validation import ParsedEvent, canonical_hash, parse_event, safe_event_id
from apps.auto_attendance.services.location_check import check_location
from apps.auto_attendance.services.rejections import record_rejection

logger = logging.getLogger(__name__)


def _result(index, event_id, outcome, code, **extra) -> dict:
    return {'index': index, 'eventId': event_id, 'outcome': outcome, 'code': code, **extra}


def _ms(moment: datetime) -> int:
    return int(moment.timestamp() * 1000)


def _parse_request(data) -> tuple[list, tuple]:
    """Validate the envelope. Returns (events, (fingerprint, signature)); raises AutoApiError for request-level faults."""
    if not isinstance(data, dict):
        raise AutoApiError('invalid_request', 'Please check the request.', 400)
    if set(data) - {'schemaVersion', 'events', 'deviceProof'}:
        raise AutoApiError('unexpected_field', 'Please check the request.', 400)
    if data.get('schemaVersion') != SCHEMA_VERSION:
        raise AutoApiError('unsupported_schema_version', 'Please check the request.', 400)
    events = data.get('events')
    if not isinstance(events, list) or not events:
        raise AutoApiError('invalid_request', 'Please check the request.', 400)
    if len(events) > max_batch_events():
        raise AutoApiError('batch_too_large', 'Too many events in one request.', 400)
    if len(json.dumps(data, separators=(',', ':')).encode('utf-8')) > max_request_bytes():
        raise AutoApiError('request_too_large', 'The request is too large.', 413)
    try:
        return events, parse_device_proof(data.get('deviceProof'))
    except CryptoInputError as exc:
        raise AutoApiError(exc.code, 'Please check the request.', 400)


def _verify_batch_proof(employee, device, events: list, proof: tuple) -> None:
    denied = AutoApiError('DEVICE_NOT_AUTHORIZED', 'This device is not authorized for this account.', 403)
    fingerprint, signature = proof
    canonical = canonical_events(events)
    if fingerprint != device.fingerprint or canonical is None:
        raise denied
    key = load_stored_key(device.public_key_b64).key
    if not verify_signature(key, batch_proof_message(str(employee.pk), device.fingerprint, canonical), signature):
        raise denied


def _consume_rate_limit(employee, event_count: int) -> None:
    subject = str(employee.pk)
    guard_cache(lambda: hit_rate_limit('ingest-req', subject, limit=max_requests_per_window(), window_seconds=rate_window_seconds()))
    guard_cache(lambda: hit_rate_limit('ingest-ev', subject, limit=max_events_per_window(), window_seconds=rate_window_seconds(), cost=event_count))
    guard_cache(lambda: hit_rate_limit('ingest-day', subject, limit=max_events_per_day(), window_seconds=DAY_WINDOW_SECONDS, cost=event_count))


def ingest_events(employee, device, data) -> dict:
    """Process one signed batch for an already-authenticated and live-authorized device."""
    events, proof = _parse_request(data)
    _verify_batch_proof(employee, device, events, proof)
    _consume_rate_limit(employee, len(events))
    context = _BatchContext(employee, device, runtime_identity(), timezone.now())
    results = [context.process(index, raw) for index, raw in enumerate(events)]
    return {'schemaVersion': SCHEMA_VERSION, 'results': results}


class _BatchContext:
    """Per-request state: caches the employee's eligibility history and the geofence versions looked up."""

    def __init__(self, employee, device, identity, now):
        self.employee, self.device, self.identity, self.now = employee, device, identity, now
        self.transitions = history_transitions(employee.pk)
        self.versions: dict[int, BranchGeofenceVersion | None] = {}
        self.seen: dict[str, tuple[str, dict]] = {}

    def process(self, index: int, raw) -> dict:
        event_id = safe_event_id(raw)
        parsed, code = parse_event(raw)
        if parsed is None:
            return self._refused(_result(index, event_id, 'rejected', code), event_id)
        if parsed.employee_uid != str(self.employee.pk):
            return self._refused(_result(index, event_id, 'rejected', 'EMPLOYEE_MISMATCH'), event_id, parsed)
        if parsed.project_id != self.identity.project_id or parsed.environment != self.identity.environment:
            return self._refused(_result(index, event_id, 'rejected', 'ENVIRONMENT_MISMATCH'), event_id, parsed)
        digest = canonical_hash(parsed)
        earlier = self.seen.get(parsed.id)
        if earlier is not None:
            return self._mirror(index, earlier, digest, event_id)
        try:
            result = self._judge(index, parsed, digest)
        except DatabaseError as exc:
            logger.error('Smart Geo event could not be stored (%s)', type(exc).__name__)  # no exc text: it can echo row values
            result = _result(index, event_id, 'retryable', 'BACKEND_UNAVAILABLE')
        self.seen[parsed.id] = (digest, result)
        return self._refused(result, event_id, parsed, digest)

    def _refused(self, result: dict, event_id, parsed=None, digest: str = '') -> dict:
        """Leave a server-side trace of a terminal rejection (retryable and accepted results are not traces)."""
        if result['outcome'] == 'rejected':
            record_rejection(
                self.employee, self.device, event_id=event_id, code=result['code'],
                detected_at_ms=parsed.detected_at_ms if parsed else None, content_hash=digest or (canonical_hash(parsed) if parsed else ''),
            )
        return result

    def _mirror(self, index, earlier, digest, event_id) -> dict:
        earlier_digest, first = earlier
        if earlier_digest != digest:
            return _result(index, event_id, 'rejected', 'EVENT_CONTENT_CONFLICT')
        if first['outcome'] == 'accepted':
            return {**first, 'index': index, 'outcome': 'alreadyAccepted', 'code': 'DUPLICATE_IN_REQUEST'}
        return {**first, 'index': index}

    def _version(self, version_id: int):
        if version_id not in self.versions:
            self.versions[version_id] = BranchGeofenceVersion.objects.filter(pk=version_id).first()
        return self.versions[version_id]

    def _existing(self, index, parsed, digest):
        stored = AutoAttendanceEvent.objects.filter(pk=parsed.id).first()
        if stored is None:
            return None
        if stored.employee_id != self.employee.pk:
            return _result(index, parsed.id, 'rejected', 'EVENT_ID_CONFLICT')
        if stored.content_hash != digest:
            return _result(index, parsed.id, 'rejected', 'EVENT_CONTENT_CONFLICT')
        return _result(index, parsed.id, 'alreadyAccepted', 'ALREADY_ACCEPTED', ackedAtMs=_ms(stored.received_at))

    def _judge(self, index: int, parsed: ParsedEvent, digest: str) -> dict:
        existing = self._existing(index, parsed, digest)  # an already-held event keeps its original acknowledgement
        if existing is not None:
            return existing
        flags: list[str] = []
        now_ms = _ms(self.now)
        rejection = self._timestamp_policy(parsed, now_ms, flags)
        if rejection:
            return _result(index, parsed.id, 'rejected', rejection)
        if parsed.detected_at_ms < _ms(self.device.registered_at) - clock_skew_tolerance_ms():
            return _result(index, parsed.id, 'rejected', 'BEFORE_DEVICE_REGISTRATION')  # this key did not exist yet
        rejection = self._eligibility_policy(parsed, flags)
        if rejection:
            return _result(index, parsed.id, 'rejected', rejection)
        version = self._version(parsed.office_version)
        rejection = self._office_policy(parsed, version, flags)
        if rejection:
            return _result(index, parsed.id, 'rejected', rejection)
        location, location_flags = check_location(parsed, (version.latitude, version.longitude, version.radius_meters))
        flags.extend(location_flags)
        return self._store(index, parsed, digest, version, flags, location)

    def _timestamp_policy(self, parsed, now_ms, flags):
        if parsed.detected_at_ms < MIN_DETECTED_AT_MS:
            return 'INVALID_TIMESTAMP'
        if parsed.detected_at_ms > now_ms + clock_skew_tolerance_ms():
            return 'FUTURE_TIMESTAMP'
        if parsed.detected_at_ms > now_ms + future_no_flag_ms():
            flags.append('CLOCK_AHEAD')
        if now_ms - parsed.detected_at_ms > max_event_age_ms():
            return 'TOO_OLD'
        if now_ms - parsed.detected_at_ms > late_delivery_flag_ms():
            flags.append(LATE_DELIVERY_FLAG)  # informational: offline delivery is normal
        return None

    def _eligibility_policy(self, parsed, flags):
        verdict = evaluate_at(self.transitions, parsed.detected_at_ms, clock_skew_tolerance_ms())
        if verdict == 'ineligible':
            return 'EMPLOYEE_INELIGIBLE_AT_DETECTION'
        if verdict == 'unknown':
            flags.append('UNVERIFIED_EMPLOYEE_ELIGIBILITY')
        elif verdict == 'boundary':
            flags.append('ELIGIBILITY_TRANSITION_NEARBY')
        return None

    def _office_policy(self, parsed, version, flags):
        if version is None:
            return 'UNKNOWN_OFFICE_VERSION'
        if str(version.branch_id) != parsed.office_id:
            return 'UNKNOWN_OFFICE'
        if not version.is_active:
            return 'OFFICE_INACTIVE_AT_DETECTION'
        if parsed.detected_at_ms < _ms(version.effective_from) - clock_skew_tolerance_ms():
            return 'BEFORE_OFFICE_VERSION_EFFECTIVE'
        if version.valid_to is not None and parsed.detected_at_ms > _ms(version.valid_to):
            flags.append('STALE_OFFICE_VERSION')
        if not self._branch_assigned(parsed):
            return 'BRANCH_NOT_ASSIGNED_AT_DETECTION'
        return None

    def _branch_assigned(self, parsed) -> bool:
        """The event's branch must be the employee's monitoring branch in the eligibility row covering detection time
        (or, when no row covers it, their current one: such events are already flagged as unverified eligibility)."""
        moment = datetime.fromtimestamp(parsed.detected_at_ms / 1000, tz=dt_timezone.utc)
        rows = EmployeeAutoEligibility.objects.filter(employee=self.employee, effective_from__lte=moment).order_by('-effective_from')
        covering = next((row for row in rows if row.effective_to is None or row.effective_to > moment), None)
        if covering is not None:
            return str(covering.monitoring_branch_id) == parsed.office_id
        current = EmployeeAutoEligibility.objects.filter(employee=self.employee, effective_to__isnull=True).first()
        return current is not None and str(current.monitoring_branch_id) == parsed.office_id

    def _store(self, index, parsed, digest, version, flags, location) -> dict:
        status = 'FLAGGED' if any(flag != LATE_DELIVERY_FLAG for flag in flags) else 'ACCEPTED'
        detected_at = datetime.fromtimestamp(parsed.detected_at_ms / 1000, tz=dt_timezone.utc)
        working_date = detected_at.astimezone(ZoneInfo(version.timezone)).date()
        try:
            with transaction.atomic():
                event = AutoAttendanceEvent.objects.create(
                    id=parsed.id, employee=self.employee, device=self.device, branch_id=version.branch_id, geofence_version=version,
                    registration_generation=parsed.registration_generation, event_type=parsed.event_type, source=parsed.source,
                    classification=parsed.classification, detected_at=detected_at, received_at=self.now, working_date=working_date,
                    latitude=parsed.latitude, longitude=parsed.longitude, accuracy_meters=parsed.accuracy_meters,
                    validation_status=status, validation_flags=flags, location_check=location, content_hash=digest,
                )
                mark_dirty(self.employee.pk, working_date)
                transaction.on_commit(lambda event_id=event.pk: attendance_notices.notice_for_event(event_id))  # only a NEWLY stored event; a rollback drops it
        except IntegrityError:  # a concurrent request stored the same id first: answer from that record
            return self._existing(index, parsed, digest) or _result(index, parsed.id, 'retryable', 'BACKEND_UNAVAILABLE')
        code = 'ACCEPTED' if status == 'ACCEPTED' else 'ACCEPTED_FLAGGED'
        return _result(index, parsed.id, 'accepted', code, flags=flags, ackedAtMs=_ms(event.received_at))
