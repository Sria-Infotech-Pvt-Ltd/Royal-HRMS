import 'device_models.dart';

sealed class DeviceAuthOutcome {
  const DeviceAuthOutcome();
}

/// This phone is the employee's registered device; the session is now device-scoped (custom token applied).
class DeviceAuthorized extends DeviceAuthOutcome {
  const DeviceAuthorized({required this.firstRegistration, this.device});
  final bool firstRegistration;

  /// This phone's own registered-device record (read-only information for My Profile).
  final DeviceInfoView? device;
}

/// Binding is not enforced for this employee (no registry or enforced=false): behaves exactly as before.
class DeviceUnrestricted extends DeviceAuthOutcome {
  const DeviceUnrestricted();
}

/// Another device is registered (or enrollment is required): no dashboard, monitoring or uploads.
class DeviceRestricted extends DeviceAuthOutcome {
  const DeviceRestricted(this.info);
  final RestrictedDeviceInfo info;
}

/// Employee-side device workflow over the callables in docs/architecture/device_binding.md.
abstract class DeviceAuthService {
  /// begin → sign with the Keystore key → complete (→ sign in with the returned custom token when authorized).
  /// Throws a typed failure on network/server errors (never reports 'authorized' without the server saying so).
  ///
  /// [enrollmentCode] is the administrator-issued, short-lived, single-use code (only needed when no device is registered yet).
  Future<DeviceAuthOutcome> authenticate({String? enrollmentCode});

  /// Fresh proof of possession + creates the single pending request.
  Future<DeviceChangeRequestView> requestChange({String? reason});

  Future<void> cancelRequest(String requestId);

  Future<DeviceChangeRequestView?> latestRequest();
}
