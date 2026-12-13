/// Display-only device information (minimal metadata; never hardware identifiers).
class DeviceInfoView {
  const DeviceInfoView({
    required this.manufacturer,
    required this.model,
    this.androidVersion,
    this.appVersion,
    this.registeredAt,
    this.lastAuthenticatedAt,
    this.attested,
  });
  final String manufacturer;
  final String model;
  final String? androidVersion;
  final String? appVersion;
  final DateTime? registeredAt;
  final DateTime? lastAuthenticatedAt;

  /// Hardware key attestation was available when the device registered (informational only).
  final bool? attested;

  String get title => '$manufacturer $model'.trim();
}

enum DeviceChangeStatus { pending, approved, rejected, cancelled }

class DeviceChangeRequestView {
  const DeviceChangeRequestView({
    required this.id,
    required this.status,
    required this.createdAt,
    this.reason,
    this.decisionReason,
    this.decidedAt,
    this.requestedDevice,
  });
  final String id;
  final DeviceChangeStatus status;
  final DateTime createdAt;
  final String? reason;
  final String? decisionReason;
  final DateTime? decidedAt;

  /// The device that asked for access (shown to administrators; null for the employee's own view).
  final DeviceInfoView? requestedDevice;
}

/// Why a signed-in employee session is restricted.
enum DeviceRestrictionReason {
  otherDeviceRegistered,

  /// No longer sent by the backend (a revoked employee gets [enrollmentCodeRequired]); kept for compatibility.
  deviceRevokedEnrollmentRequired,
  enrollmentClosed,

  /// No device is registered yet: the administrator must issue a short-lived single-use enrollment code, entered on this phone.
  enrollmentCodeRequired,

  /// A code was supplied but it is wrong, expired or already used.
  enrollmentCodeInvalid,

  /// The server reported an inconsistent registration (`DEVICE_BINDING_INCONSISTENT`): blocked until an administrator fixes it.
  bindingInconsistent,

  /// A reason this app version does not know: still restricted (never unrestricted), generic message.
  unknown,
}

class RestrictedDeviceInfo {
  const RestrictedDeviceInfo({
    required this.reason,
    this.registeredDevice,
    this.pendingRequest,
  });
  final DeviceRestrictionReason reason;

  /// Shown only after credential AND proof-of-possession verification. Manufacturer/model/registration date only.
  final DeviceInfoView? registeredDevice;
  final DeviceChangeRequestView? pendingRequest;
}
