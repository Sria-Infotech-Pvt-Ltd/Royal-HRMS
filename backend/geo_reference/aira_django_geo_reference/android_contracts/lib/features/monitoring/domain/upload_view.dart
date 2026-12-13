import '../../../core/utils/office_time.dart';
import '../../geofencing/domain/geofence_models.dart' show SyncStatus;

enum UploadTone { neutral, ok, caution, attention }

/// What the employee is told about delivery of THIS device's records. It describes the local queue and the last
/// server acknowledgement only; it never claims the attendance summary is up to date.
class UploadView {
  const UploadView({
    required this.headline,
    required this.tone,
    required this.detail,
    required this.recorded,
    required this.acknowledged,
  });

  final String headline;
  final UploadTone tone;

  /// The delivery sentence(s) (null when there is nothing to add).
  final String? detail;

  /// Records on this device (acknowledged + waiting + rejected). Null until the queue was read.
  final int? recorded;

  /// Records the server acknowledged.
  final int? acknowledged;
}

/// Authorization line of the background worker. No success timestamp: only an upload acknowledgement may carry one.
String? authLineFor(String? code) => switch (code) {
  null => null,
  'AUTHORIZED' => null,
  'NO_USER' ||
  'AUTH_EXPIRED' ||
  'TOKEN_REFRESH_FAILED' => 'Sign-in required to upload records.',
  'UID_MISMATCH' ||
  'PROJECT_MISMATCH' ||
  'ENVIRONMENT_MISMATCH' ||
  'SESSION_INVALIDATED' => 'This device session does not match your account.',
  'NETWORK_UNAVAILABLE' =>
    'Offline — authorization will be checked when connected.',
  'AUTHORIZATION_UNAVAILABLE' =>
    'Authorization could not be confirmed right now.',
  _ => 'Upload is not authorized for this account.',
};

String? deliveryLineFor(SyncStatus q, String? timezone) {
  final tz = timezone ?? 'Asia/Kolkata';
  final parts = <String>[];
  if (q.pending + q.inFlight > 0) {
    final n = q.pending + q.inFlight;
    parts.add(
      '$n ${n == 1 ? 'attendance record is' : 'attendance records are'} '
      '${q.syncing ? 'being synchronized' : 'pending'}',
    );
  }
  if (q.retryWait > 0) {
    final next = q.nextAttemptAt;
    parts.add(
      '${q.retryWait} will be retried'
      '${next != null ? ' after ${OfficeTime.formatDateTime(next, tz)}' : ''}',
    );
  }
  if (q.blockedAuth > 0) parts.add('${q.blockedAuth} waiting for sign-in');
  if (q.rejected > 0) {
    parts.add('${q.rejected} rejected by the server and kept for review');
  }
  if (parts.isEmpty && q.synced == 0) return null;
  final head = !q.transportAvailable
      ? 'Server upload is not enabled in this build.'
      : null;
  final last = q.lastSyncedAt;
  return [
    if (parts.isNotEmpty) '${parts.join(' · ')}.',
    ?head,
    // Only a valid server acknowledgement can set this; "delivered" is not proof of confirmed presence.
    if (last != null)
      'Last successful synchronization: ${OfficeTime.formatDateTime(last, tz)}.',
  ].join(' ');
}

/// Authorization + delivery sentences, as one line (null when neither has anything to say).
String? syncLineFor(SyncStatus? q, String? timezone) {
  if (q == null || !q.applicable) return null;
  final joined = [
    ?authLineFor(q.sessionCode),
    ?deliveryLineFor(q, timezone),
  ].join(' ');
  return joined.isEmpty ? null : joined;
}

UploadView describeUpload(SyncStatus? q, String? timezone) {
  if (q == null || !q.applicable) {
    return const UploadView(
      headline: 'Checking upload status…',
      tone: UploadTone.neutral,
      detail: null,
      recorded: null,
      acknowledged: null,
    );
  }
  final recorded = q.unsynced + q.synced + q.rejected;
  final auth = authLineFor(q.sessionCode);
  final String headline;
  final UploadTone tone;
  if (auth != null) {
    final offline = q.sessionCode == 'NETWORK_UNAVAILABLE';
    headline = switch (q.sessionCode) {
      'NETWORK_UNAVAILABLE' => 'Offline',
      'AUTHORIZATION_UNAVAILABLE' => 'Authorization unavailable',
      'NO_USER' ||
      'AUTH_EXPIRED' ||
      'TOKEN_REFRESH_FAILED' => 'Sign-in required',
      _ => 'Upload not authorized',
    };
    tone = offline || q.sessionCode == 'AUTHORIZATION_UNAVAILABLE'
        ? UploadTone.caution
        : UploadTone.attention;
  } else if (!q.transportAvailable) {
    headline = 'Upload disabled';
    tone = UploadTone.caution;
  } else if (q.rejected > 0) {
    headline = 'Records rejected';
    tone = UploadTone.attention;
  } else if (q.blockedAuth > 0) {
    headline = 'Waiting for sign-in';
    tone = UploadTone.attention;
  } else if (q.retryWait > 0) {
    headline = 'Retry scheduled';
    tone = UploadTone.caution;
  } else if (q.inFlight > 0) {
    headline = 'Uploading';
    tone = UploadTone.neutral;
  } else if (q.pending > 0) {
    headline = 'Waiting to upload';
    tone = UploadTone.caution;
  } else {
    headline = 'No pending uploads';
    tone = UploadTone.ok;
  }
  return UploadView(
    headline: headline,
    tone: tone,
    detail: syncLineFor(q, timezone),
    recorded: recorded,
    acknowledged: q.synced,
  );
}
