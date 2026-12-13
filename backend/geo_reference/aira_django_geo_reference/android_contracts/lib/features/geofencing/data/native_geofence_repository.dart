import 'dart:async';

import 'package:flutter/services.dart';

import '../../../core/errors/app_failure.dart';
import '../../../core/errors/failure_mapper.dart';
import '../../../core/logging/app_logger.dart';
import '../../../core/result/result.dart';
import '../domain/geofence_models.dart';
import '../domain/geofence_repository.dart';
import 'native_geofence_mapper.dart';

const geofenceChannelName = 'geo_attendance/geofence';
const localEventsChannelName = 'geo_attendance/local_events';

/// MethodChannel adapter for the existing Kotlin implementation.
/// Method names, arguments and responses are unchanged from Task 2.
class NativeGeofenceRepository
    implements GeofenceRepository, LocalEmployeeEvents {
  NativeGeofenceRepository({
    MethodChannel? channel,
    EventChannel? eventsChannel,
    AppLogger? logger,
  }) : _channel = channel ?? const MethodChannel(geofenceChannelName),
       _events = eventsChannel ?? const EventChannel(localEventsChannelName),
       _logger = logger ?? AppLogger();

  final EventChannel _events;

  /// Native -> Dart wake-up (see [LocalEmployeeEvents.changes]). The native side subscribes to its bus only while this
  /// stream has a listener. A missing plugin/engine error ends quietly: the durable snapshot and the slow poll cover it.
  @override
  Stream<void> get changes => _events
      .receiveBroadcastStream()
      .map<void>((_) {})
      .handleError((Object _) {});

  final MethodChannel _channel;
  final AppLogger _logger;

  Map<Object?, Object?> _map(Object? r) => (r as Map).cast<Object?, Object?>();

  Future<Result<T>> _guard<T>(String op, Future<T> Function() body) async {
    try {
      return Result.success(await body());
    } catch (e, st) {
      final failure = mapException(e);
      _logger.error(
        'Geofence $op failed (${failure.code})',
        error: e,
        stackTrace: st,
      );
      return Result.failure(failure);
    }
  }

  @override
  Future<Result<MonitoringSnapshot>> getStatus() => _guard(
    'getStatus',
    () async => monitoringSnapshotFromMap(
      _map(await _channel.invokeMethod('getStatus')),
    ),
  );

  @override
  Future<Result<List<GeofenceEvent>>> getEvents() =>
      _guard('getEvents', () async {
        final list =
            await _channel.invokeMethod<List<Object?>>('getEvents') ?? [];
        return list.map((e) => geofenceEventFromMap(_map(e))).toList();
      });

  @override
  Future<Result<List<GeofenceEvent>>> employeeEvents({
    required String employeeUid,
    required DateTime since,
  }) => _guard('getEmployeeEvents', () async {
    final list =
        await _channel.invokeMethod<List<Object?>>('getEmployeeEvents', {
          'employeeUid': employeeUid,
          'sinceMs': since.millisecondsSinceEpoch,
        }) ??
        [];
    return list.map((e) => geofenceEventFromMap(_map(e))).toList();
  });

  /// Native `{ok, error}` replies become a [Result]; known native messages are
  /// app-authored and safe to show, unknown ones are replaced by a generic text.
  Result<void> _ok(Object? r) {
    final m = _map(r);
    if (m['ok'] == true) return const Result.success(null);
    return Result.failure(_nativeFailure(m['error'] as String?));
  }

  @override
  Future<Result<void>> startMonitoring(GeofenceTarget target) => _guard(
    'start',
    () async =>
        _channel.invokeMethod('startMonitoring', geofenceTargetToMap(target)),
  ).then((r) => r.when(success: _ok, failure: Result.failure));

  @override
  Future<Result<void>> stopMonitoring() => _guard(
    'stop',
    () async => _channel.invokeMethod('stopMonitoring'),
  ).then((r) => r.when(success: _ok, failure: Result.failure));

  @override
  Future<Result<void>> startEmployeeMonitoring(
    EmployeeMonitoringConfig config,
  ) => _guard(
    'startEmployee',
    () async => _channel.invokeMethod(
      'startEmployeeMonitoring',
      employeeMonitoringConfigToMap(config),
    ),
  ).then((r) => r.when(success: _ok, failure: Result.failure));

  @override
  Future<Result<void>> stopEmployeeMonitoring() => _guard(
    'stopEmployee',
    () async => _channel.invokeMethod('stopEmployeeMonitoring'),
  ).then((r) => r.when(success: _ok, failure: Result.failure));

  @override
  Future<Result<void>> setSyncIdentity(EmployeeSyncIdentity identity) => _guard(
    'setSyncIdentity',
    () async => _channel.invokeMethod(
      'setSyncIdentity',
      employeeSyncIdentityToMap(identity),
    ),
  ).then((r) => r.when(success: _ok, failure: Result.failure));

  @override
  Future<Result<void>> clearSyncIdentity() => _guard(
    'clearSyncIdentity',
    () async => _channel.invokeMethod('clearSyncIdentity'),
  ).then((r) => r.when(success: _ok, failure: Result.failure));

  @override
  Future<Result<void>> requestSync() => _guard(
    'requestSync',
    () async => _channel.invokeMethod('requestSync'),
  ).then((r) => r.when(success: _ok, failure: Result.failure));

  @override
  Future<Result<SyncStatus>> getSyncStatus(String employeeUid) => _guard(
    'getSyncStatus',
    () async => syncStatusFromMap(
      _map(
        await _channel.invokeMethod('getSyncStatus', {
          'employeeUid': employeeUid,
        }),
      ),
    ),
  );

  @override
  Future<Result<MonitoringSnapshot>> restoreMonitoring() => _guard(
    'restore',
    () async => monitoringSnapshotFromMap(
      _map(await _channel.invokeMethod('restoreMonitoring')),
    ),
  );

  @override
  Future<Result<LocationFix>> getCurrentLocation() =>
      _guard('location', () async {
        final m = _map(await _channel.invokeMethod('getCurrentLocation'));
        if (m['ok'] != true) {
          throw AppFailure.of(
            FailureCategory.locationUnavailable,
            reason: 'no_fix',
            message:
                'Location unavailable: ${_safeNative(m['error'] as String?)}',
          );
        }
        return LocationFix(
          (m['latitude'] as num).toDouble(),
          (m['longitude'] as num).toDouble(),
          (m['accuracyMeters'] as num?)?.toDouble(),
        );
      });

  @override
  Future<Result<void>> clearEvents() => _guard(
    'clearEvents',
    () async => _channel.invokeMethod<void>('clearEvents'),
  );

  @override
  Future<Result<void>> debugInject({required bool enter}) => _guard(
    'debugInject',
    () async => _channel.invokeMethod<void>('debugInject', {'enter': enter}),
  );

  static const _knownNative = [
    'No location permission',
    'Location services are disabled',
    'No location fix available',
  ];

  String _safeNative(String? msg) {
    if (msg == null) return 'unknown reason';
    return _knownNative.contains(msg) ? msg : 'please try again';
  }

  /// Kotlin start/stop errors look like `CODE: text` or `CODE (n): text`.
  AppFailure _nativeFailure(String? msg) {
    final text = msg ?? 'Geofence operation failed.';
    final code = RegExp(r'^[A-Z_]+').firstMatch(text)?.group(0) ?? '';
    return switch (code) {
      'PERMISSION_FINE' || 'PERMISSION_BACKGROUND' => AppFailure(
        category: FailureCategory.permission,
        code: 'permission/${code.toLowerCase()}',
        message: text,
      ),
      'LOCATION_DISABLED' => AppFailure(
        category: FailureCategory.locationUnavailable,
        code: 'locationUnavailable/disabled',
        message: text,
      ),
      'EMPLOYEE_MONITORING_ACTIVE' || 'LAB_NOT_ALLOWED' => AppFailure(
        category: FailureCategory.conflict,
        code: 'conflict/${code.toLowerCase()}',
        message: text,
      ),
      'INVALID_CONFIG' => AppFailure.of(
        FailureCategory.validation,
        reason: 'invalid_monitoring_config',
        message: 'The monitoring configuration was rejected.',
      ),
      'GEOFENCE_NOT_AVAILABLE' ||
      'GEOFENCE_TOO_MANY_GEOFENCES' ||
      'GEOFENCE_TOO_MANY_PENDING_INTENTS' ||
      'GEOFENCE_INSUFFICIENT_LOCATION_PERMISSION' => AppFailure(
        category: FailureCategory.platform,
        code: 'platform/${code.toLowerCase()}',
        message: text,
      ),
      _ => AppFailure.of(
        FailureCategory.platform,
        reason: 'geofence_error',
        message: 'Geofence operation failed.',
      ),
    };
  }
}
