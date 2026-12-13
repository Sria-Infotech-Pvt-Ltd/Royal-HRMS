import 'dart:async';

import 'package:geo_attendance/core/errors/app_failure.dart';
import 'package:geo_attendance/core/result/result.dart';
import 'package:geo_attendance/features/attendance/domain/admin_attendance_repository.dart';
import 'package:geo_attendance/features/attendance/domain/attendance_correction.dart';
import 'package:geo_attendance/features/attendance/domain/attendance_event.dart';
import 'package:geo_attendance/features/attendance/domain/attendance_repository.dart';
import 'package:geo_attendance/features/attendance/domain/daily_attendance.dart';

/// SYNTHETIC test data only.
DailyAttendance makeSummary({
  String uid = 'emp1',
  String date = '2026-12-02',
  int presence = 0,
  int breaks = 0,
  int checkIns = 0,
  int checkOuts = 0,
  CurrentStatus current = CurrentStatus.unknown,
  DailyStatus status = DailyStatus.open,
  DateTime? firstCheckIn,
  DateTime? lastCheckOut,
  // calculated fields (calculationVersion != null makes it a calculated summary)
  int? version = 1,
  DateTime? asOf,
  CalculationStatus? calc = CalculationStatus.complete,
  SummaryStatus? summaryStatus = SummaryStatus.provisional,
  bool? reviewRequired = false,
  List<String> reasons = const [],
  bool? dayClosed = false,
  int? observed,
  int? unverified,
  int? carriedOver,
  int? unconfirmedOutside,
  DateTime? openSince,
  int? openElapsed,
  PresenceBasis? openBasis,
  DateTime? firstObserved,
  DateTime? outsideSince,
  int? outsideElapsed,
  // corrections (correctionModel != null marks a corrected summary)
  int? correctionModel,
  int? adminPresence,
  int? adminBreak,
  ReviewState? reviewState,
  List<DailyCorrectionEntry> corrections = const [],
}) => DailyAttendance(
  employeeUid: uid,
  officeId: 'main',
  date: date,
  presenceSeconds: presence,
  breakSeconds: breaks,
  checkInCount: checkIns,
  checkOutCount: checkOuts,
  currentStatus: current,
  status: status,
  updatedAt: DateTime.utc(2026, 12, 2, 6),
  firstCheckIn: firstCheckIn,
  lastCheckOut: lastCheckOut,
  calculationVersion: version,
  calculationAsOf: version == null
      ? null
      : (asOf ?? DateTime.utc(2026, 12, 2, 6)),
  calculationStatus: version == null ? null : calc,
  summaryStatus: version == null ? null : summaryStatus,
  reviewRequired: version == null ? null : reviewRequired,
  reviewReasons: reasons,
  dayClosed: version == null ? null : dayClosed,
  observedPresenceSeconds: observed,
  unverifiedPresenceSeconds: unverified,
  carriedOverConfirmedSeconds: carriedOver,
  unconfirmedOutsideSeconds: unconfirmedOutside,
  openPresenceSince: openSince,
  openPresenceElapsedSecondsAsOf: openElapsed,
  openPresenceBasis: openBasis,
  firstObservedPresence: firstObserved,
  openOutsideSince: outsideSince,
  openOutsideElapsedSecondsAsOf: outsideElapsed,
  correctionModel: correctionModel,
  adminCorrectedPresenceSeconds: adminPresence,
  adminCorrectedBreakSeconds: adminBreak,
  reviewState: reviewState,
  corrections: corrections,
);

AttendanceEvent makeEvent(
  String id,
  DateTime detectedAt, {
  String uid = 'emp1',
  AttendanceEventType type = AttendanceEventType.checkIn,
  EventClassification classification = EventClassification.boundaryTransition,
  ValidationStatus validation = ValidationStatus.accepted,
  DateTime? receivedAt,
  List<String> flags = const [],
}) => AttendanceEvent(
  id: id,
  employeeUid: uid,
  officeId: 'main',
  officeConfigVersion: 1,
  eventType: type,
  detectedAt: detectedAt,
  receivedAt: receivedAt ?? detectedAt.add(const Duration(seconds: 5)),
  source: switch (classification) {
    EventClassification.boundaryTransition => EventSource.geofenceTransition,
    EventClassification.initialPresence => EventSource.initialLocationCheck,
    EventClassification.reconciliation => EventSource.bootReconciliation,
  },
  classification: classification,
  validationStatus: validation,
  validationFlags: flags,
);

