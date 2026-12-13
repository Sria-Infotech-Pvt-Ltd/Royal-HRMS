import '../../../core/firebase/firestore_field_reader.dart';
import '../domain/attendance_event.dart';

const attendanceEventsCollection = 'attendance_events';

AttendanceEvent attendanceEventFromMap(String id, Map<String, Object?> map) {
  final r = FieldReader('AttendanceEvent', map);
  return AttendanceEvent(
    id: id,
    employeeUid: r.string('employeeUid'),
    officeId: r.string('officeId'),
    officeConfigVersion: r.integer('officeConfigVersion'),
    eventType: r.enumValue(
      'eventType',
      AttendanceEventType.values,
      (v) => v.wire,
    ),
    detectedAt: r.timestamp('detectedAt'),
    receivedAt: r.timestamp('receivedAt'),
    latitude: r.optionalNumber('latitude'),
    longitude: r.optionalNumber('longitude'),
    accuracyMeters: r.optionalNumber('accuracyMeters'),
    source: r.enumValue('source', EventSource.values, (v) => v.wire),
    classification: r.enumValue(
      'classification',
      EventClassification.values,
      (v) => v.wire,
    ),
    validationStatus: r.enumValue(
      'validationStatus',
      ValidationStatus.values,
      (v) => v.wire,
    ),
    validationFlags: r.optionalStringList('validationFlags') ?? const [],
  );
}

Map<String, Object?> attendanceEventToMap(AttendanceEvent e) => {
  'employeeUid': e.employeeUid,
  'officeId': e.officeId,
  'officeConfigVersion': e.officeConfigVersion,
  'eventType': e.eventType.wire,
  'detectedAt': timestampFromDateTime(e.detectedAt),
  'receivedAt': timestampFromDateTime(e.receivedAt),
  'latitude': e.latitude,
  'longitude': e.longitude,
  'accuracyMeters': e.accuracyMeters,
  'source': e.source.wire,
  'classification': e.classification.wire,
  'validationStatus': e.validationStatus.wire,
};
