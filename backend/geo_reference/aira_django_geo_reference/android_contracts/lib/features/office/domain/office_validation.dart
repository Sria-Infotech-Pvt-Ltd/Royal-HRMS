import 'package:equatable/equatable.dart';

import '../../geofencing/domain/geofence_validators.dart';
import 'office_config.dart';
import 'office_draft.dart';

class OfficeFieldErrors extends Equatable {
  const OfficeFieldErrors({
    this.name,
    this.latitude,
    this.longitude,
    this.radius,
    this.timezone,
  });

  static const none = OfficeFieldErrors();

  final String? name;
  final String? latitude;
  final String? longitude;
  final String? radius;
  final String? timezone;

  bool get isEmpty =>
      name == null &&
      latitude == null &&
      longitude == null &&
      radius == null &&
      timezone == null;

  @override
  List<Object?> get props => [name, latitude, longitude, radius, timezone];
}

/// Office form rules. They mirror the Firestore rules (name 1..100 chars,
/// latitude/longitude ranges, radius 50..5000) so invalid data is never sent;
/// the rules remain the real authorization/validation boundary.
abstract final class OfficeValidation {
  static const maxNameLength = 100;
  static const smallRadiusAdvisoryBelow = 100.0;

  static OfficeFieldErrors validate(OfficeDraft d) => OfficeFieldErrors(
    name: _name(d.name),
    latitude: validateLatitude(d.latitude),
    longitude: validateLongitude(d.longitude),
    radius: validateRadius(d.radius),
    timezone: d.timezone == defaultOfficeTimezone
        ? null
        : 'Timezone must be $defaultOfficeTimezone.',
  );

  static String? _name(String raw) {
    final name = raw.trim();
    if (name.isEmpty) return 'Enter the office name.';
    if (name.length > maxNameLength) {
      return 'Office name must be $maxNameLength characters or fewer.';
    }
    return null;
  }

  /// The values to persist, or null when the draft is invalid.
  static OfficeInput? toInput(OfficeDraft d) {
    if (!validate(d).isEmpty) return null;
    return OfficeInput(
      name: d.name.trim(),
      latitude: double.parse(d.latitude.trim()),
      longitude: double.parse(d.longitude.trim()),
      radiusMeters: double.parse(d.radius.trim()),
      isActive: d.isActive,
      timezone: d.timezone,
    );
  }

  /// The selected point if both coordinates are valid numbers in range.
  static ({double latitude, double longitude})? point(OfficeDraft d) {
    if (validateLatitude(d.latitude) != null ||
        validateLongitude(d.longitude) != null) {
      return null;
    }
    return (
      latitude: double.parse(d.latitude.trim()),
      longitude: double.parse(d.longitude.trim()),
    );
  }

  /// The radius if valid, else null.
  static double? radius(OfficeDraft d) =>
      validateRadius(d.radius) == null ? double.parse(d.radius.trim()) : null;

  /// Advisory only: no radius guarantees accurate attendance.
  static String? radiusAdvisory(double? radius) =>
      radius != null && radius < smallRadiusAdvisoryBelow
      ? 'Small radii can be unreliable with background GPS. Android may '
            'detect entry and exit late or miss them near the boundary.'
      : null;
}
