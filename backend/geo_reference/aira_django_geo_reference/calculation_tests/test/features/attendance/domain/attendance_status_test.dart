import 'package:flutter_test/flutter_test.dart';
import 'package:geo_attendance/features/attendance/domain/attendance_status.dart';
import 'package:geo_attendance/features/attendance/domain/daily_attendance.dart';
import 'package:geo_attendance/features/attendance/domain/day_view.dart';
import 'package:geo_attendance/features/geofencing/domain/geofence_models.dart';
import 'package:geo_attendance/features/monitoring/domain/monitoring_eligibility.dart';

import '../support/fakes.dart';

// 09:12 local (Asia/Kolkata) on 2026-12-02.
final in0912 = DateTime.utc(2026, 12, 2, 3, 42);
final out1740 = DateTime.utc(2026, 12, 2, 12, 10);
const tz = 'Asia/Kolkata';

AttendanceStatusView status({
  DailyAttendance? summary,
  bool loaded = true,
  bool today = true,
  Presence presence = Presence.unknown,
  int unsynced = 0,
  String? unavailable,
}) => buildAttendanceStatus(
  summary: summary,
  dataLoaded: loaded,
  isToday: today,
  timezone: tz,
  devicePresence: presence,
  localUnsynced: unsynced,
  monitoringUnavailableText: unavailable,
);

