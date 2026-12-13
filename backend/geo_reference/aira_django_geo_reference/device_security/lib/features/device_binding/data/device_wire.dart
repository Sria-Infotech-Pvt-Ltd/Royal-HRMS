import '../domain/device_admin_repository.dart';
import '../domain/device_models.dart';

/// Parsers for the EXACT callable response shapes of functions/src/devices (docs/architecture/device_binding.md).
/// Times are epoch milliseconds (`...Ms` keys). They are verified against real emulator captures in
/// test/features/device_binding/fixtures (see functions/scripts/capture_device_fixtures.js).
class DeviceWire {
  const DeviceWire._();

  static String? str(Object? v) => v is String && v.isNotEmpty ? v : null;

  static DateTime? time(Object? v) => v is num
      ? DateTime.fromMillisecondsSinceEpoch(v.toInt(), isUtc: true)
      : null;

  static Map<String, Object?>? map(Object? v) =>
      v is Map ? Map<String, Object?>.from(v) : null;

  /// Device views: employee `device`, `registeredDevice`, admin `device` and the admin `requested` block.
  static DeviceInfoView? device(Object? raw) {
    final m = map(raw);
    if (m == null) return null;
    final manufacturer = str(m['manufacturer']) ?? '';
    final model = str(m['model']) ?? '';
    if (manufacturer.isEmpty && model.isEmpty) return null;
    return DeviceInfoView(
      manufacturer: manufacturer,
      model: model,
      androidVersion: str(m['androidVersion']),
      appVersion: str(m['appVersion']),
      registeredAt: time(m['registeredAtMs']),
      lastAuthenticatedAt: time(m['lastAuthenticatedAtMs']),
      attested: m['attested'] is bool ? m['attested'] as bool : null,
    );
  }

  static DeviceChangeStatus? status(Object? v) => switch (v) {
    'pending' => DeviceChangeStatus.pending,
    'approved' => DeviceChangeStatus.approved,
    'rejected' => DeviceChangeStatus.rejected,
    'cancelled' => DeviceChangeStatus.cancelled,
    _ => null,
  };

  /// Request views of every callable: `pendingRequest` / `request` / `requestDeviceChange` result (`requestId`) /
  /// admin `requests[]` (`requested` block). Null when the shape or status is not understood.
  static DeviceChangeRequestView? request(Object? raw) {
    final m = map(raw);
    if (m == null) return null;
    final id = str(m['id']) ?? str(m['requestId']);
    final status = DeviceWire.status(m['status']);
    if (id == null || status == null) return null;
    return DeviceChangeRequestView(
      id: id,
      status: status,
      createdAt:
          time(m['createdAtMs']) ??
          DateTime.fromMillisecondsSinceEpoch(0, isUtc: true),
      reason: str(m['reason']),
      decisionReason: str(m['decisionReason']),
      decidedAt: time(m['decidedAtMs']),
      requestedDevice: device(m['requested']),
    );
  }

  static DeviceRestrictionReason restrictionReason(
    Object? wire,
  ) => switch (wire) {
    'OTHER_DEVICE_REGISTERED' => DeviceRestrictionReason.otherDeviceRegistered,
    'ENROLLMENT_CODE_REQUIRED' =>
      DeviceRestrictionReason.enrollmentCodeRequired,
    'ENROLLMENT_CODE_INVALID' => DeviceRestrictionReason.enrollmentCodeInvalid,
    'DEVICE_BINDING_INCONSISTENT' =>
      DeviceRestrictionReason.bindingInconsistent,
    // Unknown reasons stay restricted (never unrestricted) with a generic message.
    _ => DeviceRestrictionReason.unknown,
  };

  /// `completeDeviceAuth` with `state: restricted`.
  static RestrictedDeviceInfo restricted(Map<String, Object?> d) =>
      RestrictedDeviceInfo(
        reason: restrictionReason(d['reason']),
        registeredDevice: device(d['registeredDevice']),
        pendingRequest: request(d['pendingRequest']),
      );

  // ------------------------------------------------------------------ admin

  /// `adminGetEmployeeDevice`: `{enabled:false}` or `{enabled, enforced, status, authVersion, enrollment, device, pendingRequest}`.
  static EmployeeDeviceState employeeDevice(Map<String, Object?> d) {
    if (d['enabled'] != true) return const EmployeeDeviceState.notEnabled();
    final enforced = d['enforced'] == true;
    final status = !enforced
        ? DeviceBindingStatus.notEnabled
        : switch (d['status']) {
            'active' => DeviceBindingStatus.active,
            'revoked' => DeviceBindingStatus.revoked,
            'unenrolled' => DeviceBindingStatus.unenrolled,
            _ => DeviceBindingStatus.notEnabled,
          };
    return EmployeeDeviceState(
      enforced: enforced,
      status: status,
      authVersion: d['authVersion'] is num
          ? (d['authVersion'] as num).toInt()
          : 0,
      device: device(d['device']),
      enrollmentOpenUntil: time(map(d['enrollment'])?['expiresAtMs']),
    );
  }

  static List<Map<String, Object?>> _list(Object? v) => v is List
      ? [
          for (final e in v)
            if (e is Map) Map<String, Object?>.from(e),
        ]
      : const [];

  /// `adminListDeviceHistory` -> `events[]` `{id,type,atMs,byRole,byUid,byName,fingerprintShort,details}`;
  /// `byName` is the acting administrator's full name (null when unavailable: shown as "administrator").
  static List<DeviceHistoryEntry> history(Map<String, Object?> d) => [
    for (final e in _list(d['events']))
      () {
        final details = map(e['details']) ?? const <String, Object?>{};
        final manufacturer = str(details['manufacturer']);
        final model = str(details['model']);
        final title = [?manufacturer, ?model].join(' ');
        return DeviceHistoryEntry(
          type: str(e['type']) ?? 'unknown',
          at: time(e['atMs']),
          byAdmin: e['byRole'] == 'admin'
              ? (str(e['byName']) ?? 'administrator')
              : null,
          reason: str(details['reason']),
          deviceTitle: title.isEmpty ? null : title,
        );
      }(),
  ];

  /// `adminListPendingDeviceChanges` -> `requests[]` (each with the employee's `current` registered device, or null).
  static List<PendingDeviceChange> pending(Map<String, Object?> d) {
    final out = <PendingDeviceChange>[];
    for (final e in _list(d['requests'])) {
      final uid = str(e['uid']);
      final req = request(e);
      if (uid == null || req == null || e['createdAtMs'] is! num) continue;
      out.add(
        PendingDeviceChange(
          uid: uid,
          employeeName: str(e['employeeName']),
          employeeId: str(e['employeeId']),
          request: req,
          currentDevice: device(e['current']),
        ),
      );
    }
    return out;
  }

  /// `adminOpenEnrollment` / `adminChangeRegisteredDevice`: `enrollmentCode` (XXXX-XXXX) + `enrollmentExpiresAtMs`.
  static EnrollmentCodeIssue? enrollmentIssue(Map<String, Object?> d) {
    final code = str(d['enrollmentCode']);
    if (code == null) return null;
    return EnrollmentCodeIssue(
      code: code,
      expiresAt: time(d['enrollmentExpiresAtMs']),
    );
  }
}
