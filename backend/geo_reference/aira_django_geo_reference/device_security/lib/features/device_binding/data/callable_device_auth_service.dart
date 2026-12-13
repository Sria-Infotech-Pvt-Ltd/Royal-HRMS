import 'package:cloud_functions/cloud_functions.dart';

import '../../../core/errors/app_failure.dart';
import '../domain/device_auth_service.dart';
import '../domain/device_models.dart';
import '../domain/device_session.dart';
import 'custom_token_sign_in.dart';
import 'device_identity_gateway.dart';
import 'device_wire.dart';

/// The Android applicationId; the server checks the same value in the signed payload.
const deviceAuthAppId = 'com.sriainfotech.geoattendance';
const deviceAuthPayloadPrefix = 'geo-attendance-device-auth-v1';
const deviceChangePayloadPrefix = 'geo-attendance-device-change-v1';

/// Signed text of the contract: `<prefix>\n<uid>\n<challengeId>\n<nonce>\n<fingerprint>\n<appId>`.
String deviceProofPayload({
  required String prefix,
  required String uid,
  required String challengeId,
  required String nonce,
  required String fingerprint,
  String appId = deviceAuthAppId,
}) => [prefix, uid, challengeId, nonce, fingerprint, appId].join('\n');

/// A callable failed. [code] is the Firebase Functions code (`unavailable` when the transport itself failed).
class DeviceCallException implements Exception {
  const DeviceCallException(this.code, {this.reason, this.cause});
  final String code;
  final String? reason;
  final Object? cause;
}

/// The device-workflow callables behind a seam (tests supply a fake).
abstract interface class DeviceCallables {
  Future<Map<String, Object?>> call(String name, Map<String, Object?> payload);
}

class FunctionsDeviceCallables implements DeviceCallables {
  FunctionsDeviceCallables(this._functions);

  /// The instance of the selected app, in region asia-south1 (see FirebaseInstances).
  final FirebaseFunctions Function() _functions;
  static const _timeout = Duration(seconds: 30);

  @override
  Future<Map<String, Object?>> call(
    String name,
    Map<String, Object?> payload,
  ) async {
    try {
      final callable = _functions().httpsCallable(
        name,
        options: HttpsCallableOptions(timeout: _timeout),
      );
      final result = await callable.call<Object?>(payload);
      final data = result.data;
      return data is Map ? Map<String, Object?>.from(data) : const {};
    } on FirebaseFunctionsException catch (e) {
      final d = e.details;
      throw DeviceCallException(
        e.code,
        reason: d is Map ? d['reason'] as String? : null,
        cause: e,
      );
    } catch (e) {
      throw DeviceCallException('unavailable', cause: e);
    }
  }
}

class CallableDeviceAuthService implements DeviceAuthService {
  CallableDeviceAuthService({
    required this._callables,
    required this._identity,
    required this._signIn,
    this._revocation,
    this._holder,
    this._currentUid,
    this._appId = deviceAuthAppId,
  });

  final DeviceCallables _callables;
  final DeviceIdentityGateway _identity;
  final CustomTokenSignIn _signIn;
  final DeviceRevocationGate? _revocation;
  final DeviceSessionHolder? _holder;
  final String? Function()? _currentUid;
  final String _appId;

  // ------------------------------------------------------------------ flows

  @override
  Future<DeviceAuthOutcome> authenticate({String? enrollmentCode}) async {
    try {
      final proof = await _prove(deviceAuthPayloadPrefix);
      final data = await _callables.call('completeDeviceAuth', {
        'challengeId': proof.challengeId,
        'publicKey': proof.key.publicKey,
        'signature': proof.signature,
        'metadata': proof.metadata.toJson(),
        'attested': proof.key.attested,
        if (enrollmentCode != null && enrollmentCode.trim().isNotEmpty)
          'enrollmentCode': enrollmentCode.trim(),
      });
      switch (data['state']) {
        case 'authorized':
          final token = data['customToken'];
          if (token is! String || token.isEmpty) {
            throw _failure(
              FailureCategory.serialization,
              'missing_custom_token',
            );
          }
          final dev = await _signIn.signInWithCustomTokenAndRefresh(token);
          // The applied session must be THIS phone's: the `dev` claim equals the local key fingerprint.
          if (dev == null || dev != proof.key.fingerprint) {
            throw _failure(
              FailureCategory.authorization,
              'device_claim_mismatch',
            );
          }
          await _revocation?.clearRevoked();
          final device = DeviceWire.device(data['device']);
          _holder?.device.value = device;
          return DeviceAuthorized(
            firstRegistration: data['firstRegistration'] == true,
            device: device,
          );
        case 'unrestricted':
          // Unrestricted alone proves nothing about a previous revocation (no registry, cached or ambiguous state). Only an
          // audited administrator rollback proof (adminRollback{auditId, atMs}) lifts the native revoked flag.
          if (_hasRollbackProof(data['adminRollback'])) {
            await _revocation?.clearRevoked();
          } else {
            // The revoked flag is owned by the employee whose proof was rejected. This employee's own state is confirmed
            // unrestricted by the server, so a flag owned by someone else must not block them.
            final uid = _currentUid?.call();
            if (uid != null && uid.isNotEmpty) {
              await _revocation?.clearRevokedForOtherEmployee(uid);
            }
          }
          return const DeviceUnrestricted();
        case 'restricted':
          return DeviceRestricted(DeviceWire.restricted(data));
        default:
          throw _failure(FailureCategory.serialization, 'unknown_state');
      }
    } on DeviceCallException catch (e) {
      // Marker present but registry unusable: blocked (never unrestricted, never authorized).
      if (e.code == 'failed-precondition' &&
          e.reason == 'DEVICE_BINDING_INCONSISTENT') {
        return const DeviceRestricted(
          RestrictedDeviceInfo(
            reason: DeviceRestrictionReason.bindingInconsistent,
          ),
        );
      }
      throw _map(e);
    } on AppFailure {
      rethrow;
    } catch (e) {
      // Sign-in with the custom token failed, or something unexpected: never authorized.
      throw AppFailure.of(
        FailureCategory.unknown,
        reason: 'device_auth_failed',
        cause: e,
      );
    }
  }

