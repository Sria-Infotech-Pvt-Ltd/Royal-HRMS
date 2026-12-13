import 'daily_attendance.dart';
import 'day_view.dart' show formatClock12, formatDurationHm;

/// What the server last recorded, graded by how well it is established. Shared by the employee dashboard and the
/// administrator's cards so both read the same summary the same way.
enum RecordedState {
  /// Currently inside, but the only basis is an observed session (no confirmed check-in).
  observedInside,
  checkedIn,
  checkedOut,
  needsReview,
  incomplete,
  unknown,
  notRecorded,
}

/// The figures of one day's summary, as strings. Pure derivation: nothing is recomputed from events and observed time is
/// NEVER merged into verified time.
class AttendanceFigures {
  const AttendanceFigures._({
    required this.state,
    required this.firstCheckIn,
    required this.latestCheckOut,
    required this.officeVerified,
    required this.officeObserved,
    required this.outsideTime,
    required this.provisional,
    required this.sessionStart,
    this.firstObserved,
    this.adminCorrectedOffice,
    this.adminCorrectedOutside,
    this.corrected = false,
  });

  final RecordedState state;

  /// The day carries administrator corrections (`correctionModel` set).
  final bool corrected;

  /// `1h 00m`: the admin-corrected part of [officeTime] (already included in it), or null.
  final String? adminCorrectedOffice;

  /// `20m`: admin-corrected outside time, shown next to (not added to) [outsideTime], or null.
  final String? adminCorrectedOutside;

  /// First VERIFIED arrival, `09:12 AM`, or null (= "Not recorded").
  final String? firstCheckIn;

  /// Time of the first OBSERVED presence (monitoring started inside the office), `04:28 PM`; only when there is no
  /// verified first check-in. It is never a verified arrival and is always shown with an 'Observed' label.
  final String? firstObserved;

  /// The first-check-in value to display: the verified time, else the observed time, else null.
  String? get firstCheckInDisplay => firstCheckIn ?? firstObserved;

  /// True when [firstCheckInDisplay] is an observed (not verified) time.
  bool get firstCheckInIsObserved =>
      firstCheckIn == null && firstObserved != null;

  /// Latest VERIFIED departure, or null.
  final String? latestCheckOut;

  /// Verified office time (`6h 15m`), or null when no verified data exists and nothing is observed.
  final String? officeVerified;

  /// `12m observed`; only when verified office time is zero/absent but observed presence exists.
  final String? officeObserved;
  final String? outsideTime;
  final bool provisional;

  /// Start of the current session (observed or confirmed), a real server value; null when none is open.
  final DateTime? sessionStart;

  /// The text of the office-time figure: verified, else "x observed", else null.
  String? get officeTime => officeVerified ?? officeObserved;

  /// Admin status pill text.
  String get stateLabel => switch (state) {
    RecordedState.observedInside => 'Observed inside',
    RecordedState.checkedIn => 'Checked in',
    RecordedState.checkedOut => 'Checked out',
    RecordedState.needsReview => 'Needs review',
    RecordedState.incomplete => 'Incomplete',
    RecordedState.unknown => 'Unknown',
    RecordedState.notRecorded => 'Not recorded',
  };

  static const empty = AttendanceFigures._(
    state: RecordedState.notRecorded,
    firstCheckIn: null,
    latestCheckOut: null,
    officeVerified: null,
    officeObserved: null,
    outsideTime: null,
    provisional: false,
    sessionStart: null,
  );

