import '../../../core/result/result.dart';
import 'office_config.dart';
import 'office_draft.dart';

/// The single office, `office/main`. The acting administrator is derived from
/// the authenticated session by the implementation, never passed in.
abstract interface class OfficeRepository {
  /// The server-confirmed office. `Success(null)` means "not configured yet"
  /// (an expected state, not an error). An invalid stored document is a failure.
  Future<Result<OfficeConfig?>> fetchOffice();

  /// Server-confirmed changes (cache-sourced snapshots are never emitted).
  Stream<Result<OfficeConfig?>> watchOffice();

  /// Creates the office with configVersion 1. Fails with a conflict if it
  /// already exists. Requires the network; never queued offline.
  Future<Result<OfficeConfig>> createOffice(OfficeInput input);

  /// Updates the office only if the server is still at [expectedVersion]
  /// (otherwise a conflict failure). Increments the version by exactly one;
  /// an unchanged input writes nothing. Returns the server-confirmed document.
  Future<Result<OfficeConfig>> updateOffice(
    OfficeInput input, {
    required int expectedVersion,
  });
}
