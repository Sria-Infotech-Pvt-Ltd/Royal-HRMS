import 'dart:math' as math;

const double defaultRadiusMeters = 150;
const double minRadiusMeters = 50;
const double maxRadiusMeters = 5000;

/// Returns an error message, or null when valid.
String? validateLatitude(String? input) {
  final v = double.tryParse((input ?? '').trim());
  if (v == null || v.isNaN || v.isInfinite) return 'Enter a valid latitude';
  if (v < -90 || v > 90) return 'Latitude must be between -90 and 90';
  return null;
}

String? validateLongitude(String? input) {
  final v = double.tryParse((input ?? '').trim());
  if (v == null || v.isNaN || v.isInfinite) return 'Enter a valid longitude';
  if (v < -180 || v > 180) return 'Longitude must be between -180 and 180';
  return null;
}

/// Android recommends >= 100 m for reliable geofencing; 50 m is the lab minimum.
String? validateRadius(String? input) {
  final v = double.tryParse((input ?? '').trim());
  if (v == null || v.isNaN || v.isInfinite) return 'Enter a valid radius';
  if (v < minRadiusMeters || v > maxRadiusMeters) {
    return 'Radius must be between ${minRadiusMeters.toInt()} and '
        '${maxRadiusMeters.toInt()} m';
  }
  return null;
}

/// Great-circle distance in meters (haversine).
double distanceMeters(double lat1, double lng1, double lat2, double lng2) {
  const earth = 6371000.0;
  double rad(double d) => d * math.pi / 180;
  final dLat = rad(lat2 - lat1);
  final dLng = rad(lng2 - lng1);
  final a =
      math.pow(math.sin(dLat / 2), 2) +
      math.cos(rad(lat1)) *
          math.cos(rad(lat2)) *
          math.pow(math.sin(dLng / 2), 2);
  return 2 * earth * math.asin(math.min(1, math.sqrt(a)));
}
