import 'package:flutter/services.dart';

import '../../../core/errors/app_failure.dart';

const deviceIdentityChannelName = 'geo_attendance/device_identity';

/// The phone's Keystore-backed identity (native `DeviceIdentityPlugin`).
class DevicePublicKey {
  const DevicePublicKey({
    required this.publicKey,
    required this.fingerprint,
    required this.attested,
    this.keyRegenerated = false,
  });

  /// Base64 X.509 SubjectPublicKeyInfo DER.
  final String publicKey;

  /// Lowercase hex SHA-256 of the SPKI DER.
  final String fingerprint;
  final bool attested;

  /// The previous key was lost/invalidated and replaced: this phone is a new device identity.
  final bool keyRegenerated;
}

/// Minimal metadata (never hardware identifiers).
class DeviceMetadata {
  const DeviceMetadata({
    required this.manufacturer,
    required this.model,
    required this.androidVersion,
    required this.appVersion,
  });
  final String manufacturer;
  final String model;
  final String androidVersion;
  final String appVersion;

  Map<String, Object?> toJson() => {
    'manufacturer': manufacturer,
    'model': model,
    'androidVersion': androidVersion,
    'appVersion': appVersion,
  };
}

/// The native key was regenerated while signing: the caller must restart the flow with the new public key.
class DeviceKeyChangedException implements Exception {
  const DeviceKeyChangedException();
}

abstract interface class DeviceIdentityGateway {
  Future<DevicePublicKey> getPublicKey();

  /// Base64 DER ECDSA/SHA-256 signature of the UTF-8 [payload].
  /// Throws [DeviceKeyChangedException] when the key had to be regenerated first.
  Future<String> sign(String payload);
  Future<DeviceMetadata> getMetadata();
}

class MethodChannelDeviceIdentityGateway implements DeviceIdentityGateway {
  MethodChannelDeviceIdentityGateway({MethodChannel? channel})
    : _channel = channel ?? const MethodChannel(deviceIdentityChannelName);

  final MethodChannel _channel;

  AppFailure _platform(Object e) => AppFailure.of(
    FailureCategory.platform,
    reason: 'device_identity_unavailable',
    message: 'This phone could not prepare its secure device identity.',
    cause: e,
  );

  Future<Map<Object?, Object?>> _call(
    String method, [
    Map<String, Object?>? args,
  ]) async {
    try {
      final r = await _channel.invokeMethod<Object?>(method, args);
      if (r is! Map) throw StateError('unexpected reply');
      return r;
    } on PlatformException catch (e) {
      if (e.code == 'key_changed') throw const DeviceKeyChangedException();
      throw _platform(e);
    } on MissingPluginException catch (e) {
      throw _platform(e);
    } on StateError catch (e) {
      throw _platform(e);
    }
  }

  @override
  Future<DevicePublicKey> getPublicKey() async {
    final m = await _call('getPublicKey');
    final key = m['publicKey'];
    final fp = m['fingerprint'];
    if (key is! String || fp is! String || key.isEmpty || fp.isEmpty) {
      throw _platform('malformed key reply');
    }
    return DevicePublicKey(
      publicKey: key,
      fingerprint: fp,
      attested: m['attested'] == true,
      keyRegenerated: m['keyRegenerated'] == true,
    );
  }

  @override
  Future<String> sign(String payload) async {
    final m = await _call('sign', {'payload': payload});
    final s = m['signature'];
    if (s is! String || s.isEmpty) throw _platform('malformed signature reply');
    return s;
  }

  @override
  Future<DeviceMetadata> getMetadata() async {
    final m = await _call('getMetadata');
    String s(String k) => m[k] is String ? m[k]! as String : '';
    return DeviceMetadata(
      manufacturer: s('manufacturer'),
      model: s('model'),
      androidVersion: s('androidVersion'),
      appVersion: s('appVersion'),
    );
  }
}
