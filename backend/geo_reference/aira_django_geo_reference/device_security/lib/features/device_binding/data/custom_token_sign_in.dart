import 'package:firebase_auth/firebase_auth.dart';
import 'package:flutter/services.dart';

import '../domain/device_session_claims.dart';

/// The Firebase Auth operations the device workflow needs (a seam so the service is testable without Firebase).
abstract interface class CustomTokenSignIn {
  /// The signed-in uid (the credential session), or null.
  String? get currentUid;

  /// Signs in with the server-minted custom token and forces an ID-token refresh so the `dev` claim is present.
  /// Returns the `dev` claim of the refreshed ID token (null when absent) so the caller can verify it.
  Future<String?> signInWithCustomTokenAndRefresh(String customToken);
}

/// Uses the injected [FirebaseAuth] of the selected app (never the global instance).
class FirebaseCustomTokenSignIn
    implements CustomTokenSignIn, DeviceSessionClaims {
  FirebaseCustomTokenSignIn(this._auth);

  final FirebaseAuth Function() _auth;

  @override
  String? get currentUid => _auth().currentUser?.uid;

  @override
  Future<String?> signInWithCustomTokenAndRefresh(String customToken) async {
    final auth = _auth();
    await auth.signInWithCustomToken(customToken);
    final user = auth.currentUser;
    if (user == null) return null;
    await user.getIdToken(true);
    final dev = (await user.getIdTokenResult(false)).claims?['dev'];
    return dev is String && dev.isNotEmpty ? dev : null;
  }

  @override
  Future<bool> hasValidDeviceClaim() async {
    try {
      final user = _auth().currentUser;
      if (user == null) return false;
      final r = await user.getIdTokenResult(false);
      final dev = r.claims?['dev'];
      final exp = r.expirationTime;
      return dev is String &&
          dev.isNotEmpty &&
          exp != null &&
          exp.isAfter(DateTime.now());
    } catch (_) {
      return false;
    }
  }
}

/// Clears the native `device_revoked` flag, but ONLY after a trusted, server-confirmed outcome: an `authorized` result whose
/// custom token was applied and whose ID token carries the local key's fingerprint as `dev`, or an `unrestricted` result
/// that carries an audited administrator rollback proof (`adminRollback`). Never on cached state, errors or ambiguity.
abstract interface class DeviceRevocationGate {
  Future<void> clearRevoked();

  /// A different employee's own server-confirmed state lifts a flag that belongs to someone else (never the owner's).
  Future<void> clearRevokedForOtherEmployee(String uid);
}

class MethodChannelDeviceRevocationGate implements DeviceRevocationGate {
  MethodChannelDeviceRevocationGate({MethodChannel? channel})
    : _channel = channel ?? const MethodChannel('geo_attendance/geofence');

  final MethodChannel _channel;

  @override
  Future<void> clearRevoked() async {
    try {
      await _channel.invokeMethod<Object?>('clearDeviceRevoked');
    } on PlatformException {
      // Best effort: the next authorized session clears it again.
    } on MissingPluginException {
      // No native side (tests, other platforms).
    }
  }

  @override
  Future<void> clearRevokedForOtherEmployee(String uid) async {
    try {
      await _channel.invokeMethod<Object?>(
        'clearDeviceRevokedForOtherEmployee',
        {'uid': uid},
      );
    } on PlatformException {
      // Best effort: stays blocked (fail closed).
    } on MissingPluginException {
      // No native side.
    }
  }
}