  @override
  Future<DeviceChangeRequestView> requestChange({String? reason}) async {
    try {
      final proof = await _prove(deviceChangePayloadPrefix);
      final data = await _callables.call('requestDeviceChange', {
        'challengeId': proof.challengeId,
        'publicKey': proof.key.publicKey,
        'signature': proof.signature,
        'metadata': proof.metadata.toJson(),
        'attested': proof.key.attested,
        if (reason != null && reason.trim().isNotEmpty) 'reason': reason.trim(),
      });
      final request = DeviceWire.request(data);
      if (request == null) {
        throw _failure(FailureCategory.serialization, 'invalid_request');
      }
      return request;
    } on DeviceCallException catch (e) {
      throw _map(e);
    } on AppFailure {
      rethrow;
    }
  }

  @override
  Future<void> cancelRequest(String requestId) async {
    try {
      await _callables.call('cancelDeviceChange', {'requestId': requestId});
    } on DeviceCallException catch (e) {
      throw _map(e);
    }
  }

  @override
  Future<DeviceChangeRequestView?> latestRequest() async {
    try {
      final data = await _callables.call('getDeviceChangeStatus', const {});
      return DeviceWire.request(data['request']);
    } on DeviceCallException catch (e) {
      throw _map(e);
    }
  }

  // --------------------------------------------------------------- internals

  Future<_Proof> _prove(String prefix) async {
    // The native key can be regenerated between steps (invalidated key): restart once with the new key.
    for (var attempt = 0; ; attempt++) {
      final uid = _signIn.currentUid;
      if (uid == null) {
        throw AppFailure.of(
          FailureCategory.authentication,
          reason: 'no_session',
        );
      }
      final begin = await _callables.call('beginDeviceAuth', const {});
      final challengeId = begin['challengeId'];
      final nonce = begin['nonce'];
      if (challengeId is! String ||
          nonce is! String ||
          challengeId.isEmpty ||
          nonce.isEmpty) {
        throw _failure(FailureCategory.serialization, 'invalid_challenge');
      }
      try {
        final key = await _identity.getPublicKey();
        final signature = await _identity.sign(
          deviceProofPayload(
            prefix: prefix,
            uid: uid,
            challengeId: challengeId,
            nonce: nonce,
            fingerprint: key.fingerprint,
            appId: _appId,
          ),
        );
        final metadata = await _identity.getMetadata();
        return _Proof(challengeId, key, signature, metadata);
      } on DeviceKeyChangedException {
        if (attempt >= 1) {
          throw _failure(FailureCategory.platform, 'device_key_unstable');
        }
      }
    }
  }

  static bool _hasRollbackProof(Object? v) {
    if (v is! Map) return false;
    final id = v['auditId'];
    final at = v['atMs'];
    return id is String && id.isNotEmpty && at is num && at > 0;
  }

  AppFailure _failure(FailureCategory c, String reason) =>
      AppFailure.of(c, reason: reason);

  AppFailure _map(DeviceCallException e) {
    switch (e.code) {
      case 'unavailable':
        return AppFailure.of(
          FailureCategory.network,
          reason: 'device_auth_unavailable',
          cause: e.cause,
        );
      case 'deadline-exceeded':
        return AppFailure.of(
          FailureCategory.timeout,
          reason: 'device_auth_timeout',
          cause: e.cause,
        );
      case 'unauthenticated':
        return AppFailure.of(
          FailureCategory.authentication,
          reason: 'device_auth_unauthenticated',
          cause: e.cause,
        );
      case 'permission-denied':
        return AppFailure.of(
          FailureCategory.authorization,
          reason: e.reason?.toLowerCase() ?? 'device_auth_denied',
          cause: e.cause,
        );
      case 'resource-exhausted':
        return AppFailure.of(
          FailureCategory.network,
          reason: 'device_auth_rate_limited',
          message:
              'Too many attempts. Please wait a few minutes and try again.',
          cause: e.cause,
        );
      case 'already-exists':
      case 'failed-precondition':
        return AppFailure.of(
          FailureCategory.conflict,
          reason: e.reason?.toLowerCase() ?? 'device_request_conflict',
          message: e.reason == 'ALREADY_PENDING'
              ? 'A device change request is already pending.'
              : null,
          cause: e.cause,
        );
      case 'invalid-argument':
        return AppFailure.of(
          FailureCategory.validation,
          reason: 'device_auth_invalid',
          cause: e.cause,
        );
      default:
        return AppFailure.of(
          FailureCategory.unknown,
          reason: 'device_auth_${e.code.replaceAll('-', '_')}',
          cause: e.cause,
        );
    }
  }
}

class _Proof {
  _Proof(this.challengeId, this.key, this.signature, this.metadata);
  final String challengeId;
  final DevicePublicKey key;
  final String signature;
  final DeviceMetadata metadata;
}
