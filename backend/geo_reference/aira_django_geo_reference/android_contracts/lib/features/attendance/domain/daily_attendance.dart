import '../../../core/errors/model_parse_exception.dart';
import 'attendance_correction.dart';

/// Where the employee was at the last processed event.
enum CurrentStatus {
  inside('INSIDE'),
  outside('OUTSIDE'),
  unknown('UNKNOWN');

  const CurrentStatus(this.wire);
  final String wire;
}

/// Lifecycle of the day's summary.
enum DailyStatus {
  /// Day not finalized; lastCheckOut (if any) is provisional.
  open('OPEN'),

  /// Finalized with missing data (e.g. check-in without check-out).
  incomplete('INCOMPLETE'),
  finalized('FINALIZED');

  const DailyStatus(this.wire);
  final String wire;
}

/// The engine's own verdict for the day (Task 7.4.2/7.4.3). Absent on documents written before the aggregation existed.
enum SummaryStatus {
  /// Nothing touches the date. NEVER an "absence".
  noRecordedEvents('NO_RECORDED_EVENTS'),
  reviewRequired('REVIEW_REQUIRED'),
  incomplete('INCOMPLETE'),
  provisional('PROVISIONAL'),
  completedObserved('COMPLETED_OBSERVED');

  const SummaryStatus(this.wire);
  final String wire;
}

/// `incompleteContext`: the calculation could not load enough history; every total is zero and the summary must not be trusted.
enum CalculationStatus {
  complete('COMPLETE'),
  incompleteContext('INCOMPLETE_CONTEXT');

  const CalculationStatus(this.wire);
  final String wire;
}

/// How well the start event of an open presence interval is established. Only [verified] is a confirmed arrival.
enum PresenceBasis {
  verified('VERIFIED'),
  observed('OBSERVED'),
  unverified('UNVERIFIED');

  const PresenceBasis(this.wire);
  final String wire;

  /// Unknown/absent wire values are `null`: the basis is then simply not known (never assumed verified).
  static PresenceBasis? fromWire(String? wire) {
    for (final b in values) {
      if (b.wire == wire) return b;
    }
    return null;
  }
}

final _dateFormat = RegExp(r'^\d{4}-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])$');

/// daily_attendance/{employeeUid}_{YYYY-MM-DD}. Written only by trusted
/// backend logic (future task); durations are integer seconds.
class DailyAttendance {
  DailyAttendance({
    required this.employeeUid,
    required this.officeId,
    required this.date,
    required this.presenceSeconds,
    required this.breakSeconds,
    required this.checkInCount,
    required this.checkOutCount,
    required this.currentStatus,
    required this.status,
    required DateTime updatedAt,
    DateTime? firstCheckIn,
    DateTime? lastCheckOut,
    this.timezone,
    this.calculationVersion,
    DateTime? calculationAsOf,
    this.calculationStatus,
    this.summaryStatus,
    this.reviewRequired,
    this.reviewReasons = const [],
    this.dayClosed,
    this.observedPresenceSeconds,
    this.unverifiedPresenceSeconds,
    this.carriedOverConfirmedSeconds,
    this.unconfirmedOutsideSeconds,
    DateTime? openPresenceSince,
    this.openPresenceElapsedSecondsAsOf,
    this.openPresenceBasis,
    DateTime? firstObservedPresence,
    DateTime? openOutsideSince,
    this.openOutsideElapsedSecondsAsOf,
    this.correctionModel,
    this.correctionRevision,
    this.adminCorrectedPresenceSeconds,
    this.adminCorrectedBreakSeconds,
    this.reviewState,
    this.reviewEvidenceDigest,
    this.corrections = const [],
  }) : updatedAt = updatedAt.toUtc(),
       firstCheckIn = firstCheckIn?.toUtc(),
       lastCheckOut = lastCheckOut?.toUtc(),
       calculationAsOf = calculationAsOf?.toUtc(),
       openPresenceSince = openPresenceSince?.toUtc(),
       firstObservedPresence = firstObservedPresence?.toUtc(),
       openOutsideSince = openOutsideSince?.toUtc() {
    if (!_dateFormat.hasMatch(date)) {
      throw ModelParseException(
        'DailyAttendance',
        'date',
        'must be YYYY-MM-DD',
      );
    }
    for (final (field, v) in [
      ('presenceSeconds', presenceSeconds),
      ('breakSeconds', breakSeconds),
      ('checkInCount', checkInCount),
      ('checkOutCount', checkOutCount),
      ('observedPresenceSeconds', observedPresenceSeconds ?? 0),
      ('unverifiedPresenceSeconds', unverifiedPresenceSeconds ?? 0),
      ('carriedOverConfirmedSeconds', carriedOverConfirmedSeconds ?? 0),
      ('unconfirmedOutsideSeconds', unconfirmedOutsideSeconds ?? 0),
      ('openPresenceElapsedSecondsAsOf', openPresenceElapsedSecondsAsOf ?? 0),
      ('openOutsideElapsedSecondsAsOf', openOutsideElapsedSecondsAsOf ?? 0),
      ('adminCorrectedPresenceSeconds', adminCorrectedPresenceSeconds ?? 0),
      ('adminCorrectedBreakSeconds', adminCorrectedBreakSeconds ?? 0),
    ]) {
      if (v < 0) {
        throw ModelParseException(
          'DailyAttendance',
          field,
          'must not be negative',
        );
      }
    }
  }

