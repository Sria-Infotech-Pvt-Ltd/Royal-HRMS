import 'dart:convert';
import 'dart:io';

import 'package:cloud_firestore/cloud_firestore.dart' show Timestamp;
import 'package:flutter_test/flutter_test.dart';
import 'package:geo_attendance/features/attendance/data/attendance_correction_data_sources.dart';
import 'package:geo_attendance/features/attendance/data/attendance_correction_repository_impl.dart';
import 'package:geo_attendance/features/attendance/data/attendance_remote_data_source.dart'
    show RawRead;
import 'package:geo_attendance/features/attendance/data/correction_wire.dart';
import 'package:geo_attendance/features/attendance/data/daily_attendance_mapper.dart';
import 'package:geo_attendance/features/attendance/domain/attendance_correction.dart';
import 'package:geo_attendance/core/result/result.dart';
import 'package:geo_attendance/features/attendance/domain/day_view.dart';
import 'package:geo_attendance/features/attendance/presentation/cubit/attendance_correction_cubit.dart';

/// Parses REAL callable responses and Firestore documents captured from the isolated emulators by
/// functions/scripts/capture_correction_wire.js (demo data only). Firestore Timestamps were captured as
/// {"$timestamp": {seconds, nanoseconds}} and are turned back into [Timestamp]s here, as the SDK would deliver them.
Object? _revive(Object? v) {
  if (v is Map) {
    if (v.length == 1 && v['\$timestamp'] is Map) {
      final t = v['\$timestamp'] as Map;
      return Timestamp(t['seconds'] as int, t['nanoseconds'] as int);
    }
    return {for (final e in v.entries) '${e.key}': _revive(e.value)};
  }
  if (v is List) return [for (final e in v) _revive(e)];
  return v;
}

Object? load(String name) => _revive(
  jsonDecode(
    File(
      'test/features/attendance/fixtures/correction_wire/$name.json',
    ).readAsStringSync(),
  ),
);

Map<String, Object?> obj(String name) =>
    Map<String, Object?>.from(load(name)! as Map);

Map<String, Object?> sub(Map<String, Object?> m, String k) =>
    Map<String, Object?>.from(m[k]! as Map);

DateTime ms(int v) => DateTime.fromMillisecondsSinceEpoch(v, isUtc: true);

class _Callable implements CorrectionCallableDataSource {
  final calls = <(String, Map<String, Object?>)>[];
  @override
  Future<Map<String, Object?>> call(
    String name,
    Map<String, Object?> payload,
  ) async {
    calls.add((name, payload));
    return const {'correctionId': 'x', 'affectedDates': <String>[]};
  }
}

class _Reader implements CorrectionRemoteDataSource {
  @override
  Future<RawRead<List<({String id, Map<String, Object?> data})>>>
  queryCorrections({
    required String employeeUid,
    required String date,
    required int limit,
  }) async => RawRead(const [], fromCache: false);
}