void main() {
  final serverIn = makeSummary(
    current: CurrentStatus.inside,
    firstCheckIn: in0912,
    checkIns: 1,
  );
  final serverOut = makeSummary(
    current: CurrentStatus.outside,
    firstCheckIn: in0912,
    lastCheckOut: out1740,
    checkIns: 1,
    checkOuts: 1,
  );

  group('server is the authority', () {
    test('inside with a confirmed check-in', () {
      final v = status(summary: serverIn);
      expect(v.kind, AttendanceStatusKind.checkedIn);
      expect(v.title, 'Checked in');
      expect(v.timeLabel, 'First check-in 09:12');
      expect(v.source, AttendanceStatusSource.server);
      expect(v.detectedOnPhone, isFalse);
      expect(v.pendingUpload, isFalse);
    });

    test('outside after a confirmed check-out', () {
      final v = status(summary: serverOut);
      expect(v.kind, AttendanceStatusKind.checkedOut);
      expect(v.timeLabel, 'Latest check-out 17:40');
    });

    test('inside without any confirmed check-in is NOT "Checked in"', () {
      final v = status(summary: makeSummary(current: CurrentStatus.inside));
      expect(v.kind, AttendanceStatusKind.unknown);
      expect(v.timeLabel, isNull);
    });

    test('outside with no check-in or check-out is no attendance', () {
      final v = status(summary: makeSummary(current: CurrentStatus.outside));
      expect(v.kind, AttendanceStatusKind.noAttendance);
      expect(v.timeLabel, isNull);
    });

    test('unknown server state stays unknown', () {
      final v = status(summary: makeSummary());
      expect(v.kind, AttendanceStatusKind.unknown);
      expect(v.title, 'Attendance status unknown');
    });

    test('a missing summary is "No attendance recorded", never an absence', () {
      final v = status();
      expect(v.kind, AttendanceStatusKind.noAttendance);
      expect(v.title, 'No attendance recorded');
      expect(v.detail, contains('not an absence'));
      expect(v.timeLabel, isNull);
    });

    test('data not loaded is unknown', () {
      final v = status(loaded: false);
      expect(v.kind, AttendanceStatusKind.unknown);
    });

    test('an incomplete calculation does not claim a state', () {
      final v = status(
        summary: makeSummary(
          current: CurrentStatus.inside,
          firstCheckIn: in0912,
          calc: CalculationStatus.incompleteContext,
        ),
      );
      expect(v.kind, AttendanceStatusKind.unknown);
    });

    test('a legacy summary is marked not verified', () {
      final v = status(
        summary: makeSummary(
          current: CurrentStatus.inside,
          firstCheckIn: in0912,
          version: null,
        ),
      );
      expect(v.kind, AttendanceStatusKind.checkedIn);
      expect(v.detail, contains('not verified'));
    });
  });

  group('this phone', () {
    test('detected inside, server has nothing: labelled and pending', () {
      final v = status(presence: Presence.inside, unsynced: 2);
      expect(v.kind, AttendanceStatusKind.checkedIn);
      expect(v.detectedOnPhone, isTrue);
      expect(v.pendingUpload, isTrue);
      expect(v.pendingCount, 2);
      expect(v.timeLabel, isNull, reason: 'no invented check-in time');
      expect(v.detail, contains('not confirmed'));
    });

    test('detected inside, server says outside, nothing pending', () {
      final v = status(summary: serverOut, presence: Presence.inside);
      expect(v.kind, AttendanceStatusKind.checkedIn);
      expect(v.detectedOnPhone, isTrue);
      expect(v.pendingUpload, isFalse);
      expect(v.detail, contains('server has not confirmed'));
    });

    test('detected outside while the server says inside', () {
      final v = status(
        summary: serverIn,
        presence: Presence.outside,
        unsynced: 1,
      );
      expect(v.kind, AttendanceStatusKind.checkedOut);
      expect(v.detectedOnPhone, isTrue);
      expect(v.pendingUpload, isTrue);
    });

    test('phone agrees with the server: server stays the source', () {
      final v = status(summary: serverIn, presence: Presence.inside);
      expect(v.source, AttendanceStatusSource.server);
      expect(v.detectedOnPhone, isFalse);
    });

    test('outside on the phone never invents a check-out', () {
      final v = status(presence: Presence.outside);
      expect(v.kind, AttendanceStatusKind.noAttendance);
      expect(v.detectedOnPhone, isFalse);
    });

    test(
      'unsynced records but unknown presence: server state + pending flag',
      () {
        final v = status(summary: serverIn, unsynced: 3);
        expect(v.kind, AttendanceStatusKind.checkedIn);
        expect(v.pendingUpload, isTrue);
        expect(v.detectedOnPhone, isFalse);
      },
    );
  });

  group('monitoring unavailable', () {
    test('with nothing known, says so', () {
      final v = status(unavailable: 'Location is turned off on this phone.');
      expect(v.kind, AttendanceStatusKind.monitoringUnavailable);
      expect(v.title, 'Monitoring unavailable');
      expect(v.detail, 'Location is turned off on this phone.');
    });

    test('does not hide a server-confirmed state', () {
      final v = status(summary: serverIn, unavailable: 'Location is off.');
      expect(v.kind, AttendanceStatusKind.checkedIn);
    });

    test('maps statuses to plain reasons', () {
      expect(monitoringUnavailableReason(MonitoringStatus.active), isNull);
      expect(monitoringUnavailableReason(MonitoringStatus.checking), isNull);
      expect(
        monitoringUnavailableReason(MonitoringStatus.offlineAuthorized),
        isNull,
      );
      for (final s in [
        MonitoringStatus.officeNotConfigured,
        MonitoringStatus.officeInactive,
        MonitoringStatus.locationPermissionRequired,
        MonitoringStatus.backgroundLocationRequired,
        MonitoringStatus.locationServicesDisabled,
        MonitoringStatus.stopped,
        MonitoringStatus.error,
      ]) {
        expect(monitoringUnavailableReason(s), isNotNull, reason: s.name);
      }
    });
  });

  group('past dates show server data only', () {
    test('phone presence, pending records and monitoring are ignored', () {
      final v = status(
        summary: serverOut,
        today: false,
        presence: Presence.inside,
        unsynced: 4,
        unavailable: 'Location is off.',
      );
      expect(v.kind, AttendanceStatusKind.checkedOut);
      expect(v.detectedOnPhone, isFalse);
      expect(v.pendingUpload, isFalse);
    });

    test('a past day without a summary is not monitoring unavailable', () {
      final v = status(today: false, unavailable: 'Location is off.');
      expect(v.kind, AttendanceStatusKind.noAttendance);
    });
  });

  group('indicators', () {
    SyncStatus sync({int pending = 0, int synced = 0, int rejected = 0}) =>
        SyncStatus(
          applicable: true,
          pending: pending,
          synced: synced,
          rejected: rejected,
          lastSyncedAt: synced > 0 ? DateTime.utc(2026, 12, 2, 6) : null,
        );

    Map<StatusIndicatorId, StatusIndicator> ind({
      bool today = true,
      MonitoringStatus? m = MonitoringStatus.active,
      Presence p = Presence.unknown,
      SyncStatus? s,
      SummaryKind? k = SummaryKind.calculated,
      bool loaded = true,
    }) => {
      for (final i in buildStatusIndicators(
        isToday: today,
        dataLoaded: loaded,
        summaryKind: k,
        monitoringStatus: m,
        devicePresence: p,
        sync: s,
        timezone: tz,
      ))
        i.id: i,
    };

    test('geofence: inside / outside / unknown', () {
      expect(
        ind(p: Presence.inside)[StatusIndicatorId.geofence]!.label,
        'Inside office geofence',
      );
      expect(
        ind(p: Presence.outside)[StatusIndicatorId.geofence]!.label,
        'Outside office geofence',
      );
      expect(
        ind()[StatusIndicatorId.geofence]!.label,
        'Location unknown or stale',
      );
    });

    test('presence is unknown when monitoring is not running', () {
      final i = ind(m: MonitoringStatus.stopped, p: Presence.inside);
      expect(i[StatusIndicatorId.geofence]!.label, 'Location unknown or stale');
      expect(i[StatusIndicatorId.monitoring]!.label, 'Monitoring inactive');
    });

    test('upload: pending vs synced vs unknown', () {
      expect(
        ind(s: sync(pending: 2))[StatusIndicatorId.upload]!.label,
        '2 pending upload',
      );
      expect(
        ind(s: sync(synced: 1))[StatusIndicatorId.upload]!.label,
        'Synced · 11:30',
      );
      expect(
        ind(s: sync(rejected: 1))[StatusIndicatorId.upload]!.tone,
        Tone.attention,
      );
      expect(ind()[StatusIndicatorId.upload]!.label, 'Upload status unknown');
    });

    test('summary states', () {
      expect(
        ind(k: SummaryKind.recalculating)[StatusIndicatorId.summary]!.label,
        'Summary processing',
      );
      expect(
        ind(k: SummaryKind.noSummary)[StatusIndicatorId.summary]!.label,
        'Summary unavailable',
      );
      expect(
        ind(loaded: false, k: null)[StatusIndicatorId.summary]!.label,
        'Summary unavailable',
      );
    });

    test('past day: only the summary indicator', () {
      expect(ind(today: false).keys, [StatusIndicatorId.summary]);
    });
  });
}