AttendanceDayData makeDay({
  String uid = 'emp1',
  String date = '2026-12-02',
  DailyAttendance? summary,
  List<AttendanceEvent> events = const [],
  bool truncated = false,
  bool fromCache = false,
  DateTime? loadedAt,
}) => AttendanceDayData(
  employeeUid: uid,
  date: date,
  summary: summary,
  events: events,
  eventsTruncated: truncated,
  fromCache: fromCache,
  loadedAt: loadedAt ?? DateTime.utc(2026, 12, 2, 6, 30),
);

class LoadCall {
  LoadCall(this.uid, this.date);
  final String uid;
  final String date;
}

/// A repository whose answers the test controls: a [handler], or per-date [gates] it can complete later.
class FakeAttendanceRepository implements AttendanceRepository {
  final calls = <LoadCall>[];
  Result<AttendanceDayData> Function(String uid, String date)? handler;
  final gates = <String, Completer<Result<AttendanceDayData>>>{};

  Completer<Result<AttendanceDayData>> gate(String uid, String date) =>
      gates['${uid}_$date'] = Completer();

  /// Live streams per `uid_date`, created on demand; a test pushes snapshots with [push]. Subscriptions are counted.
  final watchControllers =
      <String, StreamController<Result<AttendanceDayData>>>{};
  final watchCalls = <LoadCall>[];
  int activeWatchers = 0;

  StreamController<Result<AttendanceDayData>> watcher(
    String uid,
    String date,
  ) => watchControllers.putIfAbsent(
    '${uid}_$date',
    () => StreamController<Result<AttendanceDayData>>.broadcast(),
  );

  void push(String uid, String date, Result<AttendanceDayData> r) =>
      watcher(uid, date).add(r);

  @override
  Stream<Result<AttendanceDayData>> watchDay({
    required String employeeUid,
    required String date,
    required String timezone,
  }) {
    watchCalls.add(LoadCall(employeeUid, date));
    late StreamController<Result<AttendanceDayData>> c;
    c = StreamController<Result<AttendanceDayData>>(
      onListen: () {
        activeWatchers++;
        final sub = watcher(
          employeeUid,
          date,
        ).stream.listen(c.add, onError: c.addError);
        c.onCancel = () {
          activeWatchers--;
          return sub.cancel();
        };
      },
    );
    return c.stream;
  }

  @override
  Future<Result<AttendanceDayData>> loadDay({
    required String employeeUid,
    required String date,
    required String timezone,
  }) {
    calls.add(LoadCall(employeeUid, date));
    final g = gates['${employeeUid}_$date'];
    if (g != null) return g.future;
    final h = handler;
    return Future.value(
      h != null
          ? h(employeeUid, date)
          : Result.success(makeDay(uid: employeeUid, date: date)),
    );
  }
}

Result<AttendanceDayData> networkFailure() => Result.failure(
  AppFailure.of(FailureCategory.network, reason: 'unavailable'),
);

// ---------------------------------------------------------------- administrator

RosterEmployee makeRoster(
  String uid, {
  String? name,
  String? employeeId,
  bool active = true,
}) => RosterEmployee(
  uid: uid,
  fullName: name ?? 'Employee $uid',
  employeeId: employeeId ?? 'E-$uid',
  isActive: active,
);

RosterPage makeRosterPage(
  List<RosterEmployee> employees, {
  bool truncated = false,
  int unreadable = 0,
  bool fromCache = false,
}) => RosterPage(
  employees: employees,
  truncated: truncated,
  unreadable: unreadable,
  fromCache: fromCache,
);

/// Answers the administrator repository from in-memory data; every call is recorded and can be gated.
class FakeAdminAttendanceRepository implements AdminAttendanceRepository {
  RosterPage roster = makeRosterPage(const []);
  Result<RosterPage>? rosterOverride;

  /// Summaries per date, in uid order; paged like the real repository.
  final summaries = <String, List<DailyAttendance>>{};
  int pageSize = 50;
  Result<SummaryPage>? summaryOverride;
  final gates = <String, Completer<Result<SummaryPage>>>{};

