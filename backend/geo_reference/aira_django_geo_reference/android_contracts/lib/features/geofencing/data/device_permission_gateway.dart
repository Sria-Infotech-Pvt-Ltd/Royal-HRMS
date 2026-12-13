import 'package:permission_handler/permission_handler.dart' as ph;

import '../domain/permission_gateway.dart';

class DevicePermissionGateway implements PermissionGateway {
  PermissionOutcome _outcome(ph.PermissionStatus s) {
    if (s.isGranted) return PermissionOutcome.granted;
    if (s.isPermanentlyDenied) return PermissionOutcome.permanentlyDenied;
    return PermissionOutcome.denied;
  }

  @override
  Future<PermissionOutcome> requestForeground() async =>
      _outcome(await ph.Permission.location.request());

  @override
  Future<PermissionOutcome> requestBackground() async =>
      _outcome(await ph.Permission.locationAlways.request());

  @override
  Future<void> openSettings() async {
    await ph.openAppSettings();
  }
}
