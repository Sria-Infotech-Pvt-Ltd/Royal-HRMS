import 'dart:async';

import 'package:flutter/material.dart';

import '../../../../core/theme/app_theme.dart';
import '../../../../core/widgets/glass_card.dart';
import '../../../../core/widgets/status_pill.dart';
import '../../domain/device_auth_service.dart';
import '../../domain/device_models.dart';
import '../widgets/device_format.dart';
import '../widgets/reason_dialog.dart';

/// Shown instead of every employee screen while the signed-in phone is not the registered device.
/// Exposes only: request a device change, check status, back to login.
class DeviceRestrictedPage extends StatefulWidget {
  const DeviceRestrictedPage({
    super.key,
    required this.info,
    required this.service,
    required this.onCheckAgain,
    required this.onBackToLogin,
  });

  final RestrictedDeviceInfo info;
  final DeviceAuthService service;

  /// Approved request: re-run the device check (AuthDeviceRequestRefresh).
  final VoidCallback onCheckAgain;
  final VoidCallback onBackToLogin;

  static const title = 'Device not registered';
  static const message =
      'Your account is already registered with another device. Only your registered device can access Geo Attendance.';
  static const enrollmentRequiredMessage =
      'Your device access was removed. Ask your administrator to enroll this phone.';
  static const enrollmentCodeMessage =
      'Enter the enrollment code from your administrator to register this phone.';
  static const invalidCodeMessage =
      'That code is not valid or has expired. Ask your administrator for a new code.';
  static const inconsistentMessage =
      'Your device registration needs administrator attention. Please contact your administrator.';
  static const unknownMessage =
      'This phone cannot access Geo Attendance right now. Please contact your administrator.';
  static const enrollmentClosedMessage =
      'Device enrollment is not open for your account. Ask your administrator to enroll this phone.';

  @override
  State<DeviceRestrictedPage> createState() => _DeviceRestrictedPageState();
}

class _DeviceRestrictedPageState extends State<DeviceRestrictedPage> {
  DeviceChangeRequestView? _request;
  bool _busy = false;
  String? _error;
  bool _disposed = false;
  final _code = TextEditingController();
  String? _codeError;

  bool get _codeFlow =>
      widget.info.reason == DeviceRestrictionReason.enrollmentCodeRequired ||
      widget.info.reason == DeviceRestrictionReason.enrollmentCodeInvalid;

  @override
  void initState() {
    super.initState();
    _request = widget.info.pendingRequest;
    if (widget.info.reason == DeviceRestrictionReason.enrollmentCodeInvalid) {
      _codeError = DeviceRestrictedPage.invalidCodeMessage;
    }
    if (_request == null && !_codeFlow) unawaited(_refresh(silent: true));
  }

  @override
  void dispose() {
    _disposed = true;
    _code.dispose();
    super.dispose();
  }

  String _friendly(Object e) =>
      'Could not complete that. Check your connection and try again.';

