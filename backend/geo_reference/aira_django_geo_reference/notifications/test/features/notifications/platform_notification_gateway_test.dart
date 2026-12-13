import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:geo_attendance/features/notifications/data/platform_notification_gateway.dart';
import 'package:geo_attendance/features/notifications/domain/notification_gateway.dart';
import 'package:permission_handler/permission_handler.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  const channel = MethodChannel('geo_attendance/notifications');
  late List<String> calls;
  late bool requestedFlag; // fake native persisted flag
  Object? Function(MethodCall) handler = (_) => null;

  setUp(() {
    calls = [];
    requestedFlag = false;
    handler = (c) {
      switch (c.method) {
        case 'wasPermissionRequested':
          return requestedFlag;
        case 'markPermissionRequested':
          requestedFlag = true;
          return null;
        default:
          return {'appEnabled': true, 'channelEnabled': true};
      }
    };
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(channel, (c) async {
          calls.add(c.method);
          return handler(c);
        });
  });

  PlatformNotificationGateway gw(
    PermissionStatus read, {
    PermissionStatus? requested,
    void Function()? onRequest,
  }) => PlatformNotificationGateway(
    readPermission: () async => read,
    requestPermission: () async {
      onRequest?.call();
      return requested ?? read;
    },
  );

  test('maps granted + native flags', () async {
    final s = await gw(PermissionStatus.granted).status();
    expect(s.permission, NotificationPermissionState.granted);
    expect(s.canNotify, isTrue);
  });

  test('channel disabled and app disabled are reported', () async {
    handler = (_) => {'appEnabled': false, 'channelEnabled': false};
    final s = await gw(PermissionStatus.granted).status();
    expect(s.appEnabled, isFalse);
    expect(s.channelEnabled, isFalse);
    expect(s.canNotify, isFalse);
  });

  test('permanently denied maps and request does not prompt', () async {
    var prompted = false;
    final s = await gw(
      PermissionStatus.permanentlyDenied,
      onRequest: () => prompted = true,
    ).request();
    expect(s.permission, NotificationPermissionState.permanentlyDenied);
    expect(prompted, isFalse);
  });

  test('denied request prompts once and returns the new state', () async {
    var prompts = 0;
    final s = await gw(
      PermissionStatus.denied,
      requested: PermissionStatus.granted,
      onRequest: () => prompts++,
    ).request();
    expect(prompts, 1);
    expect(s.permission, NotificationPermissionState.granted);
  });

  test(
    'request marks the persisted flag before prompting, and only when it prompts',
    () async {
      bool? flagAtPrompt;
      await gw(
        PermissionStatus.denied,
        requested: PermissionStatus.denied,
        onRequest: () => flagAtPrompt = requestedFlag,
      ).request();
      expect(flagAtPrompt, isTrue);
      expect(
        await gw(PermissionStatus.denied).wasPermissionRequested(),
        isTrue,
      );
      requestedFlag = false;
      await gw(PermissionStatus.granted).request();
      expect(requestedFlag, isFalse);
      await gw(PermissionStatus.permanentlyDenied).request();
      expect(requestedFlag, isFalse);
    },
  );

  test(
    'flag read/mark go through the channel; failures count as already requested and never throw',
    () async {
      final g = gw(PermissionStatus.denied);
      expect(await g.wasPermissionRequested(), isFalse);
      await g.markPermissionRequested();
      expect(await g.wasPermissionRequested(), isTrue);
      handler = (_) => throw PlatformException(code: 'x');
      expect(await g.wasPermissionRequested(), isTrue);
      await g.markPermissionRequested();
    },
  );

  test('restricted maps to notRequired', () async {
    expect(
      (await gw(PermissionStatus.restricted).status()).permission,
      NotificationPermissionState.notRequired,
    );
  });

  test('native failure is reported as not enabled, never throws', () async {
    handler = (_) => throw PlatformException(code: 'x');
    final s = await gw(PermissionStatus.granted).status();
    expect(s.canNotify, isFalse);
  });

  test('openSettings calls native and swallows failures', () async {
    await gw(PermissionStatus.granted).openSettings();
    expect(calls, contains('openSettings'));
    handler = (_) => throw PlatformException(code: 'x');
    await gw(PermissionStatus.granted).openSettings();
  });
}
