import 'package:equatable/equatable.dart';

enum Presence { unknown, inside, outside }

/// The circle the native layer monitors. (The Firestore office document is
/// `OfficeConfig` in the office feature and converts to this.)
class GeofenceTarget extends Equatable {
  const GeofenceTarget({
    required this.latitude,
    required this.longitude,
    required this.radiusMeters,
  });

  final double latitude;
  final double longitude;
  final double radiusMeters;

  @override
  List<Object?> get props => [latitude, longitude, radiusMeters];
}

/// Who the native layer is monitoring for, and which office version it was
/// configured from. Sent to the native layer, which stamps every detected
/// event from it at detection time. [officeConfigVersion] (the Firestore office
/// document version) is distinct from the native registration generation.
class EmployeeMonitoringConfig extends Equatable {
  const EmployeeMonitoringConfig({
    required this.employeeUid,
    required this.projectId,
    required this.environment,
    required this.officeId,
    required this.officeConfigVersion,
    required this.latitude,
    required this.longitude,
    required this.radiusMeters,
    required this.timezone,
    this.officeName,
  });

  /// The Firebase Auth UID (never the business employee ID).
  final String employeeUid;
  final String projectId;

  /// `production` or `emulator`.
  final String environment;
  final String officeId;
  final int officeConfigVersion;
  final double latitude;
  final double longitude;
  final double radiusMeters;
  final String timezone;

  /// Display name used only in local notification text (null = unknown, wording stays neutral).
  final String? officeName;

  @override
  List<Object?> get props => [
    employeeUid,
    projectId,
    environment,
    officeId,
    officeConfigVersion,
    latitude,
    longitude,
    radiusMeters,
    timezone,
    officeName,
  ];

  @override
  String toString() =>
      'EmployeeMonitoringConfig($environment, v$officeConfigVersion)';
}

/// The employee the device delivers attendance for. A Firebase UID in one
/// project/environment: never a credential.
class EmployeeSyncIdentity extends Equatable {
  const EmployeeSyncIdentity({
    required this.employeeUid,
    required this.projectId,
    required this.environment,
    this.firebase,
  });

  final String employeeUid;
  final String projectId;
  final String environment;

  /// Which Firebase app the native background worker must authenticate with (non-secret).
  final NativeFirebaseSettings? firebase;

  @override
  List<Object?> get props => [employeeUid, projectId, environment, firebase];
}

/// Non-secret description of the Firebase app the native worker uses. NEVER a password, ID token,
/// refresh token or service-account key. The emulator API key is the public placeholder the Dart side
/// already uses; production values come from google-services.json natively.
class NativeFirebaseSettings extends Equatable {
  const NativeFirebaseSettings({
    required this.appName,
    this.applicationId,
    this.apiKey,
    this.emulatorHost,
    this.authPort,
    this.firestorePort,
    this.functionsPort,
  });

  final String appName;
  final String? applicationId;
  final String? apiKey;
  final String? emulatorHost;
  final int? authPort;
  final int? firestorePort;
  final int? functionsPort;

  NativeFirebaseSettings copyWith({
    String? appName,
    String? applicationId,
    String? apiKey,
    String? emulatorHost,
    int? authPort,
    int? firestorePort,
    int? functionsPort,
  }) => NativeFirebaseSettings(
    appName: appName ?? this.appName,
    applicationId: applicationId ?? this.applicationId,
    apiKey: apiKey ?? this.apiKey,
    emulatorHost: emulatorHost ?? this.emulatorHost,
    authPort: authPort ?? this.authPort,
    firestorePort: firestorePort ?? this.firestorePort,
    functionsPort: functionsPort ?? this.functionsPort,
  );

  @override
  List<Object?> get props => [
    appName,
    applicationId,
    apiKey,
    emulatorHost,
    authPort,
    firestorePort,
    functionsPort,
  ];
}

/// Typed state of the local attendance delivery queue for ONE employee. The
/// native layer only reports it for the current sync identity, never for
/// another account.
class SyncStatus extends Equatable {
  const SyncStatus({
    this.applicable = false,
    this.pending = 0,
    this.inFlight = 0,
    this.retryWait = 0,
    this.blockedAuth = 0,
    this.rejected = 0,
    this.synced = 0,
    this.lastSyncedAt,
    this.nextAttemptAt,
    this.transportAvailable = false,
    this.workScheduled = false,
    this.lastResult,
    this.sessionCode,
    this.sessionCheckedAt,
  });

  /// False when the requested employee is not the device's current sync identity.
  final bool applicable;
  final int pending;
  final int inFlight;
  final int retryWait;
  final int blockedAuth;
  final int rejected;
  final int synced;