  /// Deterministic document ID. [date] is the office-local attendance date.
  static String documentId(String employeeUid, String date) =>
      '${employeeUid}_$date';

  final String employeeUid;
  final String officeId;
  final String date;
  final DateTime? firstCheckIn;
  final DateTime? lastCheckOut; // provisional until status == finalized
  final int presenceSeconds;
  final int breakSeconds;
  final int checkInCount;
  final int checkOutCount;
  final CurrentStatus currentStatus;
  final DailyStatus status;
  final DateTime updatedAt;

  // ---- Task 7.4.3 additions: all OPTIONAL, so documents written before the aggregation existed still parse ----
  final String? timezone;
  final int? calculationVersion;

  /// When the calculation was made. Open intervals show the state as of THIS instant, not "now".
  final DateTime? calculationAsOf;
  final CalculationStatus? calculationStatus;
  final SummaryStatus? summaryStatus;
  final bool? reviewRequired;
  final List<String> reviewReasons;

  /// The evidence needs review (quality), whatever the review lifecycle says.
  bool get hasReviewEvidence =>
      reviewRequired == true || summaryStatus == SummaryStatus.reviewRequired;

  /// An administrator acknowledged or resolved the review. This never makes the day verified.
  bool get reviewHandled =>
      reviewState == ReviewState.acknowledged ||
      reviewState == ReviewState.resolved;

  /// Outstanding administrator review: evidence needs review and the state is OPEN, REOPENED, absent, NONE
  /// (legacy anomaly) or unknown. ACKNOWLEDGED and RESOLVED are not outstanding.
  bool get reviewPending => hasReviewEvidence && !reviewHandled;

  /// Whether the day had ended at [calculationAsOf]. A closed day can still change when delayed events arrive.
  final bool? dayClosed;

  /// Completed presence that starts/ends with an initial-presence or reconciliation event (not a verified crossing).
  final int? observedPresenceSeconds;

  /// Completed presence involving flagged/unverified events, unknown eligibility or an eligibility gap. NOT confirmed.
  final int? unverifiedPresenceSeconds;
  final int? carriedOverConfirmedSeconds;
  final int? unconfirmedOutsideSeconds;

  /// Start of the open presence interval. Elapsed time is NOT stored continuously: a dashboard computes a clearly labelled
  /// provisional elapsed duration from this start; [openPresenceElapsedSecondsAsOf] is the snapshot at [calculationAsOf].
  final DateTime? openPresenceSince;
  final int? openPresenceElapsedSecondsAsOf;

  /// Grade of the event that opened the open presence interval (observed = initial presence / reconciliation).
  final PresenceBasis? openPresenceBasis;

  /// Detection time of the first non-flagged check-in of the day, observed or verified (the real server value).
  final DateTime? firstObservedPresence;

  /// Start of the open OUTSIDE interval (after a check-out) and its elapsed seconds at [calculationAsOf]. Display only;
  /// never part of any completed total.
  final DateTime? openOutsideSince;
  final int? openOutsideElapsedSecondsAsOf;

  // ---- Task 14 additions (administrator corrections): all OPTIONAL; a document without them is an uncorrected day ----
  /// Set (1) on dates the correction engine produced. The local provisional calculator never overrides such a summary.
  final int? correctionModel;

  /// Number of effective, unreversed time-affecting corrections applied to the date (0 or absent when none).
  final int? correctionRevision;

