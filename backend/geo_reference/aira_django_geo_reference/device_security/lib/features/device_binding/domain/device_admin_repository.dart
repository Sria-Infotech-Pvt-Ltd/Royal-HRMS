import 'device_models.dart';

enum DeviceBindingStatus { notEnabled, unenrolled, active, revoked }

/// The one-time enrollment code issued by an administrator. The plaintext is returned ONCE by the server and must never
/// be stored or logged.
class EnrollmentCodeIssue {
  const EnrollmentCodeIssue({required this.code, this.expiresAt});
  final String code;
  final DateTime? expiresAt;
  @override
  String toString() => 'EnrollmentCodeIssue(<redacted>)';
}

/// Administrator's view of one employee's device registry (metadata only; never public keys).
class EmployeeDeviceState {
  const EmployeeDeviceState({
    required this.enforced,
    required this.status,
    this.authVersion = 0,
    this.device,
    this.enrollmentOpenUntil,
  });

  /// Employee without a registry: behaves as before.
  const EmployeeDeviceState.notEnabled()
    : enforced = false,
      status = DeviceBindingStatus.notEnabled,
      authVersion = 0,
      device = null,
      enrollmentOpenUntil = null;

  final bool enforced;
  final DeviceBindingStatus status;
  final int authVersion;
  final DeviceInfoView? device;
  final DateTime? enrollmentOpenUntil;
}

class DeviceHistoryEntry {
  const DeviceHistoryEntry({
    required this.type,
    required this.at,
    this.byAdmin,
    this.reason,
    this.deviceTitle,
  });
  final String type;
  final DateTime? at;
  final String? byAdmin;
  final String? reason;
  final String? deviceTitle;
}

/// A pending request with the current and the requested device, for review.
class PendingDeviceChange {
  const PendingDeviceChange({
    required this.uid,
    required this.request,
    this.employeeName,
    this.employeeId,
    this.currentDevice,
  });
  final String uid;
  final String? employeeName;
  final String? employeeId;
  final DeviceChangeRequestView request;
  final DeviceInfoView? currentDevice;
}

class DeviceAdminException implements Exception {
  const DeviceAdminException(this.message, {this.code, this.offline = false});
  final String message;
  final String? code;
  final bool offline;
  @override
  String toString() => 'DeviceAdminException($code)';
}

/// Administrator device management; implemented over the admin callables.
abstract class DeviceAdminRepository {
  Future<EmployeeDeviceState> getEmployeeDevice(String uid);
  Future<List<DeviceHistoryEntry>> listHistory(String uid);
  Future<List<PendingDeviceChange>> listPendingChanges();
  Future<void> reviewChange({
    required String requestId,
    required bool approve,
    required String reason,
  });
  Future<void> revokeDevice({required String uid, required String reason});

  /// Opens enrollment and returns the single-use code (shown once to the administrator).
  Future<EnrollmentCodeIssue> openEnrollment({
    required String uid,
    required int windowHours,
  });

  /// Revokes the current device, opens enrollment and returns the new code.
  Future<EnrollmentCodeIssue> changeRegisteredDevice({
    required String uid,
    required String reason,
  });

  /// Creates the binding (no code); enrollment is opened separately.
  Future<void> enableBinding({required String uid});

  /// Rollback: removes enforcement for the employee (audited).
  Future<void> disableBinding({required String uid, required String reason});
}
