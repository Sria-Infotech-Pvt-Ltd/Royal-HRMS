import '../../../core/result/result.dart';
import '../../geofencing/domain/geofence_models.dart' show LocationFix;

/// One-shot device location for placing the office. Never continuous
/// tracking, never a cached fix presented as current, no background
/// permission. Failure codes: `permission/foreground_denied`,
/// `permission/foreground_permanently_denied`,
/// `locationUnavailable/services_disabled`, `timeout/location`.
abstract interface class OfficeLocationProvider {
  Future<Result<LocationFix>> currentLocation();
  Future<void> openSettings();
}