  final rosterCalls = <int>[];
  final summaryCalls = <({String date, String? after})>[];
  final detailCalls = <({String uid, String date})>[];
  Result<AdminEmployeeDay> Function(String uid, String date)? detail;

  Completer<Result<SummaryPage>> gate(String date, [String? after]) =>
      gates['$date|${after ?? ''}'] = Completer();

  @override
  Future<Result<RosterPage>> loadRoster() async {
    rosterCalls.add(rosterCalls.length);
    return rosterOverride ?? Result.success(roster);
  }

  @override
  Future<Result<SummaryPage>> loadSummaries({
    required String date,
    String? afterEmployeeUid,
  }) {
    summaryCalls.add((date: date, after: afterEmployeeUid));
    final g = gates['$date|${afterEmployeeUid ?? ''}'];
    if (g != null) return g.future;
    if (summaryOverride != null) return Future.value(summaryOverride);
    final all = [...(summaries[date] ?? const <DailyAttendance>[])]
      ..sort((a, b) => a.employeeUid.compareTo(b.employeeUid));
    final rest = afterEmployeeUid == null
        ? all
        : all
              .where((s) => s.employeeUid.compareTo(afterEmployeeUid) > 0)
              .toList();
    final page = rest.take(pageSize).toList();
    return Future.value(
      Result.success(
        SummaryPage(
          date: date,
          summaries: page,
          hasMore: rest.length > pageSize,
          fromCache: false,
        ),
      ),
    );
  }

  /// Every `watchSummaries` call, with its controller; `active` counts listeners not yet cancelled.
  final watchCalls = <({String date, int pages})>[];
  final watchControllers = <StreamController<Result<SummaryPage>>>[];

  /// When true each live subscription immediately receives an empty server snapshot (like a Firestore listener on an
  /// empty day), for tests that only need the screen to settle. Default false: tests drive the stream with [emitLive].
  bool autoEmitLive = false;
  int get activeWatchers =>
      watchControllers.where((c) => c.hasListener && !c.isClosed).length;

  void emitLive(
    List<DailyAttendance> list, {
    bool fromCache = false,
    bool hasMore = false,
    String date = '2026-12-02',
    int? on,
  }) => (on == null ? watchControllers.last : watchControllers[on]).add(
    Result.success(
      SummaryPage(
        date: date,
        summaries: list,
        hasMore: hasMore,
        fromCache: fromCache,
      ),
    ),
  );

  @override
  Stream<Result<SummaryPage>> watchSummaries({
    required String date,
    int pages = 1,
  }) {
    watchCalls.add((date: date, pages: pages));
    final c = StreamController<Result<SummaryPage>>();
    watchControllers.add(c);
    if (autoEmitLive) {
      scheduleMicrotask(
        () => c.isClosed
            ? null
            : c.add(
                Result.success(
                  SummaryPage(
                    date: date,
                    summaries: const [],
                    hasMore: false,
                    fromCache: false,
                  ),
                ),
              ),
      );
    }
    return c.stream;
  }

  @override
  Future<Result<AdminEmployeeDay>> loadEmployeeDay({
    required String employeeUid,
    required String date,
    required String timezone,
  }) {
    detailCalls.add((uid: employeeUid, date: date));
    final h = detail;
    return Future.value(
      h != null
          ? h(employeeUid, date)
          : Result.success(
              AdminEmployeeDay(
                profile: roster.employees
                    .where((e) => e.uid == employeeUid)
                    .firstOrNull,
                day: makeDay(uid: employeeUid, date: date),
              ),
            ),
    );
  }
}

Result<T> networkFailureOf<T>() => Result.failure(
  AppFailure.of(FailureCategory.network, reason: 'unavailable'),
);

// ---------------------------------------------------------------- corrections

