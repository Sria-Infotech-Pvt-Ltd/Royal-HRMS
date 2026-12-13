import '../../../core/errors/model_parse_exception.dart';
import '../../geofencing/domain/geofence_models.dart' show GeofenceEvent;

enum AttendanceEventType {
  checkIn('CHECK_IN'),
  checkOut('CHECK_OUT');

  const AttendanceEventType(this.wire);
  final String wire;
}

/// Mirrors the native `Classification` values that may reach production.
/// Native INJECTED_TEST is deliberately absent.
enum EventClassification {
  /// Confirmed ENTER/EXIT callback from the platform geofence engine.
  boundaryTransition('BOUNDARY_TRANSITION'),

  /// Presence discovered by a one-shot location check; NOT a boundary crossing
  /// and NOT proof of the real arrival time.
  initialPresence('INITIAL_PRESENCE'),

  /// State change found after reboot; detection time is when it was noticed.
  reconciliation('RECONCILIATION');

  const EventClassification(this.wire);
  final String wire;
}

enum EventSource {
  geofenceTransition('GEOFENCE_TRANSITION'),
  initialLocationCheck('INITIAL_LOCATION_CHECK'),
  bootReconciliation('BOOT_RECONCILIATION');

  const EventSource(this.wire);
  final String wire;
}

enum ValidationStatus {
  accepted('ACCEPTED'),

  /// Stored but needs review (e.g. poor accuracy, large clock skew).
  flagged('FLAGGED');

  const ValidationStatus(this.wire);
  final String wire;
}

/// Thrown for native test events, which must never become attendance.
class InjectedEventRejected implements Exception {
  const InjectedEventRejected(this.eventId);
  final String eventId;
  @override
  String toString() => 'InjectedEventRejected($eventId)';
}

/// attendance_events/{nativeEventUuid}. Immutable once written by the backend.
/// Client-supplied location and timestamps are NOT independently trusted proof
/// of physical presence.
class AttendanceEvent {
  AttendanceEvent({
    required this.id,
    required this.employeeUid,
    required this.officeId,
    required this.officeConfigVersion,
    required this.eventType,
    required DateTime detectedAt,
    required DateTime receivedAt,
    required this.source,
    required this.classification,
    required this.validationStatus,
    this.latitude,
    this.longitude,
    this.accuracyMeters,
    this.validationFlags = const [],
  }) : detectedAt = detectedAt.toUtc(),
       receivedAt = receivedAt.toUtc() {
    if (id.trim().isEmpty) {
      throw ModelParseException(
        'AttendanceEvent',
        'id',
        'document ID is required',
      );
    }
    if (officeConfigVersion < 1) {
      throw ModelParseException(
        'AttendanceEvent',
        'officeConfigVersion',
        'must be >= 1',
      );
    }
    if ((latitude == null) != (longitude == null)) {
      throw ModelParseException(
        'AttendanceEvent',
        'latitude/longitude',
        'must be provided together',
      );
    }
    if (latitude != null && (latitude! < -90 || latitude! > 90)) {
      throw ModelParseException('AttendanceEvent', 'latitude', 'out of range');
    }
    if (longitude != null && (longitude! < -180 || longitude! > 180)) {
      throw ModelParseException('AttendanceEvent', 'longitude', 'out of range');
    }
    if (accuracyMeters != null && accuracyMeters! < 0) {
      throw ModelParseException(
        'AttendanceEvent',
        'accuracyMeters',
        'must not be negative',
      );
    }
  }

  final String id; // native UUID, preserved
  final String employeeUid;
  final String officeId;
  final int officeConfigVersion;
  final AttendanceEventType eventType;
  final DateTime detectedAt; // original native detection time, never rewritten
  final DateTime receivedAt; // trusted server time, set by the backend
  final double? latitude;
  final double? longitude;
  final double? accuracyMeters;
  final EventSource source;
  final EventClassification classification;
  final ValidationStatus validationStatus;

  /// Stable server flag codes (e.g. `LATE_DELIVERY`, `LOW_ACCURACY`). Empty for events written before they were stored.
  final List<String> validationFlags;

  bool get isConfirmedBoundaryTransition =>
      classification == EventClassification.boundaryTransition;

  /// Builds the stored shape from an existing native [GeofenceEvent]. Fields
  /// the native layer does not provide stay null; nothing is invented.
  /// [receivedAt] must be the server's timestamp.
  factory AttendanceEvent.fromGeofenceEvent(
    GeofenceEvent e, {
    required String employeeUid,
    required String officeId,
    required int officeConfigVersion,
    required DateTime receivedAt,
    ValidationStatus validationStatus = ValidationStatus.accepted,
  }) {
    if (e.source == 'INJECTED_TEST' || e.classification == 'INJECTED_TEST') {
      throw InjectedEventRejected(e.id);
    }
    return AttendanceEvent(
      id: e.id,
      employeeUid: employeeUid,
      officeId: officeId,
      officeConfigVersion: officeConfigVersion,
      eventType: _type(e.type),
      detectedAt: e.detectedAt,
      receivedAt: receivedAt,
      latitude: e.latitude,
      longitude: e.longitude,
      accuracyMeters: e.accuracyMeters,
      source: _enum('source', EventSource.values, (v) => v.wire, e.source),
      classification: _enum(
        'classification',
        EventClassification.values,
        (v) => v.wire,
        e.classification,
      ),
      validationStatus: validationStatus,
    );
  }

  static AttendanceEventType _type(String raw) =>
      _enum('eventType', AttendanceEventType.values, (v) => v.wire, raw);

  static T _enum<T extends Enum>(
    String field,
    List<T> values,
    String Function(T) wire,
    String raw,
  ) {
    for (final v in values) {
      if (wire(v) == raw) return v;
    }
    throw ModelParseException('AttendanceEvent', field, 'unknown value "$raw"');
  }

  @override
  bool operator ==(Object other) =>
      other is AttendanceEvent &&
      other.id == id &&
      other.employeeUid == employeeUid &&
      other.officeId == officeId &&
      other.officeConfigVersion == officeConfigVersion &&
      other.eventType == eventType &&
      other.detectedAt == detectedAt &&
      other.receivedAt == receivedAt &&
      other.latitude == latitude &&
      other.longitude == longitude &&
      other.accuracyMeters == accuracyMeters &&
      other.source == source &&
      other.classification == classification &&
      other.validationStatus == validationStatus &&
      other.validationFlags.length == validationFlags.length &&
      other.validationFlags.every(validationFlags.contains);

  @override
  int get hashCode => Object.hash(
    id,
    employeeUid,
    officeId,
    officeConfigVersion,
    eventType,
    detectedAt,
    receivedAt,
    latitude,
    longitude,
    accuracyMeters,
    source,
    classification,
    validationStatus,
    Object.hashAll(validationFlags),
  );
}
