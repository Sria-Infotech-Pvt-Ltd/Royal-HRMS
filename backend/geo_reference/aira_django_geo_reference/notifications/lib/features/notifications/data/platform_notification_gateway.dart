import 'package:flutter/services.dart';
import 'package:permission_handler/permission_handler.dart';

import '../domain/notification_gateway.dart';

/// Reads the notification permission through permission_handler and the channel/app-level switches from the
/// native `geo_attendance/notifications` channel. Failures never throw: an unreadable state is reported as
/// "not enabled" so the UI never claims notifications work when it could not verify it.
class PlatformNotificationGateway implements NotificationGateway {
  PlatformNotificationGateway({
    MethodChannel? channel,
    Future<PermissionStatus> Function()? readPermission,
    Future<PermissionStatus> Function()? requestPermission,
  }) : _channel =
           channel ?? const MethodChannel('geo_attendance/notifications'),
       _read = readPermission ?? (() => Permission.notification.status),
       _request =
           requestPermission ?? (() => Permission.notification.request());

  final MethodChannel _channel;
  final Future<PermissionStatus> Function() _read;
  final Future<PermissionStatus> Function() _request;

  @override
  Future<NotificationStatus> status() async =>
      _compose(await _safePermission(_read));

  @override
  Future<NotificationStatus> request() async {
    var permission = await _safePermission(_read);
    if (permission == NotificationPermissionState.denied) {
      // Persist BEFORE the prompt so a process kill during it can never lead to a second prompt.
      await markPermissionRequested();
      permission = await _safePermission(_request);
    }
    return _compose(permission);
  }

  @override
  Future<void> openSettings() async {
    try {
      await _channel.invokeMethod<void>('openSettings');
    } on PlatformException {
      // Nothing to open; the caller keeps showing the current status.
    } on MissingPluginException {
      // Not available on this platform.
    }
  }

  /// Unreadable state counts as "already requested" so a native failure can never cause repeated prompts.
  @override
  Future<bool> wasPermissionRequested() async {
    try {
      return await _channel.invokeMethod<bool>('wasPermissionRequested') ??
          true;
    } on PlatformException {
      return true;
    } on MissingPluginException {
      return true;
    }
  }

  @override
  Future<void> markPermissionRequested() async {
    try {
      await _channel.invokeMethod<void>('markPermissionRequested');
    } on PlatformException {
      // Best effort.
    } on MissingPluginException {
      // Not available on this platform.
    }
  }

  Future<NotificationPermissionState> _safePermission(
    Future<PermissionStatus> Function() read,
  ) async {
    try {
      return _map(await read());
    } catch (_) {
      return NotificationPermissionState.denied;
    }
  }

  // permission_handler reports `granted` below Android 13 (no runtime permission), so notRequired is never
  // produced by a real device; it is kept for platforms that report restricted/provisional.
  NotificationPermissionState _map(PermissionStatus s) => switch (s) {
    PermissionStatus.granted ||
    PermissionStatus.limited ||
    PermissionStatus.provisional => NotificationPermissionState.granted,
    PermissionStatus.permanentlyDenied =>
      NotificationPermissionState.permanentlyDenied,
    PermissionStatus.restricted => NotificationPermissionState.notRequired,
    PermissionStatus.denied => NotificationPermissionState.denied,
  };

  Future<NotificationStatus> _compose(
    NotificationPermissionState permission,
  ) async {
    var app = false;
    var channel = false;
    try {
      final m = await _channel.invokeMapMethod<String, Object?>('getStatus');
      app = m?['appEnabled'] == true;
      channel = m?['channelEnabled'] == true;
    } on PlatformException {
      // keep false
    } on MissingPluginException {
      // keep false
    }
    return NotificationStatus(
      permission: permission,
      channelEnabled: channel,
      appEnabled: app,
    );
  }
}