  /// Presence / outside time established by administrator-added or time-corrected events. Never part of the verified
  /// seconds; always labelled "Admin corrected".
  final int? adminCorrectedPresenceSeconds;
  final int? adminCorrectedBreakSeconds;
  final ReviewState? reviewState;
  final String? reviewEvidenceDigest;

  /// Employee-safe correction entries (at most 20). No administrator identity.
  final List<DailyCorrectionEntry> corrections;

  bool get hasCorrections => correctionModel != null;

  /// True when this document came from the aggregation engine (it carries a calculation version).
  bool get isCalculated => calculationVersion != null;

  /// True when the numbers must not be shown as attendance: the calculation was incomplete.
  bool get isIncompleteCalculation =>
      calculationStatus == CalculationStatus.incompleteContext;

  String get id => documentId(employeeUid, date);

  @override
  bool operator ==(Object other) =>
      other is DailyAttendance &&
      other.employeeUid == employeeUid &&
      other.officeId == officeId &&
      other.date == date &&
      other.firstCheckIn == firstCheckIn &&
      other.lastCheckOut == lastCheckOut &&
      other.presenceSeconds == presenceSeconds &&
      other.breakSeconds == breakSeconds &&
      other.checkInCount == checkInCount &&
      other.checkOutCount == checkOutCount &&
      other.currentStatus == currentStatus &&
      other.status == status &&
      other.updatedAt == updatedAt &&
      other.timezone == timezone &&
      other.calculationVersion == calculationVersion &&
      other.calculationAsOf == calculationAsOf &&
      other.calculationStatus == calculationStatus &&
      other.summaryStatus == summaryStatus &&
      other.reviewRequired == reviewRequired &&
      _listEquals(other.reviewReasons, reviewReasons) &&
      other.dayClosed == dayClosed &&
      other.observedPresenceSeconds == observedPresenceSeconds &&
      other.unverifiedPresenceSeconds == unverifiedPresenceSeconds &&
      other.carriedOverConfirmedSeconds == carriedOverConfirmedSeconds &&
      other.unconfirmedOutsideSeconds == unconfirmedOutsideSeconds &&
      other.openPresenceSince == openPresenceSince &&
      other.openPresenceElapsedSecondsAsOf == openPresenceElapsedSecondsAsOf &&
      other.openPresenceBasis == openPresenceBasis &&
      other.firstObservedPresence == firstObservedPresence &&
      other.openOutsideSince == openOutsideSince &&
      other.openOutsideElapsedSecondsAsOf == openOutsideElapsedSecondsAsOf &&
      other.correctionModel == correctionModel &&
      other.correctionRevision == correctionRevision &&
      other.adminCorrectedPresenceSeconds == adminCorrectedPresenceSeconds &&
      other.adminCorrectedBreakSeconds == adminCorrectedBreakSeconds &&
      other.reviewState == reviewState &&
      other.reviewEvidenceDigest == reviewEvidenceDigest &&
      _entriesEqual(other.corrections, corrections);

  @override
  int get hashCode => Object.hashAll([
    employeeUid,
    officeId,
    date,
    firstCheckIn,
    lastCheckOut,
    presenceSeconds,
    breakSeconds,
    checkInCount,
    checkOutCount,
    currentStatus,
    status,
    updatedAt,
    timezone,
    calculationVersion,
    calculationAsOf,
    calculationStatus,
    summaryStatus,
    reviewRequired,
    Object.hashAll(reviewReasons),
    dayClosed,
    observedPresenceSeconds,
    unverifiedPresenceSeconds,
    carriedOverConfirmedSeconds,
    unconfirmedOutsideSeconds,
    openPresenceSince,
    openPresenceElapsedSecondsAsOf,
    openPresenceBasis,
    firstObservedPresence,
    openOutsideSince,
    openOutsideElapsedSecondsAsOf,
    correctionModel,
    correctionRevision,
    adminCorrectedPresenceSeconds,
    adminCorrectedBreakSeconds,
    reviewState,
    reviewEvidenceDigest,
    Object.hashAll(corrections),
  ]);
}

bool _listEquals(List<String> a, List<String> b) {
  if (a.length != b.length) return false;
  for (var i = 0; i < a.length; i++) {
    if (a[i] != b[i]) return false;
  }
  return true;
}

bool _entriesEqual(List<DailyCorrectionEntry> a, List<DailyCorrectionEntry> b) {
  if (a.length != b.length) return false;
  for (var i = 0; i < a.length; i++) {
    if (a[i] != b[i]) return false;
  }
  return true;
}
