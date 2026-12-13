enum PermissionOutcome { granted, denied, permanentlyDenied }

abstract interface class PermissionGateway {
  /// Requests foreground location (fine + coarse).
  Future<PermissionOutcome> requestForeground();

  /// Requests background ("Allow all the time"). Must follow foreground.
  Future<PermissionOutcome> requestBackground();
  Future<void> openSettings();
}
