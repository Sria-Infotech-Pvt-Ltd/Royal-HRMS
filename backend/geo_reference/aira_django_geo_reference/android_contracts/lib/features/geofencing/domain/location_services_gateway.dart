enum LocationResolutionResult {
  /// Location services are now on (the native resolution dialog was accepted, or they already were).
  enabled,

  /// The employee chose not to enable location.
  declined,

  /// The native resolution dialog is unavailable on this device: use [LocationServicesGateway.openSettings].
  unavailable,
}

/// Device location services (the system-wide location switch), separate from app permissions. Implemented by the platform
/// gateway (`PlatformLocationServicesGateway`, Agent B).
abstract class LocationServicesGateway {
  /// True when device location services are on.
  Future<bool> isEnabled();

  /// Shows the native Android 'Turn on location' resolution dialog (Play Services SettingsClient) when supported.
  Future<LocationResolutionResult> requestEnable();

  /// Opens the system location settings (the fallback).
  Future<void> openSettings();
}