  /// Server-acknowledged time of the latest delivered event; null when none (never invented).
  final DateTime? lastSyncedAt;
  final DateTime? nextAttemptAt;

  /// An ingestion endpoint exists. False until the trusted endpoint (Task 7.3) is wired.
  final bool transportAvailable;
  final bool workScheduled;

  /// Sanitized code of the last run (for diagnostics), never a message with data.
  final String? lastResult;

  /// Stable code of the last native authentication/authorization check (`AUTHORIZED`, `NO_USER`,
  /// `EMPLOYEE_INACTIVE`, `NETWORK_UNAVAILABLE`...). Null until a check ran. Never a token or message.
  final String? sessionCode;
  final DateTime? sessionCheckedAt;

  /// Recorded locally but not yet acknowledged by the server.
  int get unsynced => pending + inFlight + retryWait + blockedAuth;

  bool get syncing => inFlight > 0;

  @override
  List<Object?> get props => [
    applicable,
    pending,
    inFlight,
    retryWait,
    blockedAuth,
    rejected,
    synced,
    lastSyncedAt,
    nextAttemptAt,
    transportAvailable,
    workScheduled,
    lastResult,
    sessionCode,
    sessionCheckedAt,
  ];
}

/// A locally persisted native geofence event. Field meaning is owned by the
/// Kotlin layer: [id] is the native UUID, [detectedAt] the native detection
/// time, coordinates/accuracy are null when the platform gave none.
class GeofenceEvent extends Equatable {
  const GeofenceEvent({
    required this.id,
    required this.type,
    required this.detectedAt,
    required this.geofenceId,
    required this.source,
    required this.classification,
    this.latitude,
    this.longitude,
    this.accuracyMeters,
    this.deliveryState,
  });

  final String id;
  final String type; // CHECK_IN | CHECK_OUT

  /// Native delivery state of an employee event (PENDING, SYNCED, REJECTED...); null when not reported.
  final String? deliveryState;
  final DateTime detectedAt;
  final String geofenceId;
  final double? latitude;
  final double? longitude;
  final double? accuracyMeters;
  final String source;
  final String classification;

  @override
  List<Object?> get props => [
    id,
    type,
    detectedAt,
    geofenceId,
    latitude,
    longitude,
    accuracyMeters,
    source,
    classification,
    deliveryState,
  ];
}

class MonitoringSnapshot extends Equatable {
  const MonitoringSnapshot({
    this.locationEnabled = false,
    this.fineGranted = false,
    this.coarseGranted = false,
    this.backgroundGranted = false,
    this.office,
    this.monitoringEnabled = false,
    this.registered = false,
    this.presence = Presence.unknown,
    this.lastError,
    this.mode,
    this.ownerUid,
    this.generation = 0,
    this.officeConfigVersion,
    this.deviceRevoked = false,
  });

  /// The server said this phone is not the registered device (persisted natively; monitoring and uploads are parked).
  final bool deviceRevoked;

  final bool locationEnabled;
  final bool fineGranted;
  final bool coarseGranted;
  final bool backgroundGranted;
  final GeofenceTarget? office;
  final bool monitoringEnabled; // user intent, persisted natively
  final bool registered; // platform confirmed the geofence registration
  final Presence presence;
  final String? lastError;

  /// `EMPLOYEE`, `LAB` or `LEGACY` while a registration is active, else null.
  final String? mode;

  /// Firebase UID the active employee registration belongs to.
  final String? ownerUid;

  /// Native registration generation (not the office configuration version).
  final int generation;
  final int? officeConfigVersion;

  bool get isEmployeeMode => mode == 'EMPLOYEE';

  /// "Active" only when the user enabled it, registration succeeded and the
  /// conditions Android needs to deliver events are still met.
  bool get monitoringActive =>
      monitoringEnabled &&
      registered &&
      fineGranted &&
      backgroundGranted &&
      locationEnabled;

  /// Enabled by the user but currently not able to deliver events.
  bool get monitoringImpaired => monitoringEnabled && !monitoringActive;

  @override
  List<Object?> get props => [
    locationEnabled,
    fineGranted,
    coarseGranted,
    backgroundGranted,
    office,
    monitoringEnabled,
    registered,
    presence,
    lastError,
    mode,
    ownerUid,
    generation,
    officeConfigVersion,
    deviceRevoked,
  ];
}

class LocationFix extends Equatable {
  const LocationFix(this.latitude, this.longitude, this.accuracyMeters);
  final double latitude;
  final double longitude;
  final double? accuracyMeters;

  @override
  List<Object?> get props => [latitude, longitude, accuracyMeters];
}
