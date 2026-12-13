import 'package:equatable/equatable.dart';

import 'office_config.dart';

/// The office form as typed: raw text for the numeric fields so partially
/// entered values are preserved. Validate with `OfficeValidation`.
class OfficeDraft extends Equatable {
  const OfficeDraft({
    required this.name,
    required this.latitude,
    required this.longitude,
    required this.radius,
    required this.isActive,
    required this.timezone,
  });

  /// A new office: nothing selected yet (no fabricated coordinates), the
  /// default radius, active, and the fixed MVP timezone.
  const OfficeDraft.empty()
    : name = '',
      latitude = '',
      longitude = '',
      radius = '150',
      isActive = true,
      timezone = defaultOfficeTimezone;

  factory OfficeDraft.fromConfig(OfficeConfig c) => OfficeDraft(
    name: c.name,
    latitude: _fmt(c.latitude),
    longitude: _fmt(c.longitude),
    radius: _fmtRadius(c.radiusMeters),
    isActive: c.isActive,
    timezone: c.timezone,
  );

  final String name;
  final String latitude;
  final String longitude;
  final String radius;
  final bool isActive;
  final String timezone;

  static String formatCoordinate(double v) => _fmt(v);

  static String _fmt(double v) => v.toStringAsFixed(6);
  static String _fmtRadius(double v) =>
      v == v.roundToDouble() ? v.toStringAsFixed(0) : v.toString();

  OfficeDraft copyWith({
    String? name,
    String? latitude,
    String? longitude,
    String? radius,
    bool? isActive,
    String? timezone,
  }) => OfficeDraft(
    name: name ?? this.name,
    latitude: latitude ?? this.latitude,
    longitude: longitude ?? this.longitude,
    radius: radius ?? this.radius,
    isActive: isActive ?? this.isActive,
    timezone: timezone ?? this.timezone,
  );

  @override
  List<Object?> get props => [
    name,
    latitude,
    longitude,
    radius,
    isActive,
    timezone,
  ];
}

/// Validated values to persist. Carries no actor, timestamp or version: those
/// are derived by the data layer (session, server clock, transaction).
class OfficeInput extends Equatable {
  const OfficeInput({
    required this.name,
    required this.latitude,
    required this.longitude,
    required this.radiusMeters,
    required this.isActive,
    required this.timezone,
  });

  final String name;
  final double latitude;
  final double longitude;
  final double radiusMeters;
  final bool isActive;
  final String timezone;

  /// True when saving would not change the stored configuration.
  bool matches(OfficeConfig c) =>
      c.name == name &&
      c.latitude == latitude &&
      c.longitude == longitude &&
      c.radiusMeters == radiusMeters &&
      c.isActive == isActive &&
      c.timezone == timezone;

  @override
  List<Object?> get props => [
    name,
    latitude,
    longitude,
    radiusMeters,
    isActive,
    timezone,
  ];
}
