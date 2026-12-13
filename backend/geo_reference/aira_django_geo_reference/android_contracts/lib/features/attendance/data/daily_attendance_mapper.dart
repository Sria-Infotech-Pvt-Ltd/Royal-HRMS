import '../../../core/errors/model_parse_exception.dart';
import '../../../core/firebase/firestore_field_reader.dart';
import '../domain/attendance_correction.dart';
import '../domain/daily_attendance.dart';

const dailyAttendanceCollection = 'daily_attendance';

DailyAttendance dailyAttendanceFromMap(String id, Map<String, Object?> map) {
  final r = FieldReader('DailyAttendance', map);
  final open = r.optionalMap('openPresence');
  final outside = r.optionalMap('openOutside');
  final model = DailyAttendance(
    employeeUid: r.string('employeeUid'),
    officeId: r.string('officeId'),
    date: r.string('date'),
    firstCheckIn: r.optionalTimestamp('firstCheckIn'),
    lastCheckOut: r.optionalTimestamp('lastCheckOut'),
    presenceSeconds: r.integer('presenceSeconds'),
    breakSeconds: r.integer('breakSeconds'),
    checkInCount: r.integer('checkInCount'),
    checkOutCount: r.integer('checkOutCount'),
    currentStatus: r.enumValue(
      'currentStatus',
      CurrentStatus.values,
      (v) => v.wire,
    ),
    status: r.enumValue('status', DailyStatus.values, (v) => v.wire),
    updatedAt: r.timestamp('updatedAt'),
    // Optional additions (documents written before the aggregation existed simply do not have them).
    timezone: r.optionalString('timezone'),
    calculationVersion: r.optionalInteger('calculationVersion'),
    calculationAsOf: r.optionalTimestamp('calculationAsOf'),
    calculationStatus: r.optionalEnum(
      'calculationStatus',
      CalculationStatus.values,
      (v) => v.wire,
    ),
    summaryStatus: r.optionalEnum(
      'summaryStatus',
      SummaryStatus.values,
      (v) => v.wire,
    ),
    reviewRequired: r.optionalBoolean('reviewRequired'),
    reviewReasons: r.optionalStringList('reviewReasons') ?? const [],
    dayClosed: r.optionalBoolean('dayClosed'),
    observedPresenceSeconds: r.optionalInteger('observedPresenceSeconds'),
    unverifiedPresenceSeconds: r.optionalInteger('unverifiedPresenceSeconds'),
    carriedOverConfirmedSeconds: r.optionalInteger(
      'carriedOverConfirmedSeconds',
    ),
    unconfirmedOutsideSeconds: r.optionalInteger('unconfirmedOutsideSeconds'),
    openPresenceSince: open?.timestamp('since'),
    openPresenceElapsedSecondsAsOf: open?.optionalInteger('elapsedSecondsAsOf'),
    openPresenceBasis: PresenceBasis.fromWire(open?.optionalString('basis')),
    firstObservedPresence: r.optionalTimestamp('firstObservedPresence'),
    openOutsideSince: outside?.optionalTimestamp('since'),
    openOutsideElapsedSecondsAsOf: outside?.optionalInteger(
      'elapsedSecondsAsOf',
    ),
    // Task 14 additions: optional; an unknown review state is simply not shown.
    correctionModel: r.optionalInteger('correctionModel'),
    correctionRevision: r.optionalInteger('correctionRevision'),
    adminCorrectedPresenceSeconds: r.optionalInteger(
      'adminCorrectedPresenceSeconds',
    ),
    adminCorrectedBreakSeconds: r.optionalInteger('adminCorrectedBreakSeconds'),
    reviewState: ReviewState.fromWire(r.optionalString('reviewState')),
    reviewEvidenceDigest: r.optionalString('reviewEvidenceDigest'),
    corrections: _correctionEntries(map['corrections']),
  );
  if (model.id != id) {
    throw ModelParseException(
      'DailyAttendance',
      'id',
      'document ID "$id" does not match "${model.id}"',
    );
  }
  return model;
}