CorrectionRecord makeCorrection(
  String id,
  CorrectionAction action, {
  String date = '2026-12-01',
  String reason = 'Phone was off',
  String? targetEventId,
  String? targetCorrectionId,
  String? eventType,
  DateTime? effectiveAt,
  String? originalType,
  DateTime? originalDetectedAt,
}) => CorrectionRecord(
  id: id,
  action: action,
  primaryDate: date,
  dateKeys: [date],
  reason: reason,
  targetEventId: targetEventId,
  targetCorrectionId: targetCorrectionId,
  eventType: eventType,
  effectiveAt: effectiveAt,
  originalType: originalType,
  originalDetectedAt: originalDetectedAt,
  adminName: 'Admin A',
  createdAt: DateTime.utc(2026, 12, 2, 6),
);

CorrectionSummaryView makeView({
  int presence = 0,
  int observed = 0,
  int admin = 0,
  int breaks = 0,
  int adminBreak = 0,
  ReviewState? review,
  List<String> reasons = const [],
}) => CorrectionSummaryView(
  presenceSeconds: presence,
  observedPresenceSeconds: observed,
  adminCorrectedPresenceSeconds: admin,
  confirmedBreakSeconds: breaks,
  adminCorrectedBreakSeconds: adminBreak,
  reviewState: review,
  reviewReasons: reasons,
);

CorrectionPreview makePreview({
  String basis = 'basis1',
  List<String> dates = const ['2026-12-01'],
  List<CorrectionWarning> warnings = const [],
  Map<String, List<String>> remaining = const {
    '2026-12-01': ['UNCONFIRMED_OUTSIDE_TIME'],
  },
}) => CorrectionPreview(
  basisRevision: basis,
  affectedDates: dates,
  original: {for (final d in dates) d: makeView(presence: 3600)},
  proposed: {for (final d in dates) d: makeView(presence: 3600, admin: 1800)},
  originalTimeline: [
    CorrectionTimelineItem(
      id: 'e1',
      isCheckIn: true,
      at: DateTime.utc(2026, 12, 1, 3, 30),
      origin: TimelineOrigin.automatic,
      state: TimelineState.effective,
      grade: TimelineGrade.verified,
    ),
  ],
  proposedTimeline: [
    CorrectionTimelineItem(
      id: 'e1',
      isCheckIn: true,
      at: DateTime.utc(2026, 12, 1, 3, 30),
      origin: TimelineOrigin.automatic,
      state: TimelineState.excluded,
      grade: TimelineGrade.verified,
    ),
    CorrectionTimelineItem(
      id: 'corr:c9',
      isCheckIn: false,
      at: DateTime.utc(2026, 12, 1, 11, 30),
      origin: TimelineOrigin.adminAdded,
      state: TimelineState.effective,
      grade: TimelineGrade.admin,
    ),
  ],
  remainingReviewReasons: remaining,
  warnings: warnings,
);

/// Answers the correction repository from queues the test controls; every call is recorded.
class FakeCorrectionRepository implements AttendanceCorrectionRepository {
  final previews = <CorrectionRequest>[];
  final applies =
      <({CorrectionRequest request, String basis, String requestId})>[];
  Result<CorrectionPreview> Function(CorrectionRequest r)? onPreview;
  final applyResults = <Result<CorrectionResult>>[];
  Result<List<CorrectionRecord>> records = const Result.success([]);
  Completer<Result<CorrectionResult>>? applyGate;

  @override
  Future<Result<CorrectionPreview>> preview(CorrectionRequest request) async {
    previews.add(request);
    return onPreview?.call(request) ??
        Result.success(makePreview(basis: 'basis${previews.length}'));
  }

  @override
  Future<Result<CorrectionResult>> apply({
    required CorrectionRequest request,
    required String basisRevision,
    required String requestId,
  }) {
    applies.add((request: request, basis: basisRevision, requestId: requestId));
    final g = applyGate;
    if (g != null) return g.future;
    return Future.value(
      applyResults.isNotEmpty
          ? applyResults.removeAt(0)
          : const Result.success(
              CorrectionResult(
                correctionId: 'c9',
                affectedDates: ['2026-12-01'],
                alreadyApplied: false,
              ),
            ),
    );
  }

  @override
  Future<Result<List<CorrectionRecord>>> loadCorrections({
    required String employeeUid,
    required String date,
  }) async => records;
}

Result<T> reasonFailure<T>(String code, String reason) => Result.failure(
  AppFailure.of(
    code == 'failed-precondition'
        ? FailureCategory.conflict
        : FailureCategory.unknown,
    reason: reason,
  ),
);
