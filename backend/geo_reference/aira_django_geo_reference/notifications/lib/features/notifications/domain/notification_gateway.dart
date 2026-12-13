/// Android notification permission (POST_NOTIFICATIONS is a runtime permission on Android 13+; earlier versions need none).
enum NotificationPermissionState {
  granted,
  denied,
  permanentlyDenied,
  notRequired,
}

/// What the employee's phone currently allows. Never assumed: read from the platform.
class NotificationStatus {
  const NotificationStatus({
    required this.permission,
    required this.channelEnabled,
    required this.appEnabled,
  });

  final NotificationPermissionState permission;

  /// The attendance notification channel is not blocked/muted to nothing by the user.
  final bool channelEnabled;

  /// Notifications for the app are enabled in system settings overall.
  final bool appEnabled;

  bool get canNotify =>
      appEnabled &&
      channelEnabled &&
      permission != NotificationPermissionState.denied &&
      permission != NotificationPermissionState.permanentlyDenied;
}

/// Contract used by the profile/settings screen and the app layer. Implemented by the platform gateway
/// (`PlatformNotificationGateway`, Agent A).
abstract class NotificationGateway {
  Future<NotificationStatus> status();

  /// Shows the system permission prompt when it can still be shown; otherwise returns the current status.
  Future<NotificationStatus> request();

  /// Opens the app's notification settings in system settings.
  Future<void> openSettings();

  /// Whether the notification permission prompt has already been shown to this employee on this phone (persisted
  /// natively, so it survives app sessions and restarts). Never prompt again when true.
  Future<bool> wasPermissionRequested();

  /// Records that the permission prompt has been shown (call right before showing it).
  Future<void> markPermissionRequested();
}