void main() {
  final meta = obj('meta');
  final uid = meta['employeeUid']! as String;
  final date = meta['date']! as String;

  group('preview responses', () {
    for (final action in [
      'ADD_EVENT',
      'CORRECT_TIME',
      'EXCLUDE_EVENT',
      'ACKNOWLEDGE',
      'REVERSE',
    ]) {
      test('$action parses with a basis revision, views and timelines', () {
        final fx = obj('preview_$action');
        final raw = sub(fx, 'response');
        final p = CorrectionWire.preview(raw);
        expect(p.basisRevision, raw['basisRevision']);
        expect(p.basisRevision, matches(RegExp(r'^[0-9a-f]{32}$')));
        expect(p.affectedDates, raw['affectedDates']);
        final dates = raw['affectedDates']! as List;
        expect(p.original.keys, dates);
        expect(p.proposed.keys, dates);
        expect(p.originalTimeline, isNotEmpty);
        expect(p.proposedTimeline, isNotEmpty);
        expect(p.remainingReviewReasons.keys, dates);
        // Every raw timeline entry survived (none silently dropped by the parser).
        expect(
          p.originalTimeline.length,
          (raw['originalTimeline']! as List).length,
        );
        expect(
          p.proposedTimeline.length,
          (raw['proposedTimeline']! as List).length,
        );
      });
    }

    test('(a) timelines are FLAT lists of items and parse into items', () {
      final raw = sub(obj('preview_CORRECT_TIME'), 'response');
      expect(raw['originalTimeline'], isA<List>());
      expect(raw['proposedTimeline'], isA<List>());
      final p = CorrectionWire.preview(raw);
      final corrected = p.proposedTimeline.firstWhere(
        (i) => i.id == 'evt-out-1200',
      );
      expect(corrected.isCheckIn, isFalse);
      expect(corrected.state, TimelineState.timeCorrected);
      expect(corrected.grade, TimelineGrade.admin);
      expect(corrected.origin, TimelineOrigin.automatic);
      expect(corrected.at, ms(1796452200000));
      expect(corrected.effectiveAt, ms(1796454000000));
      final added = p.proposedTimeline.firstWhere(
        (i) => i.origin == TimelineOrigin.adminAdded,
      );
      expect(added.id, startsWith('corr:'));
      expect(added.grade, TimelineGrade.admin);
      expect(added.isCheckIn, isFalse);
      final first = p.originalTimeline.first;
      expect(first.id, 'evt-in-0900');
      expect(first.isCheckIn, isTrue);
      expect(first.grade, TimelineGrade.unverified);
      expect(first.state, TimelineState.effective);
      expect(first.effectiveAt, isNull);
    });

    test('ADD_EVENT preview: admin-added item id is "corr:preview"', () {
      final p = CorrectionWire.preview(
        sub(obj('preview_ADD_EVENT'), 'response'),
      );
      final added = p.proposedTimeline.last;
      expect(added.id, 'corr:preview');
      expect(added.origin, TimelineOrigin.adminAdded);
      expect(added.state, TimelineState.effective);
      expect(added.at, ms(1796470200000));
      expect(p.affectedDates.length, 5, reason: 'open interval carries on');
      expect(p.warnings.map((w) => w.code), ['MULTIPLE_DATES']);
      expect(p.original[date]!.adminCorrectedPresenceSeconds, 0);
      final v = p.proposed[date]!;
      expect(v.adminCorrectedPresenceSeconds, 14400);
      expect(v.unverifiedPresenceSeconds, 10800);
      expect(v.confirmedBreakSeconds, 3600);
      expect(v.reviewState, ReviewState.open);
      expect(v.status, 'REVIEW_REQUIRED');
      expect(v.reviewRequired, isTrue);
      expect(v.reviewReasons, ['FLAGGED_EVENTS', 'UNVERIFIED_PRESENCE']);
      expect(v.firstCheckIn, ms(1796455800000));
      expect(v.latestCheckOut, ms(1796452200000));
      expect(p.proposed['2026-12-06']!.reviewState, ReviewState.resolved);
      expect(p.original['2026-12-06']!.reviewState, ReviewState.none);
    });

    test('CORRECT_TIME / EXCLUDE / ACKNOWLEDGE / REVERSE key fields', () {
      final ct = CorrectionWire.preview(
        sub(obj('preview_CORRECT_TIME'), 'response'),
      );
      expect(ct.proposed[date]!.adminCorrectedPresenceSeconds, 27000);
      expect(ct.proposed[date]!.adminCorrectedBreakSeconds, 1800);
      expect(ct.proposed[date]!.latestCheckOut, isNull);
      expect(ct.remainingReviewReasons[date], ['FLAGGED_EVENTS']);

      final ex = CorrectionWire.preview(
        sub(obj('preview_EXCLUDE_EVENT'), 'response'),
      );
      expect(
        ex.proposedTimeline.firstWhere((i) => i.id == 'evt-in-0900').state,
        TimelineState.excluded,
      );
      expect(ex.proposed[date]!.reviewState, ReviewState.resolved);
      expect(ex.proposed[date]!.reviewRequired, isFalse);
      expect(ex.remainingReviewReasons[date], isEmpty);

      final ack = CorrectionWire.preview(
        sub(obj('preview_ACKNOWLEDGE'), 'response'),
      );
      expect(ack.proposed[date]!.reviewState, ReviewState.acknowledged);
      expect(ack.proposed[date]!.reviewRequired, isTrue);
      expect(ack.proposedTimeline.length, ack.originalTimeline.length);

      final rv = CorrectionWire.preview(
        sub(obj('preview_REVERSE'), 'response'),
      );
      expect(rv.proposed[date]!.adminCorrectedPresenceSeconds, 0);
      expect(
        rv.proposedTimeline.any((i) => i.origin == TimelineOrigin.adminAdded),
        isFalse,
      );
      expect(
        rv.originalTimeline.any((i) => i.origin == TimelineOrigin.adminAdded),
        isTrue,
      );
    });
  });

  group('apply-style results', () {
    for (final action in [
      'ADD_EVENT',
      'CORRECT_TIME',
      'EXCLUDE_EVENT',
      'ACKNOWLEDGE',
      'REVERSE',
    ]) {
      test('$action result', () {
        final raw = sub(obj('apply_$action'), 'response');
        final r = CorrectionWire.result(raw);
        expect(r.correctionId, raw['correctionId']);
        expect(r.alreadyApplied, isFalse);
        expect(r.affectedDates, raw['affectedDates']);
        expect(r.summaries.keys, r.affectedDates);
      });
    }

    test('values of the ACKNOWLEDGE and ADD_EVENT summaries', () {
      final ack = CorrectionWire.result(
        sub(obj('apply_ACKNOWLEDGE'), 'response'),
      );
      expect(ack.summaries[date]!.reviewState, ReviewState.acknowledged);
      expect(ack.summaries[date]!.adminCorrectedPresenceSeconds, 27000);
      final add = CorrectionWire.result(
        sub(obj('apply_ADD_EVENT'), 'response'),
      );
      expect(add.affectedDates.length, 5);
      expect(add.summaries[date]!.adminCorrectedPresenceSeconds, 14400);
    });
  });

  group('(c) attendance_corrections records', () {
    final records = (load('correction_records')! as List)
        .map((e) => Map<String, Object?>.from(e! as Map))
        .toList();

    test('timestamps are Firestore Timestamps, not milliseconds', () {
      for (final r in records) {
        final d = sub(r, 'data');
        expect(d['createdAt'], isA<Timestamp>());
        if (d.containsKey('effectiveAt')) {
          expect(d['effectiveAt'], isA<Timestamp>());
        }
        if (d['original'] is Map) {
          expect((d['original']! as Map)['detectedAt'], isA<Timestamp>());
        }
      }
    });

    test('every action parses', () {
      final parsed = {
        for (final r in records)
          CorrectionWire.record(r['id']! as String, sub(r, 'data')).action:
              CorrectionWire.record(r['id']! as String, sub(r, 'data')),
      };
      expect(parsed.keys.toSet(), CorrectionAction.values.toSet());

      final add = parsed[CorrectionAction.addEvent]!;
      expect(add.eventType, 'CHECK_OUT');
      expect(add.effectiveAt, ms(1796470200000));
      expect(add.primaryDate, date);
      expect(add.dateKeys.length, 5);
      expect(add.adminName, isNotEmpty);
      expect(add.createdAt, isNotNull);
      expect(add.addedEventId, 'corr:${add.id}');

      final ct = parsed[CorrectionAction.correctTime]!;
      expect(ct.targetEventId, 'evt-out-1200');
      expect(ct.effectiveAt, ms(1796454000000));
      expect(ct.originalType, 'CHECK_OUT');
      expect(ct.originalDetectedAt, ms(1796452200000));
      expect(ct.originalGrade, 'VERIFIED');

      final ex = parsed[CorrectionAction.excludeEvent]!;
      expect(ex.targetEventId, 'evt-in-0900');
      expect(ex.effectiveAt, isNull);
      expect(ex.originalType, 'CHECK_IN');
      expect(ex.originalDetectedAt, ms(1796441400000));
      expect(ex.reason, 'Duplicate flagged scan');

      final ack = parsed[CorrectionAction.acknowledge]!;
      expect(ack.targetEventId, isNull);
      expect(ack.reason, 'Accepted after talking to the employee');

      final rev = parsed[CorrectionAction.reverse]!;
      expect(rev.targetCorrectionId, add.id);
      expect(
        rev.dateKeys,
        add.dateKeys,
        reason: 'REVERSE carries target dateKeys',
      );
    });

    test('the repository loads all records through the data source', () async {
      final reader = _FakeRecords([
        for (final r in records) (id: r['id']! as String, data: sub(r, 'data')),
      ]);
      final repo = AttendanceCorrectionRepositoryImpl(
        callable: _Callable(),
        reader: reader,
      );
      final out = await repo.loadCorrections(employeeUid: uid, date: date);
      expect(out.valueOrNull!.length, records.length);
    });
  });

  group('daily_attendance after corrections', () {
    test('legacy-shaped document before any correction still parses', () {
      final fx = obj('daily_before');
      final d = dailyAttendanceFromMap(fx['id']! as String, sub(fx, 'data'));
      expect(d.correctionModel, isNull);
      expect(d.corrections, isEmpty);
      expect(d.reviewState, anyOf(isNull, ReviewState.open, ReviewState.none));
    });

    test('(b) employee-safe corrections[] keys and values', () {
      final fx = obj('daily_after_CORRECT_TIME');
      final data = sub(fx, 'data');
      final raw = (data['corrections']! as List).cast<Map>();
      for (final e in raw) {
        expect(e.keys.toSet(), {
          'id',
          'action',
          'effectiveAtMs',
          'originalAtMs',
          'reason',
          'createdAtMs',
          'reversed',
        });
        expect(e['createdAtMs'], isA<int>());
      }
      final d = dailyAttendanceFromMap(fx['id']! as String, data);
      expect(d.correctionModel, 1);
      expect(d.correctionRevision, 2);
      expect(d.reviewState, ReviewState.open);
      expect(d.reviewEvidenceDigest, isNotEmpty);
      expect(d.adminCorrectedPresenceSeconds, 27000);
      expect(d.adminCorrectedBreakSeconds, 1800);
      expect(d.corrections.map((c) => c.action), [
        CorrectionAction.addEvent,
        CorrectionAction.correctTime,
      ]);
      final add = d.corrections[0];
      expect(add.effectiveAt, ms(1796470200000));
      expect(add.originalAt, isNull);
      expect(add.reversed, isFalse);
      expect(add.reason, 'Employee forgot to scan out');
      expect(add.createdAt, isNotNull);
      final ct = d.corrections[1];
      expect(ct.effectiveAt, ms(1796454000000));
      expect(ct.originalAt, ms(1796452200000));
    });

    test('after ACKNOWLEDGE and EXCLUDE: state, no admin/ack entries', () {
      final ack = obj('daily_after_ACKNOWLEDGE');
      final dAck = dailyAttendanceFromMap(
        ack['id']! as String,
        sub(ack, 'data'),
      );
      expect(dAck.reviewState, ReviewState.acknowledged);
      expect(dAck.reviewRequired, isTrue);
      expect(dAck.corrections.length, 2, reason: 'ACKNOWLEDGE is not listed');

      final ex = obj('daily_after_EXCLUDE_EVENT');
      final dEx = dailyAttendanceFromMap(ex['id']! as String, sub(ex, 'data'));
      expect(dEx.reviewState, ReviewState.resolved);
      expect(dEx.reviewRequired, isFalse);
      expect(
        dEx.corrections.map((c) => c.action).last,
        CorrectionAction.excludeEvent,
      );
      expect(dEx.corrections.last.effectiveAt, isNull);
      expect(dEx.corrections.last.originalAt, ms(1796441400000));
    });

    test(
      'after REVERSE: the reversed entry is flagged and REVERSE not listed',
      () {
        final fx = obj('daily_after_REVERSE');
        final d = dailyAttendanceFromMap(fx['id']! as String, sub(fx, 'data'));
        expect(d.corrections.length, 3);
        expect(d.corrections.first.action, CorrectionAction.addEvent);
        expect(d.corrections.first.reversed, isTrue);
        expect(d.corrections.where((c) => c.reversed).length, 1);
        expect(
          d.corrections.any((c) => c.action == CorrectionAction.reverse),
          isFalse,
        );
        expect(d.adminCorrectedPresenceSeconds, 0);
      },
    );

    test('(d) totals on a corrected day equal verified + observed + admin', () {
      final fx = obj('daily_after_CORRECT_TIME');
      final data = sub(fx, 'data');
      final d = dailyAttendanceFromMap(fx['id']! as String, data);
      final view = buildSummaryView(
        summary: d,
        events: const [],
        isToday: false,
        localUnsynced: 0,
        timezone: 'Asia/Kolkata',
      );
      final rows = {for (final r in view.rows) r.key: r};
      final backendTotal =
          (data['presenceSeconds']! as int) +
          (data['observedPresenceSeconds']! as int) +
          (data['adminCorrectedPresenceSeconds']! as int);
      expect(backendTotal, 27000);
      expect(rows['total_office']!.value, '7 h 30 min');
      expect(rows['admin_corrected_presence']!.value, '7 h 30 min');
      expect(rows['verified_presence']!.value, isNot(contains('7 h')));
      expect(rows['admin_corrected_break']!.value, '30 min');
      // The backend's presence/break fields carry the admin part separately: admin break is a SUBSET of confirmed
      // break, so Flutter shows it as its own labelled row and does not add it to any total.
      expect(data['breakSeconds'], 1800);
      expect(data['adminCorrectedBreakSeconds'], 1800);
    });
  });

  group('failures: HttpsError code + details.reason', () {
    for (final (name, code, reason, category) in [
      ('error_not_admin', 'permission-denied', 'NOT_ADMIN', 'authorization'),
      (
        'error_reason_required',
        'invalid-argument',
        'REASON_REQUIRED',
        'validation',
      ),
      (
        'error_stale_preview',
        'failed-precondition',
        'STALE_PREVIEW',
        'conflict',
      ),
    ]) {
      test('$name maps to $reason', () async {
        final fx = obj(name);
        // What cloud_functions delivers: lower-case kebab code and the details map.
        final wireCode = (fx['code']! as String).toLowerCase().replaceAll(
          '_',
          '-',
        );
        expect(wireCode, code);
        expect(sub(fx, 'details')['reason'], reason);
        final callable = _Throwing(
          CorrectionCallException(
            code: wireCode,
            reason: (sub(fx, 'details')['reason']) as String?,
          ),
        );
        final repo = AttendanceCorrectionRepositoryImpl(
          callable: callable,
          reader: _Reader(),
        );
        final r = await repo.preview(
          CorrectionRequest(
            action: CorrectionAction.addEvent,
            employeeUid: uid,
            date: date,
            reason: 'x',
          ),
        );
        final f = r.failureOrNull!;
        expect(f.code, '$category/$reason');
      });
    }
  });

  group('(e) Flutter payloads equal the payloads the backend accepted', () {
    final accepted = obj('request_payloads');
    CorrectionRequest req(String action) {
      final p = sub(accepted, action);
      return CorrectionRequest(
        action: CorrectionAction.fromWire(p['action'] as String)!,
        employeeUid: p['employeeUid']! as String,
        date: p['date']! as String,
        reason: p['reason']! as String,
        eventType: p['eventType'] as String?,
        effectiveAt: p['effectiveAtMs'] == null
            ? null
            : ms(p['effectiveAtMs']! as int),
        targetEventId: p['targetEventId'] as String?,
      );
    }

    for (final action in ['ADD_EVENT', 'CORRECT_TIME', 'EXCLUDE_EVENT']) {
      test('$action: preview and apply bodies', () async {
        final callable = _Callable();
        final repo = AttendanceCorrectionRepositoryImpl(
          callable: callable,
          reader: _Reader(),
        );
        final request = req(action);
        // Preview payload is exactly what the backend accepted (int effectiveAtMs, no extra keys).
        expect(request.toPayload(), sub(accepted, action));
        final applyFx = sub(obj('apply_$action'), 'request');
        const rid = '0123456789abcdef0123456789abcdef';
        await repo.apply(
          request: request,
          basisRevision: applyFx['basisRevision']! as String,
          requestId: rid,
        );
        final (name, body) = callable.calls.single;
        expect(name, 'applyAttendanceCorrection');
        expect(body.keys.toSet(), applyFx.keys.toSet());
        expect(body['payload'], applyFx['payload']);
        expect(body['payload'], isA<Map>());
        expect(
          (body['payload']! as Map)['effectiveAtMs'],
          anyOf(isNull, isA<int>()),
        );
        expect(body['basisRevision'], applyFx['basisRevision']);
      });
    }

    test('ACKNOWLEDGE and REVERSE bodies match the accepted ones', () async {
      final callable = _Callable();
      final repo = AttendanceCorrectionRepositoryImpl(
        callable: callable,
        reader: _Reader(),
      );
      final ackFx = sub(obj('apply_ACKNOWLEDGE'), 'request');
      await repo.apply(
        request: CorrectionRequest(
          action: CorrectionAction.acknowledge,
          employeeUid: ackFx['employeeUid']! as String,
          date: ackFx['date']! as String,
          reason: ackFx['reason']! as String,
        ),
        basisRevision: ackFx['basisRevision']! as String,
        requestId: ackFx['requestId']! as String,
      );
      expect(callable.calls.last.$1, 'acknowledgeAttendanceReview');
      expect(callable.calls.last.$2, ackFx);
      final revFx = sub(obj('apply_REVERSE'), 'request');
      final revPreviewFx = sub(obj('preview_REVERSE'), 'request');
      final revReq = CorrectionRequest(
        action: CorrectionAction.reverse,
        employeeUid: revPreviewFx['employeeUid']! as String,
        date: revPreviewFx['date']! as String,
        reason: revPreviewFx['reason']! as String,
        targetCorrectionId: revPreviewFx['targetCorrectionId']! as String,
      );
      expect(revReq.toPayload(), revPreviewFx);
      await repo.apply(
        request: revReq,
        basisRevision: revFx['basisRevision']! as String,
        requestId: revFx['requestId']! as String,
      );
      expect(callable.calls.last.$1, 'reverseAttendanceCorrection');
      expect(callable.calls.last.$2, revFx);
    });

    test(
      'the cubit default request id has the format the backend accepted',
      () async {
        final repo = _Recording(
          CorrectionWire.preview(sub(obj('preview_ADD_EVENT'), 'response')),
        );
        final cubit = AttendanceCorrectionCubit(repository: repo);
        await cubit.requestPreview(req('ADD_EVENT'));
        await cubit.confirm();
        expect(repo.requestIds.single, matches(RegExp(r'^[0-9a-f]{32}$')));
        expect(
          sub(obj('apply_ADD_EVENT'), 'request')['requestId'],
          matches(RegExp(r'^[0-9a-f]{32}$')),
        );
        await cubit.close();
      },
    );
  });
}

