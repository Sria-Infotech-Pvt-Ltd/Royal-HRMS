import '../../../core/errors/model_parse_exception.dart';
import '../../../core/firebase/firestore_field_reader.dart';
import '../domain/attendance_correction.dart';

/// Parsing of the correction callables' responses and of `attendance_corrections` documents. Lenient about optional
/// fields, strict about the few that carry meaning (basis revision, correction id).
abstract final class CorrectionWire {
  static DateTime? _ms(Object? v) => v is num
      ? DateTime.fromMillisecondsSinceEpoch(v.toInt(), isUtc: true)
      : null;

  static int _int(Object? v) => v is num ? v.toInt() : 0;

  static List<String> _strings(Object? v) => v is List
      ? [
          for (final e in v)
            if (e is String) e,
        ]
      : const [];

  static CorrectionSummaryView summary(Object? raw) {
    final m = raw is Map ? raw : const {};
    return CorrectionSummaryView(
      status: m['status'] as String?,
      reviewRequired: m['reviewRequired'] == true,
      reviewReasons: _strings(m['reviewReasons']),
      reviewState: ReviewState.fromWire(m['reviewState'] as String?),
      firstCheckIn: _ms(m['firstCheckInMs']),
      latestCheckOut: _ms(m['latestCheckOutMs']),
      presenceSeconds: _int(m['presenceSeconds']),
      observedPresenceSeconds: _int(m['observedPresenceSeconds']),
      unverifiedPresenceSeconds: _int(m['unverifiedPresenceSeconds']),
      adminCorrectedPresenceSeconds: _int(m['adminCorrectedPresenceSeconds']),
      confirmedBreakSeconds: _int(m['confirmedBreakSeconds']),
      adminCorrectedBreakSeconds: _int(m['adminCorrectedBreakSeconds']),
      unconfirmedOutsideSeconds: _int(m['unconfirmedOutsideSeconds']),
    );
  }

  static Map<String, CorrectionSummaryView> _byDate(Object? raw) {
    final by = raw is Map && raw['byDate'] is Map ? raw['byDate'] as Map : raw;
    if (by is! Map) return const {};
    return {for (final e in by.entries) '${e.key}': summary(e.value)};
  }

  static List<CorrectionTimelineItem> timeline(Object? raw) {
    final items = <Object?>[];
    if (raw is List) {
      items.addAll(raw);
    } else if (raw is Map) {
      for (final v in raw.values) {
        if (v is List) items.addAll(v);
      }
    }
    final out = <CorrectionTimelineItem>[];
    for (final i in items) {
      if (i is! Map) continue;
      final id = i['id'];
      final at = _ms(i['atMs']);
      if (id is! String || at == null) continue;
      out.add(
        CorrectionTimelineItem(
          id: id,
          isCheckIn: i['type'] != 'CHECK_OUT',
          at: at,
          effectiveAt: _ms(i['effectiveAtMs']),
          origin: i['origin'] == 'ADMIN_ADDED'
              ? TimelineOrigin.adminAdded
              : TimelineOrigin.automatic,
          state: switch (i['state']) {
            'EXCLUDED' => TimelineState.excluded,
            'TIME_CORRECTED' => TimelineState.timeCorrected,
            _ => TimelineState.effective,
          },
          grade: switch (i['grade']) {
            'VERIFIED' => TimelineGrade.verified,
            'OBSERVED' => TimelineGrade.observed,
            'ADMIN' => TimelineGrade.admin,
            _ => TimelineGrade.unverified,
          },
        ),
      );
    }
    return out;
  }

  /// Throws [ModelParseException] when the response has no basis revision.
  static CorrectionPreview preview(Map<String, Object?> d) {
    final basis = d['basisRevision'];
    if (basis is! String || basis.isEmpty) {
      throw ModelParseException(
        'CorrectionPreview',
        'basisRevision',
        'missing',
      );
    }
    final remaining = <String, List<String>>{};
    final rr = d['remainingReviewReasons'];
    if (rr is Map) {
      for (final e in rr.entries) {
        remaining['${e.key}'] = _strings(e.value);
      }
    }
    return CorrectionPreview(
      basisRevision: basis,
      affectedDates: _strings(d['affectedDates']),
      original: _byDate(d['original']),
      proposed: _byDate(d['proposed']),
      originalTimeline: timeline(d['originalTimeline']),
      proposedTimeline: timeline(d['proposedTimeline']),
      remainingReviewReasons: remaining,
      warnings: [
        for (final w
            in (d['warnings'] is List ? d['warnings'] as List : const []))
          if (w is Map)
            CorrectionWarning(
              code: '${w['code'] ?? ''}',
              message: '${w['message'] ?? ''}',
            ),
      ],
    );
  }

  static CorrectionResult result(Map<String, Object?> d) {
    final id = d['correctionId'];
    if (id is! String || id.isEmpty) {
      throw ModelParseException('CorrectionResult', 'correctionId', 'missing');
    }
    return CorrectionResult(
      correctionId: id,
      affectedDates: _strings(d['affectedDates']),
      alreadyApplied: d['alreadyApplied'] == true,
      summaries: _byDate(d['summaries']),
    );
  }

  /// `attendance_corrections/{id}`.
  static CorrectionRecord record(String id, Map<String, Object?> map) {
    final r = FieldReader('AttendanceCorrection', map);
    final original = r.optionalMap('original');
    final action = CorrectionAction.fromWire(r.string('action'));
    if (action == null) {
      throw ModelParseException(
        'AttendanceCorrection',
        'action',
        'unknown value',
      );
    }
    return CorrectionRecord(
      id: id,
      action: action,
      primaryDate: r.string('primaryDate'),
      dateKeys: r.optionalStringList('dateKeys') ?? const [],
      reason: r.string('reason'),
      targetEventId: r.optionalString('targetEventId'),
      targetCorrectionId: r.optionalString('targetCorrectionId'),
      eventType: r.optionalString('eventType'),
      effectiveAt: r.optionalTimestamp('effectiveAt'),
      originalType: original?.optionalString('type'),
      originalDetectedAt: original?.optionalTimestamp('detectedAt'),
      originalGrade: original?.optionalString('grade'),
      adminName: r.optionalString('adminName'),
      createdAt: r.optionalTimestamp('createdAt'),
    );
  }
}
