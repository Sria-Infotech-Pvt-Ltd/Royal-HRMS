import '../../../core/errors/app_failure.dart';
import '../../../core/result/result.dart';

/// Administrator correction models of docs/architecture/attendance_correction.md. Pure data: Flutter never computes a
/// corrected total, it only carries the backend's preview / summary values to the screen.

enum CorrectionAction {
  addEvent('ADD_EVENT', 'Add missing event'),
  correctTime('CORRECT_TIME', 'Correct event time'),
  excludeEvent('EXCLUDE_EVENT', 'Exclude event'),
  acknowledge('ACKNOWLEDGE', 'Acknowledge review'),
  reverse('REVERSE', 'Reverse correction');

  const CorrectionAction(this.wire, this.label);
  final String wire;
  final String label;

  static CorrectionAction? fromWire(String? w) {
    for (final a in values) {
      if (a.wire == w) return a;
    }
    return null;
  }
}

enum ReviewState {
  none('NONE', 'No review'),
  open('OPEN', 'Open'),
  acknowledged('ACKNOWLEDGED', 'Acknowledged'),
  resolved('RESOLVED', 'Resolved'),
  reopened('REOPENED', 'Reopened');

  const ReviewState(this.wire, this.label);
  final String wire;
  final String label;

  static ReviewState? fromWire(String? w) {
    for (final s in values) {
      if (s.wire == w) return s;
    }
    return null;
  }
}

/// Employee-safe correction entry embedded in `daily_attendance.corrections` (no admin identity, no internal data).
class DailyCorrectionEntry {
  const DailyCorrectionEntry({
    required this.id,
    required this.action,
    required this.reason,
    this.effectiveAt,
    this.originalAt,
    this.createdAt,
    this.reversed = false,
  });

  final String id;
  final CorrectionAction action;
  final String reason;
  final DateTime? effectiveAt;
  final DateTime? originalAt;
  final DateTime? createdAt;
  final bool reversed;

  @override
  bool operator ==(Object other) =>
      other is DailyCorrectionEntry &&
      other.id == id &&
      other.action == action &&
      other.reason == reason &&
      other.effectiveAt == effectiveAt &&
      other.originalAt == originalAt &&
      other.createdAt == createdAt &&
      other.reversed == reversed;

  @override
  int get hashCode => Object.hash(
    id,
    action,
    reason,
    effectiveAt,
    originalAt,
    createdAt,
    reversed,
  );
}

enum TimelineOrigin { automatic, adminAdded }

enum TimelineState { effective, excluded, timeCorrected }

enum TimelineGrade { verified, observed, unverified, admin }

/// One timeline item returned by the preview.
class CorrectionTimelineItem {
  const CorrectionTimelineItem({
    required this.id,
    required this.isCheckIn,
    required this.at,
    required this.origin,
    required this.state,
    required this.grade,
    this.effectiveAt,
  });

  final String id;
  final bool isCheckIn;

  /// The original detection time (admin-added: the time the administrator provided).
  final DateTime at;

  /// The corrected time, for a time-corrected event.
  final DateTime? effectiveAt;
  final TimelineOrigin origin;
  final TimelineState state;
  final TimelineGrade grade;
}

/// The backend's summary view for one date (preview and apply results). Display only.
class CorrectionSummaryView {
  const CorrectionSummaryView({
    this.status,
    this.reviewRequired = false,
    this.reviewReasons = const [],
    this.reviewState,
    this.firstCheckIn,
    this.latestCheckOut,
    this.presenceSeconds = 0,
    this.observedPresenceSeconds = 0,
    this.unverifiedPresenceSeconds = 0,
    this.adminCorrectedPresenceSeconds = 0,
    this.confirmedBreakSeconds = 0,
    this.adminCorrectedBreakSeconds = 0,
    this.unconfirmedOutsideSeconds = 0,
  });

