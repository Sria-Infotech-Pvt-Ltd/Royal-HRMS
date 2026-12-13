import '../../../core/utils/office_time.dart';
import '../../geofencing/domain/geofence_models.dart' show GeofenceEvent;
import 'attendance_event.dart';

/// How well an event is established. Only [verified] (a confirmed boundary crossing that is not flagged) counts as
/// verified time; [observed] (initial presence / reconciliation) is kept apart; [unverified] (flagged) counts nowhere.
enum EventGrade { verified, observed, unverified }

/// One event reduced to what the calculation needs.
class CalcEvent {
  const CalcEvent({
    required this.id,
    required this.isCheckIn,
    required this.detectedAt,
    required this.grade,
  });

  final String id;
  final bool isCheckIn;
  final DateTime detectedAt;
  final EventGrade grade;

  /// From a server event. A flagged event (any flag other than LATE_DELIVERY) is unverified.
  factory CalcEvent.fromServer(AttendanceEvent e) {
    final flagged =
        e.validationStatus == ValidationStatus.flagged ||
        e.validationFlags.any((f) => f != 'LATE_DELIVERY');
    return CalcEvent(
      id: e.id,
      isCheckIn: e.eventType == AttendanceEventType.checkIn,
      detectedAt: e.detectedAt.toUtc(),
      grade: flagged
          ? EventGrade.unverified
          : e.classification == EventClassification.boundaryTransition
          ? EventGrade.verified
          : EventGrade.observed,
    );
  }

  /// From an event recorded on THIS phone, or null for an unknown type/classification (never guessed).
  static CalcEvent? fromPhone(GeofenceEvent e) {
    if (e.type != 'CHECK_IN' && e.type != 'CHECK_OUT') return null;
    final grade = switch (e.classification) {
      'BOUNDARY_TRANSITION' => EventGrade.verified,
      'INITIAL_PRESENCE' || 'RECONCILIATION' => EventGrade.observed,
      _ => null,
    };
    if (grade == null) return null;
    return CalcEvent(
      id: e.id,
      isCheckIn: e.type == 'CHECK_IN',
      detectedAt: e.detectedAt.toUtc(),
      grade: grade,
    );
  }
}

enum LocalStatus { notRecorded, checkedIn, observedInside, checkedOut, unknown }

/// Result of [calculateLocalAttendance] for ONE office-local day. All durations are whole seconds; display floors to
/// whole minutes (`formatDurationHm`), the same rule on every screen.
class LocalAttendance {
  const LocalAttendance({
    required this.firstCheckIn,
    required this.firstObserved,
    required this.latestCheckOut,
    required this.completedOfficeSeconds,
    required this.observedSeconds,
    required this.completedOutsideSeconds,
    required this.openInsideSince,
    required this.openInsideGrade,
    required this.openInsideElapsedSeconds,
    required this.openOutsideSince,
    required this.openOutsideElapsedSeconds,
    required this.status,
    required this.live,
    required this.hasAttendance,
    required this.carriedIn,
    required this.eventIds,
  });

  /// First VERIFIED arrival of the date (a carried-over presence is not a check-in).
  final DateTime? firstCheckIn;

  /// First OBSERVED presence, for display only when there is no verified arrival.
  final DateTime? firstObserved;

  /// Latest VERIFIED departure.
  final DateTime? latestCheckOut;

  /// Sum of completed verified CHECK_IN -> CHECK_OUT intervals (open session excluded).
  final int completedOfficeSeconds;

  /// Completed presence involving observed events only; never merged into verified time.
  final int observedSeconds;

  /// COMPLETED outside time: CHECK_OUT -> next CHECK_IN strictly between verified presence of the date. The ongoing
  /// outside interval is NEVER part of it.
  final int completedOutsideSeconds;

  final DateTime? openInsideSince;
  final EventGrade? openInsideGrade;

  /// Elapsed of the open inside session at `now` (live today only), else 0.
  final int openInsideElapsedSeconds;

  /// Ongoing outside interval since the last verified check-out (live today only). Separate from every total.
  final DateTime? openOutsideSince;
  final int openOutsideElapsedSeconds;

  final LocalStatus status;

  /// `now` falls inside this date, so open intervals tick.
  final bool live;

  /// Any presence of the date (an event or a carried-over session): without it there is no outside time at all.
  final bool hasAttendance;

  /// Verified presence was carried into this date from the previous one.
  final bool carriedIn;

  /// Ids of the events that were used.
  final Set<String> eventIds;

  /// Office seconds including the provisional elapsed time of an open VERIFIED session.
  int get officeSeconds =>
      completedOfficeSeconds +
      (openInsideGrade == EventGrade.verified ? openInsideElapsedSeconds : 0);

  /// Observed seconds including an open OBSERVED session.
  int get observedTotalSeconds =>
      observedSeconds +
      (openInsideGrade == EventGrade.observed ? openInsideElapsedSeconds : 0);
}

