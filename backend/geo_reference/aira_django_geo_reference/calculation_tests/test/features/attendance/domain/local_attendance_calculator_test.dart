import 'package:flutter_test/flutter_test.dart';
import 'package:geo_attendance/features/attendance/domain/attendance_event.dart';
import 'package:geo_attendance/features/attendance/domain/attendance_figures.dart';
import 'package:geo_attendance/features/attendance/domain/daily_attendance.dart';
import 'package:geo_attendance/features/attendance/domain/day_view.dart';
import 'package:geo_attendance/features/attendance/domain/local_attendance_calculator.dart';
import 'package:geo_attendance/features/geofencing/domain/geofence_models.dart';

import '../support/fakes.dart';

const tz = 'Asia/Kolkata';

/// Office-local wall clock on [day] December 2026 as a UTC instant.
DateTime lt(int day, int h, int m, [int s = 0]) => DateTime.utc(
  2026,
  12,
  day,
  h,
  m,
  s,
).subtract(const Duration(hours: 5, minutes: 30));

CalcEvent ci(String id, DateTime t, {EventGrade g = EventGrade.verified}) =>
    CalcEvent(id: id, isCheckIn: true, detectedAt: t, grade: g);
CalcEvent co(String id, DateTime t, {EventGrade g = EventGrade.verified}) =>
    CalcEvent(id: id, isCheckIn: false, detectedAt: t, grade: g);

LocalAttendance calc(
  List<CalcEvent> events, {
  int day = 8,
  required DateTime now,
  bool carried = false,
}) => calculateLocalAttendance(
  events: events,
  dateKey: '2026-12-${day.toString().padLeft(2, '0')}',
  timezone: tz,
  now: now,
  carriedInVerified: carried,
);

GeofenceEvent phone(
  String id,
  String type,
  DateTime t, {
  String cls = 'BOUNDARY_TRANSITION',
  String? state,
}) => GeofenceEvent(
  id: id,
  type: type,
  detectedAt: t,
  geofenceId: 'g',
  source: 'GEOFENCE_TRANSITION',
  classification: cls,
  deliveryState: state,
);

