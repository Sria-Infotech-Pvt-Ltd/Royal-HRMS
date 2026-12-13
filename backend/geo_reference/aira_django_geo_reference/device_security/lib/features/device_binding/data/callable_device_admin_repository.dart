import 'package:cloud_functions/cloud_functions.dart';

import '../domain/device_admin_repository.dart';
import 'device_wire.dart';

/// Admin callables of docs/architecture/device_binding.md (region asia-south1 is set on the injected instance).
class CallableDeviceAdminRepository implements DeviceAdminRepository {
  /// [functions] is resolved on first use so constructing the repository never touches Firebase.
  CallableDeviceAdminRepository(FirebaseFunctions Function() functions)
    : _functionsProvider = functions;

  final FirebaseFunctions Function() _functionsProvider;
  late final FirebaseFunctions _functions = _functionsProvider();

  static const _timeout = Duration(seconds: 30);

  Future<Map<String, Object?>> _call(
    String name, [
    Map<String, Object?> payload = const {},
  ]) async {
    try {
      final callable = _functions.httpsCallable(
        name,
        options: HttpsCallableOptions(timeout: _timeout),
      );
      final result = await callable.call<Object?>(payload);
      final data = result.data;
      return data is Map ? Map<String, Object?>.from(data) : const {};
    } on FirebaseFunctionsException catch (e) {
      throw _map(e);
    } catch (e) {
      throw const DeviceAdminException(
        'Could not reach the server. Check your connection and try again.',
        code: 'unavailable',
        offline: true,
      );
    }
  }

  static DeviceAdminException _map(FirebaseFunctionsException e) {
    switch (e.code) {
      case 'permission-denied':
      case 'unauthenticated':
        return DeviceAdminException(
          'You do not have permission to do that.',
          code: e.code,
        );
      case 'unavailable':
      case 'deadline-exceeded':
        return DeviceAdminException(
          'Could not reach the server. Check your connection and try again.',
          code: e.code,
          offline: true,
        );
      case 'invalid-argument':
        return DeviceAdminException(
          'Please check the entered information.',
          code: e.code,
        );
      case 'failed-precondition':
      case 'not-found':
      case 'already-exists':
        return DeviceAdminException(
          'This is no longer possible. Refresh and try again.',
          code: e.code,
        );
      default:
        return DeviceAdminException(
          'Something went wrong. Please try again.',
          code: e.code,
        );
    }
  }

  @override
  Future<EmployeeDeviceState> getEmployeeDevice(String uid) async =>
      DeviceWire.employeeDevice(
        await _call('adminGetEmployeeDevice', {'uid': uid}),
      );

  @override
  Future<List<DeviceHistoryEntry>> listHistory(String uid) async =>
      DeviceWire.history(await _call('adminListDeviceHistory', {'uid': uid}));

  @override
  Future<List<PendingDeviceChange>> listPendingChanges() async =>
      DeviceWire.pending(await _call('adminListPendingDeviceChanges'));

  @override
  Future<void> reviewChange({
    required String requestId,
    required bool approve,
    required String reason,
  }) => _call('adminReviewDeviceChange', {
    'requestId': requestId,
    'decision': approve ? 'approve' : 'reject',
    'reason': reason,
  });

  @override
  Future<void> revokeDevice({required String uid, required String reason}) =>
      _call('adminRevokeDevice', {'uid': uid, 'reason': reason});

  EnrollmentCodeIssue _issue(Map<String, Object?> d) {
    final issue = DeviceWire.enrollmentIssue(d);
    if (issue == null) {
      throw const DeviceAdminException(
        'The server did not return an enrollment code. Try again.',
        code: 'invalid_response',
      );
    }
    return issue;
  }

  @override
  Future<EnrollmentCodeIssue> openEnrollment({
    required String uid,
    required int windowHours,
  }) async => _issue(
    await _call('adminOpenEnrollment', {
      'uid': uid,
      'windowHours': windowHours,
    }),
  );

  @override
  Future<EnrollmentCodeIssue> changeRegisteredDevice({
    required String uid,
    required String reason,
  }) async => _issue(
    await _call('adminChangeRegisteredDevice', {'uid': uid, 'reason': reason}),
  );

  @override
  Future<void> enableBinding({required String uid}) =>
      _call('adminEnableDeviceBinding', {'uid': uid});

  @override
  Future<void> disableBinding({required String uid, required String reason}) =>
      _call('adminDisableDeviceBinding', {'uid': uid, 'reason': reason});
}
