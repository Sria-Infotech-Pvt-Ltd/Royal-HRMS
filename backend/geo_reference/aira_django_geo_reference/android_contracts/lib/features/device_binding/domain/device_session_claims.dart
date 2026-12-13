/// Reads whether the persisted Firebase session already carries a device-scoped (`dev`) claim.
///
/// Used only for the offline policy: when the server cannot be reached, a session that already proves a device
/// authorization may continue; anything else never gets access.
abstract interface class DeviceSessionClaims {
  /// True when the current session's (cached, unexpired) ID token has a non-empty `dev` claim.
  /// Never throws; any problem (including being offline with an expired token) is `false`.
  Future<bool> hasValidDeviceClaim();
}