/// The pure local attendance calculation (business rules of the owner):
///  - office time = sum of valid CHECK_IN -> CHECK_OUT intervals, plus the provisional elapsed time of the open session;
///  - outside time = sum of CHECK_OUT -> next CHECK_IN gaps strictly BETWEEN verified presence of the date: never before
///    the first check-in, never after the final check-out, never "calendar time minus office time";
///  - the ongoing outside interval is reported separately ([LocalAttendance.openOutsideSince]) and is never completed;
///  - a repeated CHECK_IN keeps the LATER entry and never bridges; an orphan CHECK_OUT is ignored;
///  - flagged (unverified) events never reach a verified total; observed time stays separate;
///  - presence carried over midnight ([carriedInVerified]) starts the date's window at 00:00;
///  - a date other than the one containing [now] never ticks (its open session is not counted).
/// Events are merged by immutable id: the FIRST occurrence in [events] wins, so pass server events before local ones.
LocalAttendance calculateLocalAttendance({
  required List<CalcEvent> events,
  required String dateKey,
  required String timezone,
  required DateTime now,
  bool carriedInVerified = false,
}) {
  final bounds = OfficeTime.dayBoundsUtc(dateKey, timezone);
  final nowUtc = now.toUtc();
  final live = !nowUtc.isBefore(bounds.start) && nowUtc.isBefore(bounds.end);
  // Events far in the future of `now` are not attendance yet.
  final horizon = nowUtc.add(const Duration(minutes: 5));

  final byId = <String, CalcEvent>{};
  for (final e in events) {
    byId.putIfAbsent(e.id, () => e);
  }
  final day =
      [
        for (final e in byId.values)
          if (!e.detectedAt.isBefore(bounds.start) &&
              e.detectedAt.isBefore(bounds.end) &&
              !e.detectedAt.isAfter(horizon))
            e,
      ]..sort((a, b) {
        final c = a.detectedAt.compareTo(b.detectedAt);
        return c != 0 ? c : a.id.compareTo(b.id);
      });

  DateTime? inSince;
  EventGrade? inGrade;
  if (carriedInVerified) {
    inSince = bounds.start;
    inGrade = EventGrade.verified;
  }
  DateTime?
  gapStart; // end of the last completed VERIFIED interval, while outside
  DateTime? lastOut; // last verified departure that closed a counted interval
  DateTime? firstCheckIn;
  DateTime? firstObserved;
  DateTime? latestCheckOut;
  var office = 0;
  var observed = 0;
  var outside = 0;
  var hadPresence = carriedInVerified;

  for (final e in day) {
    if (e.isCheckIn) {
      if (e.grade == EventGrade.verified) firstCheckIn ??= e.detectedAt;
      if (e.grade == EventGrade.observed) firstObserved ??= e.detectedAt;
      if (inSince != null) {
        // Repeated CHECK_IN without a CHECK_OUT: keep the later entry; the time between is never bridged.
        inSince = e.detectedAt;
        inGrade = e.grade;
        continue;
      }
      if (gapStart != null && e.grade == EventGrade.verified) {
        outside += e.detectedAt.difference(gapStart).inSeconds;
      }
      gapStart =
          null; // an unverified/observed return makes the gap unconfirmed: it is not counted
      lastOut = null;
      inSince = e.detectedAt;
      inGrade = e.grade;
      if (e.grade != EventGrade.unverified) hadPresence = true;
    } else {
      final start = inSince;
      if (start == null) continue; // orphan CHECK_OUT
      final secs = e.detectedAt.difference(start).inSeconds;
      final dur = secs < 0 ? 0 : secs;
      final g = inGrade!;
      if (g == EventGrade.unverified || e.grade == EventGrade.unverified) {
        gapStart = null;
        lastOut = null;
      } else if (g == EventGrade.verified && e.grade == EventGrade.verified) {
        office += dur;
        latestCheckOut = e.detectedAt;
        gapStart = e.detectedAt;
        lastOut = e.detectedAt;
      } else {
        observed += dur;
        if (e.grade == EventGrade.verified) {
          latestCheckOut = e.detectedAt;
          lastOut = e.detectedAt;
        } else {
          lastOut = null;
        }
        gapStart = null;
      }
      inSince = null;
      inGrade = null;
    }
  }

  var openElapsed = 0;
  int? openOutElapsed;
  DateTime? openOutSince;
  if (live) {
    if (inSince != null) {
      final d = nowUtc.difference(inSince).inSeconds;
      openElapsed = d < 0 ? 0 : d;
    } else if (lastOut != null && hadPresence) {
      openOutSince = lastOut;
      final d = nowUtc.difference(lastOut).inSeconds;
      openOutElapsed = d < 0 ? 0 : d;
    }
  }

  final status = inSince != null
      ? switch (inGrade!) {
          EventGrade.verified => LocalStatus.checkedIn,
          EventGrade.observed => LocalStatus.observedInside,
          EventGrade.unverified => LocalStatus.unknown,
        }
      : (latestCheckOut != null
            ? LocalStatus.checkedOut
            : (hadPresence ? LocalStatus.checkedOut : LocalStatus.notRecorded));

  return LocalAttendance(
    firstCheckIn: firstCheckIn,
    firstObserved: firstObserved,
    latestCheckOut: latestCheckOut,
    completedOfficeSeconds: office,
    observedSeconds: observed,
    completedOutsideSeconds: outside,
    openInsideSince: inSince,
    openInsideGrade: inGrade,
    openInsideElapsedSeconds: openElapsed,
    openOutsideSince: openOutSince,
    openOutsideElapsedSeconds: openOutElapsed ?? 0,
    status: status,
    live: live,
    hasAttendance: hadPresence,
    carriedIn: carriedInVerified,
    eventIds: {for (final e in day) e.id},
  );
}
