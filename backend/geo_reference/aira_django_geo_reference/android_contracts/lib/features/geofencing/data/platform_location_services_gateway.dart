import 'package:flutter/services.dart';

import '../domain/location_services_gateway.dart';

/// Native implementation over the `geo_attendance/location_services` MethodChannel (LocationManager + Play Services
/// SettingsClient resolution dialog). Any platform failure maps to a safe value, never an exception.
class PlatformLocationServicesGateway implements LocationServicesGateway {
  PlatformLocationServicesGateway({MethodChannel? channel})
    : _channel = channel ?? const MethodChannel(channelName);

  static const channelName = 'geo_attendance/location_services';
  final MethodChannel _channel;

  @override
  Future<bool> isEnabled() async {
    try {
      return await _channel.invokeMethod<bool>('isEnabled') ?? false;
    } on PlatformException {
      return false;
    } on MissingPluginException {
      return false;
    }
  }

  @override
  Future<LocationResolutionResult> requestEnable() async {
    try {
      final r = await _channel.invokeMethod<String>('requestEnable');
      return switch (r) {
        'enabled' => LocationResolutionResult.enabled,
        'declined' => LocationResolutionResult.declined,
        _ => LocationResolutionResult.unavailable,
      };
    } on PlatformException {
      return LocationResolutionResult.unavailable;
    } on MissingPluginException {
      return LocationResolutionResult.unavailable;
    }
  }

  @override
  Future<void> openSettings() async {
    try {
      await _channel.invokeMethod<void>('openSettings');
    } on PlatformException {
      // Nothing more can be done; the caller keeps showing guidance.
    } on MissingPluginException {
      // Same.
    }
  }
}