  factory AttendanceFigures.from(
    DailyAttendance? s,
    String timezone, {
    bool applyReview = true,
  }) {
    if (s == null ||
        s.isIncompleteCalculation ||
        s.summaryStatus == SummaryStatus.noRecordedEvents) {
      return s != null && s.isIncompleteCalculation
          ? const AttendanceFigures._(
              state: RecordedState.incomplete,
              firstCheckIn: null,
              latestCheckOut: null,
              officeVerified: null,
              officeObserved: null,
              outsideTime: null,
              provisional: false,
              sessionStart: null,
            )
          : empty;
    }
    final first = s.firstCheckIn;
    final last = s.lastCheckOut;
    final hasCheckIn = first != null;
    final basis = s.openPresenceBasis;
    final openObserved =
        s.openPresenceSince != null &&
        basis != PresenceBasis.verified &&
        basis != PresenceBasis.unverified;
    final observedSeconds =
        (s.observedPresenceSeconds ?? 0) +
        (openObserved ? (s.openPresenceElapsedSecondsAsOf ?? 0) : 0);
    // Verified time without a recorded arrival (and no confirmed carry-over) is not shown as a duration.
    final verifiedSeconds =
        hasCheckIn || (s.carriedOverConfirmedSeconds ?? 0) > 0
        ? s.presenceSeconds
        : 0;

    String? office;
    String? observedText;
    final adminPresence = s.adminCorrectedPresenceSeconds ?? 0;
    final adminBreak = s.adminCorrectedBreakSeconds ?? 0;
    if (s.correctionModel != null && adminPresence > 0) {
      // Contract: total office time = verified + observed + admin corrected (the admin part is labelled separately).
      office = formatDurationHm(
        s.presenceSeconds + (s.observedPresenceSeconds ?? 0) + adminPresence,
      );
    } else if (verifiedSeconds > 0 || (hasCheckIn && observedSeconds == 0)) {
      office = formatDurationHm(verifiedSeconds);
    } else if (observedSeconds > 0) {
      observedText = '${formatDurationHm(observedSeconds)} observed';
    } else if (openObserved) {
      observedText = '<1m observed';
    }

    // Real observed start (server values only): the first observed presence, else the open observed session's start.
    final observedStart =
        s.firstObservedPresence ?? (openObserved ? s.openPresenceSince : null);

    // Presence state.
    final bool review =
        applyReview &&
        (s.reviewRequired == true ||
            s.summaryStatus == SummaryStatus.reviewRequired);
    RecordedState state;
    DateTime? since;
    switch (s.currentStatus) {
      case CurrentStatus.inside:
        if (basis == PresenceBasis.verified || (basis == null && hasCheckIn)) {
          state = RecordedState.checkedIn;
          since = s.openPresenceSince;
        } else if (basis == PresenceBasis.unverified) {
          state = RecordedState.unknown;
        } else if (s.isCalculated &&
            (basis == PresenceBasis.observed ||
                s.openPresenceSince != null ||
                s.firstObservedPresence != null)) {
          state = RecordedState.observedInside;
          since = s.openPresenceSince ?? s.firstObservedPresence;
        } else {
          state = RecordedState.unknown;
        }
      case CurrentStatus.outside:
        state = last != null
            ? RecordedState.checkedOut
            : RecordedState.notRecorded;
      case CurrentStatus.unknown:
        state = RecordedState.notRecorded;
    }
    if (review) {
      state = RecordedState.needsReview;
    } else if (state != RecordedState.observedInside &&
        state != RecordedState.checkedIn &&
        state != RecordedState.checkedOut) {
      final incomplete = s.isCalculated
          ? s.summaryStatus == SummaryStatus.incomplete
          : s.status == DailyStatus.incomplete;
      if (incomplete) state = RecordedState.incomplete;
    }

    final provisional =
        !s.isCalculated ||
        s.dayClosed != true ||
        s.summaryStatus == SummaryStatus.provisional ||
        s.summaryStatus == SummaryStatus.incomplete;
    return AttendanceFigures._(
      state: state,
      firstCheckIn: first == null ? null : formatClock12(first, timezone),
      latestCheckOut: last == null ? null : formatClock12(last, timezone),
      officeVerified: office,
      officeObserved: observedText,
      outsideTime: !hasCheckIn && s.breakSeconds == 0
          ? null
          : formatDurationHm(s.breakSeconds),
      provisional: provisional,
      sessionStart: since,
      firstObserved: !hasCheckIn && observedStart != null
          ? formatClock12(observedStart, timezone)
          : null,
      corrected: s.correctionModel != null,
      adminCorrectedOffice: s.correctionModel != null && adminPresence > 0
          ? formatDurationHm(adminPresence)
          : null,
      adminCorrectedOutside: s.correctionModel != null && adminBreak > 0
          ? formatDurationHm(adminBreak)
          : null,
    );
  }

  /// `Observed since 04:28 PM — not yet a confirmed check-in`.
  static String observedSinceLine(DateTime start, String timezone) =>
      'Observed since ${formatClock12(start, timezone)} — not yet a confirmed check-in';
}