  final String? status;
  final bool reviewRequired;
  final List<String> reviewReasons;
  final ReviewState? reviewState;
  final DateTime? firstCheckIn;
  final DateTime? latestCheckOut;
  final int presenceSeconds;
  final int observedPresenceSeconds;
  final int unverifiedPresenceSeconds;
  final int adminCorrectedPresenceSeconds;
  final int confirmedBreakSeconds;
  final int adminCorrectedBreakSeconds;
  final int unconfirmedOutsideSeconds;
}

/// What the administrator asks for. [toPayload] is the callable `payload` (no basis revision, no request id).
class CorrectionRequest {
  const CorrectionRequest({
    required this.action,
    required this.employeeUid,
    required this.date,
    required this.reason,
    this.eventType,
    this.effectiveAt,
    this.targetEventId,
    this.targetCorrectionId,
  });

  final CorrectionAction action;
  final String employeeUid;

  /// Office-local date the administrator is reviewing.
  final String date;
  final String reason;

  /// `CHECK_IN` / `CHECK_OUT` (ADD_EVENT only).
  final String? eventType;
  final DateTime? effectiveAt;
  final String? targetEventId;

  /// REVERSE: the correction to reverse.
  final String? targetCorrectionId;

  Map<String, Object?> toPayload() => {
    'employeeUid': employeeUid,
    'date': date,
    'action': action.wire,
    'eventType': ?eventType,
    if (effectiveAt != null)
      'effectiveAtMs': effectiveAt!.toUtc().millisecondsSinceEpoch,
    'targetEventId': ?targetEventId,
    'targetCorrectionId': ?targetCorrectionId,
    'reason': reason,
  };
}

class CorrectionWarning {
  const CorrectionWarning({required this.code, required this.message});
  final String code;
  final String message;
}

class CorrectionPreview {
  const CorrectionPreview({
    required this.basisRevision,
    required this.affectedDates,
    required this.original,
    required this.proposed,
    required this.originalTimeline,
    required this.proposedTimeline,
    required this.remainingReviewReasons,
    required this.warnings,
  });

  final String basisRevision;
  final List<String> affectedDates;
  final Map<String, CorrectionSummaryView> original;
  final Map<String, CorrectionSummaryView> proposed;
  final List<CorrectionTimelineItem> originalTimeline;
  final List<CorrectionTimelineItem> proposedTimeline;
  final Map<String, List<String>> remainingReviewReasons;
  final List<CorrectionWarning> warnings;
}

class CorrectionResult {
  const CorrectionResult({
    required this.correctionId,
    required this.affectedDates,
    required this.alreadyApplied,
    this.summaries = const {},
  });

  final String correctionId;
  final List<String> affectedDates;
  final bool alreadyApplied;
  final Map<String, CorrectionSummaryView> summaries;
}

/// One record of `attendance_corrections` as the administrator reads it.
class CorrectionRecord {
  const CorrectionRecord({
    required this.id,
    required this.action,
    required this.primaryDate,
    required this.dateKeys,
    required this.reason,
    this.targetEventId,
    this.targetCorrectionId,
    this.eventType,
    this.effectiveAt,
    this.originalType,
    this.originalDetectedAt,
    this.originalGrade,
    this.adminName,
    this.createdAt,
  });

  final String id;
  final CorrectionAction action;
  final String primaryDate;
  final List<String> dateKeys;
  final String reason;
  final String? targetEventId;
  final String? targetCorrectionId;
  final String? eventType;
  final DateTime? effectiveAt;
  final String? originalType;
  final DateTime? originalDetectedAt;
  final String? originalGrade;
  final String? adminName;
  final DateTime? createdAt;

  /// Effective id of the event an ADD_EVENT record created.
  String get addedEventId => 'corr:$id';
}

/// Administrator correction access. Preview writes nothing; apply sends the previewed payload, its basis revision and a
/// stable request id (the same id for a retry of the same confirmation).
abstract interface class AttendanceCorrectionRepository {
  Future<Result<CorrectionPreview>> preview(CorrectionRequest request);

  Future<Result<CorrectionResult>> apply({
    required CorrectionRequest request,
    required String basisRevision,
    required String requestId,
  });

  /// Correction records touching [date] of [employeeUid], oldest first (bounded).
  Future<Result<List<CorrectionRecord>>> loadCorrections({
    required String employeeUid,
    required String date,
  });
}

