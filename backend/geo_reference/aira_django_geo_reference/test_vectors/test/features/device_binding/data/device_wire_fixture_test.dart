import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:geo_attendance/features/device_binding/data/device_wire.dart';
import 'package:geo_attendance/features/device_binding/domain/device_admin_repository.dart';
import 'package:geo_attendance/features/device_binding/domain/device_models.dart';

/// Parses REAL responses captured from the isolated Functions emulator
/// (functions/scripts/capture_device_fixtures.js). These tests pin the Dart side to the backend's actual shapes.
Map<String, Object?> result(String name) {
  final raw = File(
    'test/features/device_binding/fixtures/$name.json',
  ).readAsStringSync();
  final body = jsonDecode(raw) as Map<String, Object?>;
  return Map<String, Object?>.from(body['result']! as Map);
}

Map<String, Object?> error(String name) {
  final raw = File(
    'test/features/device_binding/fixtures/$name.json',
  ).readAsStringSync();
  return Map<String, Object?>.from(
    (jsonDecode(raw) as Map<String, Object?>)['error']! as Map,
  );
}

void main() {
  test('pending list carries the employee current device for review', () {
    final out = DeviceWire.pending({
      'requests': [
        {
          'id': 'r1',
          'uid': 'u1',
          'status': 'pending',
          'createdAtMs': 1796357450199,
          'employeeName': 'Asha Verma',
          'employeeId': 'E-001',
          'requested': {'manufacturer': 'Moto', 'model': 'New'},
          'current': {
            'manufacturer': 'Samsung',
            'model': 'Old',
            'registeredAtMs': 1796350000000,
          },
        },
      ],
    });
    expect(out, hasLength(1));
    expect(out.first.currentDevice?.title, 'Samsung Old');
    expect(out.first.request.requestedDevice?.title, 'Moto New');
  });

  group('employee callables', () {
    test('beginDeviceAuth: challengeId, nonce, expiresAtMs', () {
      final d = result('begin');
      expect(d['challengeId'], isA<String>());
      expect(d['nonce'], isA<String>());
      expect(d['expiresAtMs'], isA<int>());
    });

    test('authorized (first registration and repeat)', () {
      for (final n in [
        'complete_authorized_first',
        'complete_authorized_again',
      ]) {
        final d = result(n);
        expect(d['state'], 'authorized');
        expect(d['customToken'], isA<String>());
        final dev = DeviceWire.device(d['device'])!;
        expect(dev.title, 'Acme Pixel 8');
        expect(dev.androidVersion, '14');
        expect(dev.appVersion, '1.0.0+1');
        expect(dev.registeredAt, isNotNull);
        expect(dev.attested, isFalse);
      }
      expect(result('complete_authorized_first')['firstRegistration'], isTrue);
      expect(result('complete_authorized_again')['firstRegistration'], isFalse);
    });

    test('unrestricted', () {
      expect(result('complete_unrestricted'), {'state': 'unrestricted'});
      final rb = result('complete_unrestricted_admin_rollback');
      expect(rb['state'], 'unrestricted');
      expect((rb['adminRollback']! as Map)['auditId'], isA<String>());
      expect((rb['adminRollback']! as Map)['atMs'], isA<int>());
    });

    test(
      'restricted: other device, with registered device and pending request',
      () {
        final i = DeviceWire.restricted(
          result('complete_restricted_other_device'),
        );
        expect(i.reason, DeviceRestrictionReason.otherDeviceRegistered);
        expect(i.registeredDevice!.title, 'Acme Pixel 8');
        expect(i.registeredDevice!.registeredAt, isNotNull);
        expect(i.pendingRequest, isNull);

        final p = DeviceWire.restricted(
          result('complete_restricted_with_pending'),
        );
        expect(p.pendingRequest!.status, DeviceChangeStatus.pending);
        expect(p.pendingRequest!.id, isNotEmpty);
        expect(
          p.pendingRequest!.createdAt.millisecondsSinceEpoch,
          greaterThan(0),
        );
      },
    );

    test('restricted: enrollment code required / invalid / after revoke', () {
      expect(
        DeviceWire.restricted(
          result('complete_restricted_code_required'),
        ).reason,
        DeviceRestrictionReason.enrollmentCodeRequired,
      );
      expect(
        DeviceWire.restricted(
          result('complete_restricted_code_invalid'),
        ).reason,
        DeviceRestrictionReason.enrollmentCodeInvalid,
      );
      final revoked = DeviceWire.restricted(
        result('complete_restricted_after_revoke'),
      );
      expect(revoked.reason, DeviceRestrictionReason.enrollmentCodeRequired);
      expect(revoked.registeredDevice, isNull);
    });

    test('DEVICE_BINDING_INCONSISTENT error shape', () {
      final e = error('error_binding_inconsistent');
      expect(e['status'], 'FAILED_PRECONDITION');
      expect((e['details']! as Map)['reason'], 'DEVICE_BINDING_INCONSISTENT');
      expect(
        DeviceWire.restrictionReason('DEVICE_BINDING_INCONSISTENT'),
        DeviceRestrictionReason.bindingInconsistent,
      );
    });

    test('requestDeviceChange / cancel / status', () {
      final r = DeviceWire.request(result('request_change'))!;
      expect(r.status, DeviceChangeStatus.pending);
      expect(r.id, isNotEmpty);
      expect(r.createdAt.millisecondsSinceEpoch, greaterThan(0));

      expect(
        DeviceWire.request(result('cancel_change'))!.status,
        DeviceChangeStatus.cancelled,
      );
      expect(
        (error('error_already_pending')['details']! as Map)['reason'],
        'ALREADY_PENDING',
      );

      final expected = {
        'status_pending': DeviceChangeStatus.pending,
        'status_cancelled': DeviceChangeStatus.cancelled,
        'status_approved': DeviceChangeStatus.approved,
        'status_rejected': DeviceChangeStatus.rejected,
      };
      expected.forEach((n, s) {
        final v = DeviceWire.request(result(n)['request'])!;
        expect(v.status, s, reason: n);
        expect(v.createdAt.millisecondsSinceEpoch, greaterThan(0));
      });
      final rej = DeviceWire.request(result('status_rejected')['request'])!;
      expect(rej.decisionReason, 'Not verified');
      expect(rej.decidedAt, isNotNull);
    });
  });

  group('admin callables', () {
    test('adminGetEmployeeDevice states', () {
      expect(
        DeviceWire.employeeDevice(result('admin_get_not_enabled')).status,
        DeviceBindingStatus.notEnabled,
      );
      final un = DeviceWire.employeeDevice(result('admin_get_unenrolled'));
      expect(un.enforced, isTrue);
      expect(un.status, DeviceBindingStatus.unenrolled);
      expect(un.enrollmentOpenUntil, isNull);

      final open = DeviceWire.employeeDevice(
        result('admin_get_enrollment_open'),
      );
      expect(open.status, DeviceBindingStatus.unenrolled);
      expect(open.enrollmentOpenUntil, isNotNull);

      final active = DeviceWire.employeeDevice(result('admin_get_active'));
      expect(active.status, DeviceBindingStatus.active);
      expect(active.authVersion, 1);
      expect(active.device!.title, 'Acme Pixel 8');
      expect(active.device!.registeredAt, isNotNull);
      expect(active.device!.lastAuthenticatedAt, isNotNull);

      expect(
        DeviceWire.employeeDevice(
          result('admin_get_active_with_pending'),
        ).status,
        DeviceBindingStatus.active,
      );
      final revoked = DeviceWire.employeeDevice(result('admin_get_revoked'));
      expect(revoked.status, DeviceBindingStatus.revoked);
      expect(revoked.device, isNull);
      expect(
        DeviceWire.employeeDevice(result('admin_get_after_disable')).status,
        DeviceBindingStatus.notEnabled,
      );
    });

    test('enrollment code and expiry', () {
      for (final n in [
        'admin_open_enrollment',
        'admin_change_registered_device',
        'admin_change_registered_device_revoked_state',
      ]) {
        final i = DeviceWire.enrollmentIssue(result(n))!;
        expect(
          i.code,
          matches(RegExp(r'^[A-Z0-9]{4}-[A-Z0-9]{4}$')),
          reason: n,
        );
        expect(i.expiresAt, isNotNull, reason: n);
      }
      expect(DeviceWire.enrollmentIssue(const {'enrollmentCode': ''}), isNull);
      expect(DeviceWire.enrollmentIssue(result('admin_revoke')), isNull);
    });

    test('adminListPendingDeviceChanges', () {
      final list = DeviceWire.pending(result('admin_list_pending'));
      expect(list, hasLength(1));
      final c = list.single;
      expect(c.uid, isNotEmpty);
      expect(c.employeeName, 'Capture employee');
      expect(c.employeeId, startsWith('E-'));
      expect(c.request.status, DeviceChangeStatus.pending);
      expect(c.request.reason, 'Lost my phone');
      expect(c.request.requestedDevice!.title, 'Acme Galaxy S24');
      expect(c.request.createdAt.millisecondsSinceEpoch, greaterThan(0));
    });

    test('adminListDeviceHistory events', () {
      final h = DeviceWire.history(result('admin_history'));
      expect(h, isNotEmpty);
      expect(h.every((e) => e.at != null), isTrue);
      final types = h.map((e) => e.type).toSet();
      expect(
        types,
        containsAll(['registered', 'revoked', 'enrollment_opened']),
      );
      final revoked = h.firstWhere((e) => e.type == 'revoked');
      expect(revoked.reason, isNotNull);
      expect(revoked.byAdmin, 'Capture admin'); // the admin's fullName (byName)
      expect(
        DeviceWire.history({
          'events': [
            {'type': 'revoked', 'atMs': 1, 'byRole': 'admin', 'byName': null},
            {'type': 'revoked', 'atMs': 1, 'byRole': 'admin', 'byName': ''},
            {
              'type': 'registered',
              'atMs': 1,
              'byRole': 'employee',
              'byName': 'X',
            },
          ],
        }).map((e) => e.byAdmin),
        ['administrator', 'administrator', null],
      );
      expect(
        h.firstWhere((e) => e.type == 'registered').deviceTitle,
        startsWith('Acme '),
      );
    });

    test('simple acknowledgements keep their shapes', () {
      expect(result('admin_enable'), containsPair('enforced', true));
      expect(result('admin_disable'), containsPair('enforced', false));
      expect(result('admin_revoke'), containsPair('status', 'revoked'));
      expect(result('review_approve'), containsPair('status', 'approved'));
      expect(result('review_reject'), containsPair('status', 'rejected'));
    });
  });

  test('ingest rejection shapes (backend contract for the upload side)', () {
    final r =
        (result('ingest_rejected_device_not_authorized')['results']! as List)
                .single
            as Map;
    expect(r['outcome'], 'rejected');
    expect(r['code'], 'DEVICE_NOT_AUTHORIZED');
    final e = error('ingest_denied_password_session');
    expect(e['status'], 'PERMISSION_DENIED');
    expect((e['details']! as Map)['reason'], 'DEVICE_NOT_AUTHORIZED');
  });
}