  Future<void> _run(Future<void> Function() action) async {
    if (_busy) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await action();
    } catch (e) {
      if (!_disposed) _error = _friendly(e);
    }
    if (!_disposed) setState(() => _busy = false);
  }

  Future<void> _refresh({bool silent = false}) async {
    try {
      final latest = await widget.service.latestRequest();
      if (!_disposed && latest != null) setState(() => _request = latest);
    } catch (e) {
      if (!silent && !_disposed) setState(() => _error = _friendly(e));
    }
  }

  Future<void> _submitCode() async {
    final code = _code.text.trim().toUpperCase().replaceAll(
      RegExp('[^A-Z0-9]'),
      '',
    );
    if (code.isEmpty) {
      setState(() => _codeError = 'Enter the code.');
      return;
    }
    await _run(() async {
      _codeError = null;
      final outcome = await widget.service.authenticate(enrollmentCode: code);
      if (_disposed) return;
      switch (outcome) {
        case DeviceAuthorized() || DeviceUnrestricted():
          widget.onCheckAgain();
        case DeviceRestricted():
          _codeError = DeviceRestrictedPage.invalidCodeMessage;
          _code.clear();
      }
    });
  }

  Future<void> _requestChange() async {
    final reason = await showReasonDialog(
      context,
      title: 'Request Device Change',
      message:
          'Tell your administrator why you need to use this phone. This is optional.',
      confirmLabel: 'Send request',
      fieldLabel: 'Reason (optional)',
      minLength: 0,
      optional: true,
    );
    if (reason == null) return;
    await _run(() async {
      final r = await widget.service.requestChange(
        reason: reason.isEmpty ? null : reason,
      );
      if (!_disposed) _request = r;
    });
  }

  Future<void> _cancel() async {
    final r = _request;
    if (r == null) return;
    await _run(() async {
      await widget.service.cancelRequest(r.id);
      if (!_disposed) {
        _request = DeviceChangeRequestView(
          id: r.id,
          status: DeviceChangeStatus.cancelled,
          createdAt: r.createdAt,
          reason: r.reason,
        );
      }
    });
  }

  String get _message => switch (widget.info.reason) {
    DeviceRestrictionReason.otherDeviceRegistered =>
      DeviceRestrictedPage.message,
    DeviceRestrictionReason.enrollmentCodeRequired ||
    DeviceRestrictionReason.enrollmentCodeInvalid =>
      DeviceRestrictedPage.enrollmentCodeMessage,
    DeviceRestrictionReason.deviceRevokedEnrollmentRequired =>
      DeviceRestrictedPage.enrollmentRequiredMessage,
    DeviceRestrictionReason.enrollmentClosed =>
      DeviceRestrictedPage.enrollmentClosedMessage,
    DeviceRestrictionReason.bindingInconsistent =>
      DeviceRestrictedPage.inconsistentMessage,
    DeviceRestrictionReason.unknown => DeviceRestrictedPage.unknownMessage,
  };

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final device = widget.info.registeredDevice;
    final req = _request;
    final canRequest =
        !_busy &&
        (req == null ||
            req.status == DeviceChangeStatus.rejected ||
            req.status == DeviceChangeStatus.cancelled);
    final hasOpen = req?.status == DeviceChangeStatus.pending;
    return PopScope(
      canPop: false,
      child: Scaffold(
        body: SafeArea(
          child: Center(
            child: SingleChildScrollView(
              padding: const EdgeInsets.all(AppTheme.space24),
              child: ConstrainedBox(
                constraints: const BoxConstraints(maxWidth: 440),
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    const Center(
                      child: IconBadge(
                        icon: Icons.phonelink_lock_outlined,
                        accent: Accent.amber,
                        size: 72,
                      ),
                    ),
                    const SizedBox(height: 16),
                    Text(
                      DeviceRestrictedPage.title,
                      key: const Key('device_restricted_title'),
                      style: theme.textTheme.headlineSmall,
                      textAlign: TextAlign.center,
                    ),
                    const SizedBox(height: 8),
                    Text(
                      _message,
                      key: const Key('device_restricted_message'),
                      style: theme.textTheme.bodyMedium?.copyWith(
                        color: AppTheme.inkMuted,
                      ),
                      textAlign: TextAlign.center,
                    ),
                    if (device != null) ...[
                      const SizedBox(height: 16),
                      GlassCard(
                        key: const Key('registered_device_card'),
                        child: Row(
                          children: [
                            const IconBadge(
                              icon: Icons.smartphone,
                              accent: Accent.blue,
                              size: 40,
                            ),
                            const SizedBox(width: 12),
                            Expanded(
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: [
                                  Text(
                                    'Registered device',
                                    style: theme.textTheme.bodySmall,
                                  ),
                                  Text(
                                    deviceTitleOf(device),
                                    key: const Key('registered_device_title'),
                                    style: theme.textTheme.titleMedium,
                                  ),
                                  if (device.registeredAt != null)
                                    Text(
                                      'Registered ${formatDeviceDate(device.registeredAt)}',
                                      style: theme.textTheme.bodySmall,
                                    ),
                                ],
                              ),
                            ),
                          ],
                        ),
                      ),
                    ],
                    if (_codeFlow) ...[
                      const SizedBox(height: 16),
                      TextField(
                        key: const Key('enrollment_code_field'),
                        controller: _code,
                        enabled: !_busy,
                        // The code is shown as XXXX-XXXX (9 characters): the hyphen must fit; the value is normalized on submit.
                        maxLength: 12,
                        textCapitalization: TextCapitalization.characters,
                        autocorrect: false,
                        enableSuggestions: false,
                        textAlign: TextAlign.center,
                        style: const TextStyle(
                          fontFamily: 'monospace',
                          fontSize: 22,
                          letterSpacing: 4,
                        ),
                        decoration: InputDecoration(
                          labelText: 'Enrollment code',
                          counterText: '',
                          errorText: _codeError,
                          errorMaxLines: 3,
                        ),
                        onChanged: (_) {
                          if (_codeError != null) {
                            setState(() => _codeError = null);
                          }
                        },
                        onSubmitted: (_) => _submitCode(),
                      ),
                      const SizedBox(height: 8),
                      FilledButton(
                        key: const Key('enrollment_code_submit'),
                        onPressed: _busy ? null : _submitCode,
                        child: const Text('Register this phone'),
                      ),
                    ],
                    if (req != null)
                      _RequestStatusCard(
                        request: req,
                        busy: _busy,
                        onCancel: _cancel,
                        onCheckAgain: widget.onCheckAgain,
                        onRefresh: () => _run(() => _refresh()),
                      ),
                    if (_error != null) ...[
                      const SizedBox(height: 8),
                      Row(
                        children: [
                          Expanded(
                            child: Text(
                              _error!,
                              key: const Key('device_restricted_error'),
                              style: TextStyle(color: Accent.rose.ink),
                            ),
                          ),
                          TextButton(
                            key: const Key('device_restricted_retry'),
                            onPressed: _busy ? null : () => _run(_refresh),
                            child: const Text('Retry'),
                          ),
                        ],
                      ),
                    ],
                    if (_busy)
                      const Padding(
                        padding: EdgeInsets.only(top: 12),
                        child: LinearProgressIndicator(
                          key: Key('device_restricted_busy'),
                          minHeight: 2,
                        ),
                      ),
                    const SizedBox(height: 20),
                    if (widget.info.reason ==
                            DeviceRestrictionReason.otherDeviceRegistered &&
                        !hasOpen &&
                        req?.status != DeviceChangeStatus.approved)
                      FilledButton(
                        key: const Key('request_device_change'),
                        onPressed: canRequest ? _requestChange : null,
                        child: const Text('Request Device Change'),
                      ),
                    const SizedBox(height: 8),
                    OutlinedButton(
                      key: const Key('device_back_to_login'),
                      onPressed: widget.onBackToLogin,
                      child: const Text('Back to Login'),
                    ),
                  ],
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class _RequestStatusCard extends StatelessWidget {
  const _RequestStatusCard({
    required this.request,
    required this.busy,
    required this.onCancel,
    required this.onCheckAgain,
    required this.onRefresh,
  });

  final DeviceChangeRequestView request;
  final bool busy;
  final VoidCallback onCancel, onCheckAgain, onRefresh;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final (label, accent, icon) = switch (request.status) {
      DeviceChangeStatus.pending => (
        'Request pending',
        Accent.amber,
        Icons.hourglass_top,
      ),
      DeviceChangeStatus.approved => (
        'Request approved',
        Accent.emerald,
        Icons.check_circle_outline,
      ),
      DeviceChangeStatus.rejected => (
        'Request rejected',
        Accent.rose,
        Icons.cancel_outlined,
      ),
      DeviceChangeStatus.cancelled => (
        'Request cancelled',
        Accent.slate,
        Icons.block,
      ),
    };
    return GlassCard(
      key: const Key('request_status_card'),
      accent: accent,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          StatusPill(label: label, accent: accent, icon: icon, dense: true),
          const SizedBox(height: 8),
          switch (request.status) {
            DeviceChangeStatus.pending => Text(
              'A pending request does not give access. Your administrator will review it.',
              key: const Key('request_status_text'),
              style: theme.textTheme.bodyMedium,
            ),
            DeviceChangeStatus.approved => Text(
              'Approved — sign in again to register this phone',
              key: const Key('request_status_text'),
              style: theme.textTheme.bodyMedium,
            ),
            DeviceChangeStatus.rejected => Text(
              request.decisionReason == null
                  ? 'Your administrator rejected the request.'
                  : 'Your administrator rejected the request: ${request.decisionReason}',
              key: const Key('request_status_text'),
              style: theme.textTheme.bodyMedium,
            ),
            DeviceChangeStatus.cancelled => Text(
              'You cancelled this request. You can send a new one.',
              key: const Key('request_status_text'),
              style: theme.textTheme.bodyMedium,
            ),
          },
          const SizedBox(height: 8),
          Wrap(
            spacing: 8,
            children: [
              if (request.status == DeviceChangeStatus.pending) ...[
                OutlinedButton(
                  key: const Key('cancel_request'),
                  onPressed: busy ? null : onCancel,
                  child: const Text('Cancel request'),
                ),
                TextButton(
                  key: const Key('refresh_request'),
                  onPressed: busy ? null : onRefresh,
                  child: const Text('Refresh status'),
                ),
              ],
              if (request.status == DeviceChangeStatus.approved)
                FilledButton(
                  key: const Key('check_again'),
                  onPressed: busy ? null : onCheckAgain,
                  child: const Text('Check again'),
                ),
            ],
          ),
        ],
      ),
    );
  }
}