void main() {
  final eod = lt(8, 23, 0);

  group('screenshot fixtures', () {
    test(
      '9 Dec: first check-in 07:57, now 08:22 -> office 25m, outside 0m',
      () {
        final a = calc([ci('a', lt(9, 7, 57))], day: 9, now: lt(9, 8, 22));
        expect(a.officeSeconds, 25 * 60);
        expect(a.completedOutsideSeconds, 0);
        expect(a.status, LocalStatus.checkedIn);
        final t = tilesFromLocal(a, tz);
        expect(
          (t.firstCheckIn, t.officeTime, t.outsideTime),
          ('07:57 AM', '25m', '0m'),
        );
        expect(t.outsideNow, isNull);
      },
    );

    test(
      '9 Dec server-summary display: stored break 0 shows 0m (not 7h 57m)',
      () {
        final t = buildTodayTiles(
          makeSummary(
            date: '2026-12-09',
            current: CurrentStatus.inside,
            firstCheckIn: lt(9, 7, 57),
            openSince: lt(9, 7, 57),
            openElapsed: 1500,
            openBasis: PresenceBasis.verified,
            asOf: lt(9, 8, 22),
          ),
          tz,
          now: lt(9, 8, 22),
        );
        expect((t.officeTime, t.outsideTime), ('25m', '0m'));
      },
    );

    final minuteAligned = [
      ci('1', lt(8, 7, 52)),
      co('2', lt(8, 12, 50)),
      ci('3', lt(8, 13, 39)),
      co('4', lt(8, 17, 36)),
    ];

    test('8 Dec minute-aligned: office 8h 55m, outside 49m, window 9h44m', () {
      final a = calc(minuteAligned, now: eod);
      expect(a.completedOfficeSeconds, 4 * 3600 + 58 * 60 + 3 * 3600 + 57 * 60);
      expect(a.completedOutsideSeconds, 49 * 60);
      expect(a.latestCheckOut, lt(8, 17, 36));
      expect(
        a.latestCheckOut!.difference(a.firstCheckIn!).inSeconds,
        9 * 3600 + 44 * 60,
      );
      final t = tilesFromLocal(a, tz);
      expect(
        (t.firstCheckIn, t.latestCheckOut, t.officeTime, t.outsideTime),
        ('07:52 AM', '05:36 PM', '8h 55m', '49m'),
      );
      // The 5h 24m after the last check-out is ongoing outside, never completed.
      expect(t.outsideNow, 'Outside now 5h 24m since 05:36 PM');
    });

    test(
      '8 Dec real timestamps: nearest-minute rule (one rule for every screen)',
      () {
        final a = calc([
          ci('1', lt(8, 7, 52, 11)),
          co('2', lt(8, 12, 50, 43)),
          ci('3', lt(8, 13, 39, 42)),
          co('4', lt(8, 17, 36, 12)),
        ], now: eod);
        // 4:58:32 + 3:56:30. (The brief quoted 32101 s; the exact sum of those intervals is 32102 s.)
        expect(a.completedOfficeSeconds, 17912 + 14190);
        expect(a.completedOutsideSeconds, 2939);
        expect(formatDurationHm(a.completedOfficeSeconds), '8h 55m');
        // 2939 s = 48m59s -> 49m, matching 12:50 to 13:39 as the timeline shows it.
        expect(formatDurationHm(a.completedOutsideSeconds), '49m');
      },
    );

    test(
      '8 Dec server-summary display (corrected summary) and parity with the local tiles',
      () {
        final s = makeSummary(
          date: '2026-12-08',
          presence: 32100,
          breaks: 2940,
          checkIns: 2,
          checkOuts: 2,
          current: CurrentStatus.outside,
          firstCheckIn: lt(8, 7, 52),
          lastCheckOut: lt(8, 17, 36),
          dayClosed: true,
          summaryStatus: SummaryStatus.completedObserved,
          asOf: lt(9, 1, 0),
        );
        final server = buildTodayTiles(s, tz);
        final local = tilesFromLocal(
          calc(minuteAligned2, now: lt(9, 1, 0)),
          tz,
        );
        expect(
          (
            server.firstCheckIn,
            server.latestCheckOut,
            server.officeTime,
            server.outsideTime,
          ),
          (
            local.firstCheckIn,
            local.latestCheckOut,
            local.officeTime,
            local.outsideTime,
          ),
        );
        final f = AttendanceFigures.from(s, tz);
        expect((f.officeTime, f.outsideTime), ('8h 55m', '49m'));
      },
    );
  });

  group('rules', () {
    test('single completed visit: outside 0', () {
      final a = calc([ci('a', lt(8, 9, 0)), co('b', lt(8, 17, 0))], now: eod);
      expect(
        (a.completedOfficeSeconds, a.completedOutsideSeconds),
        (8 * 3600, 0),
      );
      expect(a.status, LocalStatus.checkedOut);
    });

    test('multiple visits: only gaps between visits', () {
      final a = calc([
        ci('a', lt(8, 9, 0)),
        co('b', lt(8, 10, 0)),
        ci('c', lt(8, 10, 30)),
        co('d', lt(8, 12, 0)),
        ci('e', lt(8, 13, 0)),
        co('f', lt(8, 14, 0)),
      ], now: eod);
      expect(a.completedOfficeSeconds, 3600 + 5400 + 3600);
      expect(a.completedOutsideSeconds, 1800 + 3600);
    });

    test('first check-in late in the day: nothing before it is outside', () {
      final a = calc([ci('a', lt(8, 15, 0))], now: lt(8, 15, 20));
      expect(a.completedOutsideSeconds, 0);
      expect(a.officeSeconds, 1200);
    });

    test('no attendance: no outside time, tiles empty', () {
      final a = calc([], now: lt(8, 15, 0));
      expect(a.hasAttendance, isFalse);
      expect(a.status, LocalStatus.notRecorded);
      final t = tilesFromLocal(a, tz);
      expect((t.firstCheckIn, t.officeTime, t.outsideTime), (null, null, null));
    });

    test('ongoing inside: provisional elapsed, stops at check-out', () {
      final a = calc([ci('a', lt(8, 9, 0))], now: lt(8, 9, 30, 59));
      expect(a.officeSeconds, 1859);
      expect(a.live, isTrue);
      final b = calc([
        ci('a', lt(8, 9, 0)),
        co('b', lt(8, 9, 30)),
      ], now: lt(8, 11, 0));
      expect(b.officeSeconds, 1800, reason: 'frozen at check-out');
    });

    test('ongoing outside is separate and never in completed outside', () {
      final a = calc([
        ci('a', lt(8, 9, 0)),
        co('b', lt(8, 10, 0)),
        ci('c', lt(8, 10, 20)),
        co('d', lt(8, 12, 0)),
      ], now: lt(8, 14, 0));
      expect(a.completedOutsideSeconds, 1200);
      expect(a.openOutsideSince, lt(8, 12, 0));
      expect(a.openOutsideElapsedSeconds, 7200);
    });

    test('final checkout followed by hours outside: not a completed break', () {
      final a = calc([
        ci('a', lt(8, 8, 0)),
        co('b', lt(8, 9, 0)),
      ], now: lt(8, 22, 0));
      expect(a.completedOutsideSeconds, 0);
      expect(a.openOutsideElapsedSeconds, 13 * 3600);
    });

    test(
      'initial observed presence stays observed, never verified or first check-in',
      () {
        final a = calc([
          ci('a', lt(8, 9, 0), g: EventGrade.observed),
        ], now: lt(8, 9, 10));
        expect(a.firstCheckIn, isNull);
        expect(a.firstObserved, lt(8, 9, 0));
        expect(a.officeSeconds, 0);
        expect(a.observedTotalSeconds, 600);
        expect(a.status, LocalStatus.observedInside);
        final t = tilesFromLocal(a, tz);
        expect((t.firstCheckIn, t.firstCheckInObserved), ('09:00 AM', true));
        expect(
          (t.officeTime, t.officeObserved, t.outsideTime),
          ('10m observed', true, null),
        );
      },
    );

    test(
      'observed session closed by a boundary check-out stays observed; no gap counted',
      () {
        final a = calc([
          ci('a', lt(8, 9, 0), g: EventGrade.observed),
          co('b', lt(8, 10, 0)),
          ci('c', lt(8, 11, 0)),
          co('d', lt(8, 12, 0)),
        ], now: eod);
        expect((a.completedOfficeSeconds, a.observedSeconds), (3600, 3600));
        expect(a.completedOutsideSeconds, 0);
      },
    );

    test('flagged events are excluded from verified totals', () {
      final a = calc([
        ci('a', lt(8, 9, 0), g: EventGrade.unverified),
        co('b', lt(8, 10, 0)),
      ], now: eod);
      expect(
        (a.officeSeconds, a.observedSeconds, a.firstCheckIn),
        (0, 0, null),
      );
    });

    test('repeated check-in keeps the later entry and never bridges', () {
      final a = calc([
        ci('a', lt(8, 9, 0)),
        ci('b', lt(8, 11, 0)),
        co('c', lt(8, 12, 0)),
      ], now: eod);
      expect(a.completedOfficeSeconds, 3600);
      expect(a.firstCheckIn, lt(8, 9, 0));
    });

    test('orphan check-out is ignored (no negative, no outside)', () {
      final a = calc([
        co('a', lt(8, 8, 0)),
        ci('b', lt(8, 9, 0)),
        co('c', lt(8, 10, 0)),
      ], now: eod);
      expect((a.completedOfficeSeconds, a.completedOutsideSeconds), (3600, 0));
    });

    test(
      'out-of-order and duplicate-id events: sorted by time, merged by id',
      () {
        final a = calc([
          co('b', lt(8, 10, 0)),
          ci('a', lt(8, 9, 0)),
          ci('a', lt(8, 9, 0)),
          co('b', lt(8, 10, 0)),
          ci('c', lt(8, 11, 0)),
          co('d', lt(8, 12, 0)),
        ], now: eod);
        expect(a.completedOfficeSeconds, 7200);
        expect(a.completedOutsideSeconds, 3600);
      },
    );

    test(
      'midnight: only the day window counts; carried-over presence starts at 00:00',
      () {
        final a = calc(
          [
            ci('prev', lt(7, 22, 0)),
            co('b', lt(8, 6, 0)),
            ci('c', lt(8, 7, 0)),
            co('d', lt(8, 8, 0)),
          ],
          now: eod,
          carried: true,
        );
        expect(a.completedOfficeSeconds, 6 * 3600 + 3600);
        expect(a.completedOutsideSeconds, 3600);
        expect(
          a.firstCheckIn,
          lt(8, 7, 0),
          reason: 'a carried presence is not a check-in',
        );
        final without = calc([
          ci('prev', lt(7, 22, 0)),
          co('b', lt(8, 6, 0)),
        ], now: eod);
        expect(
          without.completedOfficeSeconds,
          0,
          reason: 'orphan without carry-over',
        );
      },
    );

    test('carried open session ticks from 00:00', () {
      final a = calc([], now: lt(8, 1, 0), carried: true);
      expect(a.officeSeconds, 3600);
      expect(a.status, LocalStatus.checkedIn);
    });

    test('historical date: open session is not counted and nothing ticks', () {
      final a = calc([ci('a', lt(8, 9, 0))], now: lt(10, 9, 0));
      expect((a.live, a.officeSeconds, a.openOutsideSince), (false, 0, null));
      expect(tilesFromLocal(a, tz).live, isFalse);
    });
  });

  group('resolveTodayTiles (server + phone)', () {
    final now = lt(8, 12, 0);
    TodayTiles resolve({
      DailyAttendance? summary,
      List<AttendanceEvent> server = const [],
      List<GeofenceEvent> phones = const [],
      DateTime? at,
      bool truncated = false,
    }) => resolveTodayTiles(
      summary: summary,
      serverEvents: server,
      phoneEvents: phones,
      dateKey: '2026-12-08',
      timezone: tz,
      now: at ?? now,
      serverTruncated: truncated,
    );

    DailyAttendance serverSummary({DateTime? asOf}) => makeSummary(
      date: '2026-12-08',
      current: CurrentStatus.inside,
      firstCheckIn: lt(8, 9, 0),
      openSince: lt(8, 9, 0),
      openElapsed: 0,
      openBasis: PresenceBasis.verified,
      checkIns: 1,
      asOf: asOf ?? lt(8, 9, 1),
    );

    test(
      'a phone-only check-in shows at once, provisional, with no server summary',
      () {
        final t = resolve(phones: [phone('p1', 'CHECK_IN', lt(8, 11, 0))]);
        expect(
          (t.firstCheckIn, t.officeTime, t.outsideTime),
          ('11:00 AM', '1h 00m', '0m'),
        );
        expect((t.provisional, t.fromLocal, t.live), (true, true, true));
      },
    );

    test(
      'a pushed check-out updates the latest check-out and freezes office time',
      () {
        final server = [makeEvent('s1', lt(8, 9, 0))];
        final t = resolve(
          summary: serverSummary(),
          server: server,
          phones: [phone('p2', 'CHECK_OUT', lt(8, 10, 0))],
        );
        expect((t.latestCheckOut, t.officeTime), ('10:00 AM', '1h 00m'));
        expect(t.outsideTime, '0m');
        expect(t.outsideNow, 'Outside now 2h 00m since 10:00 AM');
      },
    );

    test(
      'server lists every event and the summary is current: the server summary is authoritative',
      () {
        final server = [makeEvent('s1', lt(8, 9, 0))];
        final t = resolve(
          summary: serverSummary(),
          server: server,
          phones: [phone('s1', 'CHECK_IN', lt(8, 9, 0))],
        );
        expect(t.fromLocal, isFalse);
        expect(t.firstCheckIn, '09:00 AM');
      },
    );

    test('no double counting when the server lists a phone event id', () {
      final s1 = makeEvent('s1', lt(8, 9, 0));
      final s2 = makeEvent(
        's2',
        lt(8, 10, 0),
        type: AttendanceEventType.checkOut,
      );
      final t = resolve(
        summary: serverSummary(),
        server: [s1, s2],
        phones: [
          phone('s1', 'CHECK_IN', lt(8, 9, 0)),
          phone('s2', 'CHECK_OUT', lt(8, 10, 0)),
        ],
      );
      // s2 was received after the summary was calculated: local calc over the merged ids, once each.
      expect(t.fromLocal, isTrue);
      expect(t.officeTime, '1h 00m');
    });

    test('a stale server snapshot never overwrites newer local state', () {
      final stale = makeSummary(
        date: '2026-12-08',
        current: CurrentStatus.outside,
        firstCheckIn: lt(8, 9, 0),
        lastCheckOut: lt(8, 9, 30),
        presence: 1800,
        breaks: 99999,
        asOf: lt(8, 9, 31),
      );
      final t = resolve(
        summary: stale,
        server: [
          makeEvent('s1', lt(8, 9, 0)),
          makeEvent('s2', lt(8, 9, 30), type: AttendanceEventType.checkOut),
        ],
        phones: [phone('p3', 'CHECK_IN', lt(8, 10, 0))],
      );
      expect(t.latestCheckOut, '09:30 AM');
      expect(
        t.officeTime,
        '2h 30m',
        reason: '30m done + open session since 10:00',
      );
      expect(t.outsideTime, '30m');
      expect(t.fromLocal, isTrue);
    });

    test(
      'a rejected phone event is removed by the caller and the summary takes over again',
      () {
        final t = resolve(
          summary: serverSummary(),
          server: [makeEvent('s1', lt(8, 9, 0))],
        );
        expect(t.fromLocal, isFalse);
      },
    );

    test('truncated server events are not recomputed from', () {
      final t = resolve(
        summary: serverSummary(asOf: lt(8, 9, 1)),
        server: [makeEvent('s1', lt(8, 9, 0), receivedAt: lt(8, 9, 30))],
        truncated: true,
      );
      expect(t.fromLocal, isFalse);
    });

    test('presence carried over midnight comes from the server summary', () {
      final t = resolve(
        summary: makeSummary(
          date: '2026-12-08',
          current: CurrentStatus.inside,
          carriedOver: 100,
          openSince: lt(7, 22, 0),
          openBasis: PresenceBasis.verified,
          asOf: lt(8, 0, 30),
        ),
        phones: [phone('p', 'CHECK_OUT', lt(8, 6, 0))],
      );
      expect(t.officeTime, '6h 00m');
      expect(t.firstCheckIn, isNull);
    });

    test('unknown phone classification is never guessed', () {
      final t = resolve(
        phones: [phone('p', 'CHECK_IN', lt(8, 9, 0), cls: 'INJECTED_TEST')],
      );
      expect(t.firstCheckIn, isNull);
    });
  });

  group('consistency (employee / history / admin)', () {
    test('the same summary reads the same on every surface', () {
      for (final (presence, breaks) in [
        (32100, 2940),
        (0, 0),
        (3600, 59),
        (59, 0),
      ]) {
        final s = makeSummary(
          date: '2026-12-08',
          presence: presence,
          breaks: breaks,
          current: CurrentStatus.outside,
          firstCheckIn: lt(8, 9, 0),
          lastCheckOut: lt(8, 10, 0),
          dayClosed: true,
          summaryStatus: SummaryStatus.completedObserved,
        );
        final tiles = buildTodayTiles(s, tz);
        final f = AttendanceFigures.from(s, tz);
        expect(
          (tiles.officeTime, tiles.outsideTime),
          (f.officeTime, f.outsideTime),
        );
        expect(f.outsideTime, formatDurationHm(breaks));
      }
    });
  });
}

final minuteAligned2 = [
  CalcEvent(
    id: '1',
    isCheckIn: true,
    detectedAt: lt(8, 7, 52),
    grade: EventGrade.verified,
  ),
  CalcEvent(
    id: '2',
    isCheckIn: false,
    detectedAt: lt(8, 12, 50),
    grade: EventGrade.verified,
  ),
  CalcEvent(
    id: '3',
    isCheckIn: true,
    detectedAt: lt(8, 13, 39),
    grade: EventGrade.verified,
  ),
  CalcEvent(
    id: '4',
    isCheckIn: false,
    detectedAt: lt(8, 17, 36),
    grade: EventGrade.verified,
  ),
];
