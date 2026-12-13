import '../../../core/errors/model_parse_exception.dart';
import '../../geofencing/domain/geofence_models.dart' show GeofenceTarget;
import '../../geofencing/domain/geofence_validators.dart'
    show defaultRadiusMeters, maxRadiusMeters, minRadiusMeters;

const String mainOfficeId = 'main';
const String defaultOfficeTimezone = 'Asia/Kolkata';
const double defaultOfficeRadiusMeters = defaultRadiusMeters;

/// office/main — the single MVP office. Distinct from [GeofenceTarget], the
/// bare circle the native layer monitors; use [toGeofenceTarget] to convert.
class OfficeConfig {
  OfficeConfig({
    required this.name,
    required this.latitude,
    required this.longitude,
    required this.radiusMeters,
    required this.timezone,
    required this.configVersion,
    required this.isActive,
    required DateTime createdAt,
    required DateTime updatedAt,
    required this.updatedBy,
  }) : createdAt = createdAt.toUtc(),
       updatedAt = updatedAt.toUtc() {
    final problem = validate(
      name: name,
      latitude: latitude,
      longitude: longitude,
      radiusMeters: radiusMeters,
      timezone: timezone,
      configVersion: configVersion,
    );
    if (problem != null) {
      throw ModelParseException('OfficeConfig', problem.$1, problem.$2);
    }
  }

  final String name;
  final double latitude;
  final double longitude;
  final double radiusMeters;
  final String timezone;
  final int configVersion;
  final bool isActive;
  final DateTime createdAt; // UTC
  final DateTime updatedAt; // UTC
  final String updatedBy;

  /// Returns (field, message) for the first problem, or null when valid.
  static (String, String)? validate({
    required String name,
    required double latitude,
    required double longitude,
    required double radiusMeters,
    required String timezone,
    required int configVersion,
  }) {
    if (name.trim().isEmpty) return ('name', 'must not be empty');
    if (latitude.isNaN || latitude < -90 || latitude > 90) {
      return ('latitude', 'must be between -90 and 90');
    }
    if (longitude.isNaN || longitude < -180 || longitude > 180) {
      return ('longitude', 'must be between -180 and 180');
    }
    if (radiusMeters.isNaN ||
        radiusMeters < minRadiusMeters ||
        radiusMeters > maxRadiusMeters) {
      return (
        'radiusMeters',
        'must be between ${minRadiusMeters.toInt()} and ${maxRadiusMeters.toInt()}',
      );
    }
    if (timezone.trim().isEmpty) return ('timezone', 'must not be empty');
    if (configVersion < 1) return ('configVersion', 'must be >= 1');
    return null;
  }

  GeofenceTarget toGeofenceTarget() => GeofenceTarget(
    latitude: latitude,
    longitude: longitude,
    radiusMeters: radiusMeters,
  );

  @override
  bool operator ==(Object other) =>
      other is OfficeConfig &&
      other.name == name &&
      other.latitude == latitude &&
      other.longitude == longitude &&
      other.radiusMeters == radiusMeters &&
      other.timezone == timezone &&
      other.configVersion == configVersion &&
      other.isActive == isActive &&
      other.createdAt == createdAt &&
      other.updatedAt == updatedAt &&
      other.updatedBy == updatedBy;

  @override
  int get hashCode => Object.hash(
    name,
    latitude,
    longitude,
    radiusMeters,
    timezone,
    configVersion,
    isActive,
    createdAt,
    updatedAt,
    updatedBy,
  );
}
