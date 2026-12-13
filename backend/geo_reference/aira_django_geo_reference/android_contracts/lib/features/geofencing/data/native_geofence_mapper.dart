import '../domain/geofence_models.dart';

/// Serialization for the Kotlin MethodChannel contract. Contract unchanged:
/// field names match `MainActivity.kt` exactly.
Presence presenceFromName(String? name) => switch (name) {
  'INSIDE' => Presence.inside,
  'OUTSIDE' => Presence.outside,
  _ => Presence.unknown,
};

Map<String, Object?> geofenceTargetToMap(GeofenceTarget t) => {
  'latitude': t.latitude,
  'longitude': t.longitude,
  'radiusMeters': t.radiusMeters,
};

GeofenceTarget geofenceTargetFromMap(Map<Object?, Object?> m) => GeofenceTarget(
  latitude: (m['latitude'] as num).toDouble(),
  longitude: (m['longitude'] as num).toDouble(),
  radiusMeters: (m['radiusMeters'] as num).toDouble(),
);

GeofenceEvent geofenceEventFromMap(Map<Object?, Object?> m) => GeofenceEvent(
  id: m['id'] as String,
  type: m['type'] as String,
  detectedAt: DateTime.fromMillisecondsSinceEpoch(m['detectedAtMs'] as int),
  geofenceId: m['geofenceId'] as String,
  latitude: (m['latitude'] as num?)?.toDouble(),
  longitude: (m['longitude'] as num?)?.toDouble(),
  accuracyMeters: (m['accuracyMeters'] as num?)?.toDouble(),
  source: m['source'] as String,
  classification: m['classification'] as String,
  deliveryState: m['deliveryState'] as String?,
);

Map<String, Object?> geofenceEventToMap(GeofenceEvent e) => {
  'id': e.id,
  'type': e.type,
  'detectedAtMs': e.detectedAt.millisecondsSinceEpoch,
  'geofenceId': e.geofenceId,
  'latitude': e.latitude,
  'longitude': e.longitude,
  'accuracyMeters': e.accuracyMeters,
  'source': e.source,
  'classification': e.classification,
};

MonitoringSnapshot monitoringSnapshotFromMap(Map<Object?, Object?> m) =>
    MonitoringSnapshot(
      locationEnabled: m['locationEnabled'] as bool? ?? false,
      fineGranted: m['fineGranted'] as bool? ?? false,
      coarseGranted: m['coarseGranted'] as bool? ?? false,
      backgroundGranted: m['backgroundGranted'] as bool? ?? false,
      office: m['office'] == null
          ? null
          : geofenceTargetFromMap(m['office'] as Map<Object?, Object?>),
      monitoringEnabled: m['monitoringEnabled'] as bool? ?? false,
      registered: m['registered'] as bool? ?? false,
      presence: presenceFromName(m['presence'] as String?),
      lastError: m['lastError'] as String?,
      mode: m['mode'] as String?,
      ownerUid: m['ownerUid'] as String?,
      generation: (m['generation'] as num?)?.toInt() ?? 0,
      officeConfigVersion: (m['officeConfigVersion'] as num?)?.toInt(),
      deviceRevoked: m['deviceRevoked'] as bool? ?? false,
    );

Map<String, Object?> employeeMonitoringConfigToMap(
  EmployeeMonitoringConfig c,
) => {
  'employeeUid': c.employeeUid,
  'projectId': c.projectId,
  'environment': c.environment,
  'officeId': c.officeId,
  'officeConfigVersion': c.officeConfigVersion,
  'latitude': c.latitude,
  'longitude': c.longitude,
  'radiusMeters': c.radiusMeters,
  'timezone': c.timezone,
  'officeName': c.officeName,
};

Map<String, Object?> employeeSyncIdentityToMap(EmployeeSyncIdentity i) => {
  'employeeUid': i.employeeUid,
  'projectId': i.projectId,
  'environment': i.environment,
  if (i.firebase case final f?)
    'firebase': {
      'appName': f.appName,
      'applicationId': f.applicationId,
      'apiKey': f.apiKey,
      'emulatorHost': f.emulatorHost,
      'authPort': f.authPort,
      'firestorePort': f.firestorePort,
      'functionsPort': f.functionsPort,
    },
};

DateTime? _ms(Object? v) => v is num
    ? DateTime.fromMillisecondsSinceEpoch(v.toInt(), isUtc: true)
    : null;

SyncStatus syncStatusFromMap(Map<Object?, Object?> m) => SyncStatus(
  applicable: m['applicable'] as bool? ?? false,
  pending: (m['pending'] as num?)?.toInt() ?? 0,
  inFlight: (m['inFlight'] as num?)?.toInt() ?? 0,
  retryWait: (m['retryWait'] as num?)?.toInt() ?? 0,
  blockedAuth: (m['blockedAuth'] as num?)?.toInt() ?? 0,
  rejected: (m['rejected'] as num?)?.toInt() ?? 0,
  synced: (m['synced'] as num?)?.toInt() ?? 0,
  lastSyncedAt: _ms(m['lastSyncedAtMs']),
  nextAttemptAt: _ms(m['nextAttemptAtMs']),
  transportAvailable: m['transportAvailable'] as bool? ?? false,
  workScheduled: m['workScheduled'] as bool? ?? false,
  lastResult: m['lastResult'] as String?,
  sessionCode: m['sessionCode'] as String?,
  sessionCheckedAt: _ms(m['sessionCheckedAtMs']),
);
