import '../../auth/domain/app_user.dart';
import '../../geofencing/domain/geofence_models.dart';
import '../../office/domain/office_config.dart';

/// What the employee sees. [starting] doubles as "all prerequisites hold".
enum MonitoringStatus {
  /// No employee session (signed out, administrator, unsupported role).
  notApplicable,
  checking,
  officeNotConfigured,
  officeInactive,
  locationPermissionRequired,
  preciseLocationRequired,
  backgroundLocationRequired,
  locationServicesDisabled,
  starting,
  active,
  stopped,
  error,

  /// The office could not be reached; the previously authorized registration
  /// keeps running natively until the server can be consulted again.
  offlineAuthorized,

  /// The server rejected this phone (not the employee's registered device): nothing is monitored or uploaded.
  deviceNotAuthorized,
}

/// The authenticated session as the monitoring feature needs it. It is derived
/// from AuthBloc state by the composition layer; this feature never owns auth.
class MonitoringSession {
  const MonitoringSession({
    required this.uid,
    required this.role,
    required this.isActive,
    required this.sessionId,
  });

  /// The Firebase Auth UID.
  final String uid;
  final UserRole role;
  final bool isActive;
  final int sessionId;

  bool get isEligibleEmployee => role == UserRole.employee && isActive;
}

/// Pure eligibility rules (spec §5). Steps 1–4 (valid, server-authorized,
/// active employee) are what an [AuthAuthenticated] state already guarantees;
/// the rest are evaluated here from the server-confirmed office and the device.
abstract final class MonitoringEligibility {
  static MonitoringStatus evaluate({
    required MonitoringSession? session,
    required bool officeLoaded,
    required OfficeConfig? office,
    required MonitoringSnapshot device,
  }) {
    if (session == null || !session.isEligibleEmployee) {
      return MonitoringStatus.notApplicable;
    }
    if (device.deviceRevoked) return MonitoringStatus.deviceNotAuthorized;
    if (!officeLoaded) return MonitoringStatus.checking;
    if (office == null) return MonitoringStatus.officeNotConfigured;
    if (!office.isActive) return MonitoringStatus.officeInactive;
    if (!device.fineGranted && !device.coarseGranted) {
      return MonitoringStatus.locationPermissionRequired;
    }
    if (!device.fineGranted) return MonitoringStatus.preciseLocationRequired;
    if (!device.backgroundGranted) {
      return MonitoringStatus.backgroundLocationRequired;
    }
    if (!device.locationEnabled) {
      return MonitoringStatus.locationServicesDisabled;
    }
    return MonitoringStatus.starting;
  }

  static EmployeeMonitoringConfig configFor({
    required MonitoringSession session,
    required OfficeConfig office,
    required String projectId,
    required String environment,
  }) => EmployeeMonitoringConfig(
    employeeUid: session.uid,
    projectId: projectId,
    environment: environment,
    officeId: mainOfficeId,
    officeConfigVersion: office.configVersion,
    latitude: office.latitude,
    longitude: office.longitude,
    radiusMeters: office.radiusMeters,
    timezone: office.timezone,
    officeName: office.name,
  );
}
