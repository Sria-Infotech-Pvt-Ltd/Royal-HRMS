import 'dart:async';

import 'package:flutter/services.dart';

import '../../../core/diagnostics/session_diagnostics.dart';
import 'native_geofence_repository.dart';

/// [SessionDiagnostics] backed by the native bounded kv record (MethodChannel `geo_attendance/geofence`:
/// `recordDiagnostic`, `getDiagnostics`). Every failure is swallowed: diagnostics never affect auth or monitoring.
class NativeSessionDiagnostics implements SessionDiagnostics {
  NativeSessionDiagnostics({MethodChannel? channel, int Function()? nowMs})
    : _channel = channel ?? const MethodChannel(geofenceChannelName),
      _nowMs = nowMs ?? (() => DateTime.now().millisecondsSinceEpoch);

  final MethodChannel _channel;
  final int Function() _nowMs;

  @override
  void record(DiagnosticKind kind, String reason, DiagnosticSource source) {
    try {
      unawaited(
        _channel
            .invokeMethod<void>('recordDiagnostic', {
              'kind': kind.wire,
              'reason': sanitizeDiagnosticReason(reason),
              'source': source.wire,
            })
            .catchError((Object _) {}),
      );
    } catch (_) {
      // never propagate
    }
  }

  @override
  Future<List<DiagnosticEntry>> entries() async {
    try {
      final raw = await _channel.invokeMethod<List<Object?>>('getDiagnostics');
      final all = [
        for (final e in raw ?? const <Object?>[])
          if (e is Map)
            DiagnosticEntry(
              atMs: (e['atMs'] as num?)?.toInt() ?? 0,
              kind: '${e['kind']}',
              reason: sanitizeDiagnosticReason(e['reason'] as String?),
              source: '${e['source']}',
            ),
      ];
      return applyDiagnosticRetention(all, _nowMs());
    } catch (_) {
      return const [];
    }
  }
}