// ---------------------------------------------------------------- failures

/// Stable backend reason carried by a failure from the correction callables (`category/REASON`), or null.
String? correctionReasonOf(AppFailure f) {
  final i = f.code.indexOf('/');
  return i < 0 ? null : f.code.substring(i + 1);
}

bool isOfflineFailure(AppFailure f) =>
    f.category == FailureCategory.network ||
    f.category == FailureCategory.timeout;

/// A stale preview: the data changed since it was reviewed. The administrator can preview again.
bool isStalePreview(AppFailure f) => correctionReasonOf(f) == 'STALE_PREVIEW';

/// Clear, safe wording for a failure of a correction callable.
String correctionFailureMessage(AppFailure f) {
  if (isOfflineFailure(f)) {
    return 'You appear to be offline or the server is unreachable. Nothing was changed by this screen. '
        'Check your connection and retry; the same confirmation is safe to retry.';
  }
  final reason = correctionReasonOf(f) ?? '';
  if (reason.startsWith('INVALID_')) {
    return 'Some of the entered information is not valid. Check it and try again.';
  }
  return switch (reason) {
    'NOT_ADMIN' => 'Only an active administrator can correct attendance.',
    'REASON_REQUIRED' => 'A reason of 3 to 300 characters is required.',
    'STALE_PREVIEW' =>
      'The attendance changed after this preview was prepared (for example a late record arrived or another '
          'administrator made a change). Review the updated preview before confirming.',
    'CONFLICTING_CORRECTION' =>
      'Another active correction already covers this event. Reverse it first or choose a different event.',
    'DEPENDENT_CORRECTION' =>
      'Other corrections depend on this one. Reverse those first.',
    'ALREADY_REVERSED' => 'This correction has already been reversed.',
    'NOT_REVERSIBLE' => 'This record cannot be reversed.',
    'FUTURE_TIME' => 'The time cannot be in the future.',
    'TIME_TOO_OLD' => 'The time is too far in the past to correct.',
    'INELIGIBLE_PERIOD' =>
      'The employee was not eligible for attendance at that time.',
    'TARGET_NOT_FOUND' => 'The selected event or correction no longer exists.',
    'EMPLOYEE_MISMATCH' => 'That record belongs to a different employee.',
    'REQUEST_ID_REUSED' =>
      'This confirmation conflicts with an earlier one. Start the correction again.',
    'NOT_REVIEWABLE' => 'This day has nothing to acknowledge.',
    _ =>
      f.category == FailureCategory.authorization
          ? 'You do not have permission to do that.'
          : 'The correction could not be completed. Please try again.',
  };
}

// ---------------------------------------------------------------- display derivation

/// Display-only status of an administrator correction record: reversed when a REVERSE record targets it.
enum CorrectionRecordStatus { active, reversed, notApplicable }

Map<String, CorrectionRecordStatus> correctionStatuses(
  List<CorrectionRecord> records,
) {
  final reversed = {
    for (final r in records)
      if (r.action == CorrectionAction.reverse && r.targetCorrectionId != null)
        r.targetCorrectionId!,
  };
  return {
    for (final r in records)
      r.id: switch (r.action) {
        CorrectionAction.acknowledge ||
        CorrectionAction.reverse => CorrectionRecordStatus.notApplicable,
        _ =>
          reversed.contains(r.id)
              ? CorrectionRecordStatus.reversed
              : CorrectionRecordStatus.active,
      },
  };
}

// ---------------------------------------------------------------- validation

const correctionReasonMinLength = 3;
const correctionReasonMaxLength = 300;

/// `null` when [reason] (trimmed) is 3-300 characters, else the message to show.
String? validateCorrectionReason(String reason) {
  final n = reason.trim().length;
  if (n < correctionReasonMinLength) {
    return 'Enter a reason of at least $correctionReasonMinLength characters.';
  }
  if (n > correctionReasonMaxLength) {
    return 'The reason can be at most $correctionReasonMaxLength characters.';
  }
  return null;
}
