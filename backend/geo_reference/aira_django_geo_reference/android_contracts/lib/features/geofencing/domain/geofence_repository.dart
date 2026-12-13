import 'dart:async';

import '../../../core/result/result.dart';
import 'geofence_models.dart';

/// Contract to the native geofencing engine. Detection and persistence happen
/// natively and independently of Flutter; this only configures and reads.
abstract interface class GeofenceRepository {
  Future<Result<MonitoringSnapshot>> getStatus();
  Future<Result<List<GeofenceEvent>>> getEvents();
  Future<Result<void>> startMonitoring(GeofenceTarget target);
  Future<Result<void>> stopMonitoring();

  /// Starts (or replaces) monitoring for an authenticated employee. The native
  /// layer validates [config] and stamps ownership on every event it records.
  /// An identical configuration that is already active changes nothing.
  Future<Result<void>> startEmployeeMonitoring(EmployeeMonitoringConfig config);

  /// Tells the native layer which employee the device delivers attendance for
  /// (login). Schedules background delivery; stores no credential.
  Future<Result<void>> setSyncIdentity(EmployeeSyncIdentity identity);

  /// Logout / loss of authorization: no new delivery attempt under the previous
  /// session. Queued events are kept.
  Future<Result<void>> clearSyncIdentity();

  /// Asks for a (deduplicated, network-constrained) delivery pass.
  Future<Result<void>> requestSync();

  /// Queue state for [employeeUid] only; `applicable == false` for anyone else.
  Future<Result<SyncStatus>> getSyncStatus(String employeeUid);

  /// Stops monitoring only if it belongs to an employee registration; recorded
  /// events are kept and no check-out is generated.
  Future<Result<void>> stopEmployeeMonitoring();

  /// Re-registers an already-enabled geofence; never enables monitoring.
  Future<Result<MonitoringSnapshot>> restoreMonitoring();
  Future<Result<LocationFix>> getCurrentLocation();
  Future<Result<void>> clearEvents();

  /// Debug builds only; events are tagged INJECTED_TEST natively.
  Future<Result<void>> debugInject({required bool enter});
}

/// Read-only view of the attendance events THIS phone has recorded for one employee (the native delivery queue),
/// whether or not they reached the server yet. Never presented as server-confirmed attendance.
abstract interface class LocalEmployeeEvents {
  /// Events of [employeeUid] detected at or after [since], newest first. Empty for any other identity (the native
  /// channel is bound to the authorized identity).
  Future<Result<List<GeofenceEvent>>> employeeEvents({
    required String employeeUid,
    required DateTime since,
  });

  /// Fires (payload-free) each time native durably recorded an employee event while the app is running. The caller
  /// re-reads [employeeEvents]; the push is only a wake-up, never a source of truth. May never fire (cold engine).
  Stream<void> get changes;
}

/// No local queue available (tests, builds without the native layer): nothing is shown.
class NoLocalEmployeeEvents implements LocalEmployeeEvents {
  const NoLocalEmployeeEvents();
  @override
  Stream<void> get changes => const Stream<void>.empty();
  @override
  Future<Result<List<GeofenceEvent>>> employeeEvents({
    required String employeeUid,
    required DateTime since,
  }) async => const Result.success(<GeofenceEvent>[]);
}