DateTime? _ms(Object? v) => v is num
    ? DateTime.fromMillisecondsSinceEpoch(v.toInt(), isUtc: true)
    : null;

/// Employee-safe entries; a malformed or unknown entry is skipped (never fatal for the day's summary).
List<DailyCorrectionEntry> _correctionEntries(Object? raw) {
  if (raw is! List) return const [];
  final out = <DailyCorrectionEntry>[];
  for (final e in raw) {
    if (e is! Map) continue;
    final id = e['id'];
    final reason = e['reason'];
    final action = CorrectionAction.fromWire(e['action'] as String?);
    if (id is! String || id.isEmpty || reason is! String || action == null) {
      continue;
    }
    out.add(
      DailyCorrectionEntry(
        id: id,
        action: action,
        reason: reason,
        effectiveAt: _ms(e['effectiveAtMs']),
        originalAt: _ms(e['originalAtMs']),
        createdAt: _ms(e['createdAtMs']),
        reversed: e['reversed'] == true,
      ),
    );
  }
  return List.unmodifiable(out);
}

Map<String, Object?> dailyAttendanceToMap(DailyAttendance d) => {
  'employeeUid': d.employeeUid,
  'officeId': d.officeId,
  'date': d.date,
  'firstCheckIn': timestampFromDateTime(d.firstCheckIn),
  'lastCheckOut': timestampFromDateTime(d.lastCheckOut),
  'presenceSeconds': d.presenceSeconds,
  'breakSeconds': d.breakSeconds,
  'checkInCount': d.checkInCount,
  'checkOutCount': d.checkOutCount,
  'currentStatus': d.currentStatus.wire,
  'status': d.status.wire,
  'updatedAt': timestampFromDateTime(d.updatedAt),
  // Only a calculated summary carries the additions (a legacy document round-trips unchanged).
  if (d.isCalculated) ...{
    'timezone': d.timezone,
    'calculationVersion': d.calculationVersion,
    'calculationAsOf': timestampFromDateTime(d.calculationAsOf),
    'calculationStatus': d.calculationStatus?.wire,
    'summaryStatus': d.summaryStatus?.wire,
    'reviewRequired': d.reviewRequired,
    'reviewReasons': d.reviewReasons,
    'dayClosed': d.dayClosed,
    'firstObservedPresence': timestampFromDateTime(d.firstObservedPresence),
    'observedPresenceSeconds': d.observedPresenceSeconds,
    'unverifiedPresenceSeconds': d.unverifiedPresenceSeconds,
    'carriedOverConfirmedSeconds': d.carriedOverConfirmedSeconds,
    'unconfirmedOutsideSeconds': d.unconfirmedOutsideSeconds,
    'openPresence': d.openPresenceSince == null
        ? null
        : {
            'since': timestampFromDateTime(d.openPresenceSince),
            'elapsedSecondsAsOf': d.openPresenceElapsedSecondsAsOf,
            'basis': d.openPresenceBasis?.wire,
          },
    'openOutside': d.openOutsideSince == null
        ? null
        : {
            'since': timestampFromDateTime(d.openOutsideSince),
            'elapsedSecondsAsOf': d.openOutsideElapsedSecondsAsOf,
          },
    if (d.correctionModel != null) ...{
      'correctionModel': d.correctionModel,
      'correctionRevision': d.correctionRevision,
      'adminCorrectedPresenceSeconds': d.adminCorrectedPresenceSeconds,
      'adminCorrectedBreakSeconds': d.adminCorrectedBreakSeconds,
      'reviewState': d.reviewState?.wire,
      'reviewEvidenceDigest': d.reviewEvidenceDigest,
      'corrections': [
        for (final c in d.corrections)
          {
            'id': c.id,
            'action': c.action.wire,
            'effectiveAtMs': c.effectiveAt?.millisecondsSinceEpoch,
            'originalAtMs': c.originalAt?.millisecondsSinceEpoch,
            'reason': c.reason,
            'createdAtMs': c.createdAt?.millisecondsSinceEpoch,
            'reversed': c.reversed,
          },
      ],
    },
  },
};