class _FakeRecords implements CorrectionRemoteDataSource {
  _FakeRecords(this.docs);
  final List<({String id, Map<String, Object?> data})> docs;
  @override
  Future<RawRead<List<({String id, Map<String, Object?> data})>>>
  queryCorrections({
    required String employeeUid,
    required String date,
    required int limit,
  }) async => RawRead(docs, fromCache: false);
}

class _Throwing implements CorrectionCallableDataSource {
  _Throwing(this.error);
  final Object error;
  @override
  Future<Map<String, Object?>> call(
    String name,
    Map<String, Object?> payload,
  ) async => throw error;
}

class _Recording implements AttendanceCorrectionRepository {
  _Recording(this.previewResult);
  final CorrectionPreview previewResult;
  final requestIds = <String>[];
  @override
  Future<Result<CorrectionPreview>> preview(CorrectionRequest request) async =>
      Result.success(previewResult);
  @override
  Future<Result<CorrectionResult>> apply({
    required CorrectionRequest request,
    required String basisRevision,
    required String requestId,
  }) async {
    requestIds.add(requestId);
    return Result.success(
      const CorrectionResult(
        correctionId: 'x',
        affectedDates: [],
        alreadyApplied: false,
      ),
    );
  }

  @override
  Future<Result<List<CorrectionRecord>>> loadCorrections({
    required String employeeUid,
    required String date,
  }) async => Result.success(const []);
}
