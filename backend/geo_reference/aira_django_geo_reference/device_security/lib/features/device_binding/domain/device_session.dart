import 'device_models.dart';

/// A tiny observable value (pure Dart, so it can live in the domain layer).
class DeviceValue {
  DeviceInfoView? _value;
  final List<void Function()> _listeners = [];

  DeviceInfoView? get value => _value;

  set value(DeviceInfoView? v) {
    if (identical(_value, v)) return;
    _value = v;
    for (final l in List.of(_listeners)) {
      l();
    }
  }

  void addListener(void Function() l) => _listeners.add(l);
  void removeListener(void Function() l) => _listeners.remove(l);
}

/// The signed-in employee's own registered-device record, set by the device-auth flow after an 'authorized' outcome and
/// cleared on sign-out. Read-only information for My Profile. Never holds keys or identifiers beyond display metadata.
class DeviceSessionHolder {
  final DeviceValue device = DeviceValue();
}
