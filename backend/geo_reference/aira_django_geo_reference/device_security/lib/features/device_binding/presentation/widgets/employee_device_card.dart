import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';

import '../../../../core/theme/app_theme.dart';
import '../../../../core/widgets/confirmation_dialog.dart';
import '../../../../core/widgets/glass_card.dart';
import '../../../../core/widgets/status_pill.dart';
import '../../domain/device_admin_repository.dart';
import '../cubit/device_admin_cubits.dart';
import '../pages/device_history_page.dart';
import 'device_format.dart';
import 'reason_dialog.dart';

/// "Registered Device" card of the employee details sheet. Administrator only (metadata, never keys).
class EmployeeDeviceCard extends StatefulWidget {
  const EmployeeDeviceCard({
    super.key,
    required this.repository,
    required this.uid,
    required this.employeeName,
    this.pending,
    this.onCopy,
  });

  /// Copies text to the clipboard (supplied by the app layer; presentation does not use platform services).
  final Future<void> Function(String text)? onCopy;

  final DeviceAdminRepository repository;
  final String uid;
  final String employeeName;

  /// Shared pending-request list (badge + refresh after changes). Optional.
  final PendingDeviceChangesCubit? pending;

  @override
  State<EmployeeDeviceCard> createState() => _EmployeeDeviceCardState();
}

class _EmployeeDeviceCardState extends State<EmployeeDeviceCard> {
  late final EmployeeDeviceCubit _cubit = EmployeeDeviceCubit(
    widget.repository,
    widget.uid,
  )..load();

  @override
  void dispose() {
    _cubit.close();
    super.dispose();
  }

  void _toast(String text) => ScaffoldMessenger.of(context)
    ..hideCurrentSnackBar()
    ..showSnackBar(SnackBar(content: Text(text)));

  Future<void> _finish(DeviceActionOutcome o, String success) async {
    if (!mounted) return;
    _toast(o.error ?? success);
    if (o.error == null) await widget.pending?.load();
    final issue = o.issue;
    if (issue != null && mounted) {
      await showDialog<void>(
        context: context,
        barrierDismissible: false,
        builder: (_) =>
            EnrollmentCodeDialog(issue: issue, onCopy: widget.onCopy),
      );
    }
  }

  Future<void> _enable() async {
    final o = await _cubit.enable();
    await _finish(o, 'Device registration is now required.');
  }

  Future<void> _change() async {
    final reason = await showReasonDialog(
      context,
      title: 'Change Registered Device',
      message:
          '${widget.employeeName}\'s current device will lose access and a one-time enrollment code will be issued for a new phone.',
      confirmLabel: 'Continue',
    );
    if (reason == null || !mounted) return;
    final ok = await showConfirmationDialog(
      context,
      title: 'Change registered device?',
      message:
          'The current device is signed out of attendance immediately. A new phone can register only with the enrollment code.',
      confirmLabel: 'Change device',
      cancelLabel: 'Cancel',
    );
    if (!ok) return;
    final o = await _cubit.changeDevice(reason);
    await _finish(o, 'Enrollment opened for a new device.');
  }

  Future<void> _revoke() async {
    final reason = await showReasonDialog(
      context,
      title: 'Revoke Device Access',
      message:
          '${widget.employeeName} will be unable to use any device until you enable enrollment again.',
      confirmLabel: 'Continue',
    );
    if (reason == null || !mounted) return;
    final ok = await showConfirmationDialog(
      context,
      title: 'Revoke device access?',
      message: 'The registered device loses access immediately.',
      confirmLabel: 'Revoke',
      cancelLabel: 'Cancel',
    );
    if (!ok) return;
    final o = await _cubit.revoke(reason);
    await _finish(o, 'Device access revoked.');
  }

  Future<void> _disable() async {
    final reason = await showReasonDialog(
      context,
      title: 'Disable device binding',
      message:
          '${widget.employeeName} will be able to use any phone again. Use this only to roll back.',
      confirmLabel: 'Continue',
    );
    if (reason == null || !mounted) return;
    final ok = await showConfirmationDialog(
      context,
      title: 'Disable device binding?',
      message:
          'Device restrictions are removed for this employee. This is recorded in the audit history.',
      confirmLabel: 'Disable binding',
      cancelLabel: 'Cancel',
    );
    if (!ok) return;
    final o = await _cubit.disable(reason);
    await _finish(o, 'Device binding disabled.');
  }

  Future<void> _openEnrollment() async {
    final hours = await showDialog<int>(
      context: context,
      builder: (_) => const _WindowDialog(),
    );
    if (hours == null) return;
    final o = await _cubit.openEnrollment(hours);
    await _finish(o, 'Enrollment code issued.');
  }

  void _history() => Navigator.of(context, rootNavigator: true).push(
    MaterialPageRoute<void>(
      builder: (_) => DeviceHistoryPage(
        repository: widget.repository,
        uid: widget.uid,
        employeeName: widget.employeeName,
      ),
    ),
  );

  (String, Accent) _pill(DeviceBindingStatus s) => switch (s) {
    DeviceBindingStatus.active => ('Active', Accent.emerald),
    DeviceBindingStatus.unenrolled => ('Not registered yet', Accent.amber),
    DeviceBindingStatus.revoked => ('Revoked', Accent.rose),
    DeviceBindingStatus.notEnabled => ('Not required', Accent.slate),
  };

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return BlocBuilder<EmployeeDeviceCubit, EmployeeDeviceViewState>(
      bloc: _cubit,
      builder: (context, s) {
        Widget body;
        if (s.status == LoadStatus.loading) {
          body = const Padding(
            padding: EdgeInsets.symmetric(vertical: 16),
            child: Center(
              child: CircularProgressIndicator(key: Key('device_card_loading')),
            ),
          );
        } else if (s.status == LoadStatus.failure) {
          body = Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                s.error ?? 'Could not load device information.',
                key: const Key('device_card_error'),
                style: TextStyle(color: Accent.rose.ink),
              ),
              TextButton(
                key: const Key('device_card_retry'),
                onPressed: _cubit.load,
                child: const Text('Try again'),
              ),
            ],
          );
        } else {
          final d = s.device ?? const EmployeeDeviceState.notEnabled();
          final (label, accent) = _pill(d.status);
          final dev = d.device;
          Widget row(String k, String v) => Padding(
            padding: const EdgeInsets.symmetric(vertical: 3),
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                SizedBox(
                  width: 110,
                  child: Text(k, style: theme.textTheme.bodySmall),
                ),
                Expanded(child: Text(v)),
              ],
            ),
          );
          final pendingCount = widget.pending?.pendingFor(widget.uid) ?? 0;
          body = Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Wrap(
                spacing: 8,
                runSpacing: 4,
                children: [
                  StatusPill(
                    key: const Key('device_status_pill'),
                    label: label,
                    accent: accent,
                    dense: true,
                  ),
                  if (pendingCount > 0)
                    StatusPill(
                      key: const Key('device_pending_badge'),
                      label: 'Change request pending',
                      accent: Accent.amber,
                      icon: Icons.hourglass_top,
                      dense: true,
                    ),
                ],
              ),
              const SizedBox(height: 8),
              if (dev != null) ...[
                row('Device', deviceTitleOf(dev)),
                row('Android', dev.androidVersion ?? '—'),
                row('App version', dev.appVersion ?? '—'),
                row('Registered', formatDeviceDate(dev.registeredAt)),
                row(
                  'Last activity',
                  formatDeviceDateTime(dev.lastAuthenticatedAt),
                ),
              ] else
                Text(
                  switch (d.status) {
                    DeviceBindingStatus.notEnabled =>
                      'This employee can use any phone. Require a registered device to restrict access to one phone.',
                    DeviceBindingStatus.unenrolled =>
                      'No device registered yet.${d.enrollmentOpenUntil != null ? ' Enrollment is open until ${formatDeviceDateTime(d.enrollmentOpenUntil)}.' : ' Enable enrollment to issue a one-time code.'}',
                    _ =>
                      'No device is authorized.${d.enrollmentOpenUntil != null ? ' Enrollment is open until ${formatDeviceDateTime(d.enrollmentOpenUntil)}.' : ' Enable enrollment to issue a one-time code for a new phone.'}',
                  },
                  key: const Key('device_card_note'),
                  style: theme.textTheme.bodyMedium,
                ),
              if (s.error != null) ...[
                const SizedBox(height: 4),
                Text(s.error!, style: TextStyle(color: Accent.rose.ink)),
              ],
              if (s.busy)
                const Padding(
                  padding: EdgeInsets.only(top: 8),
                  child: LinearProgressIndicator(minHeight: 2),
                ),
              const SizedBox(height: 8),
              Wrap(
                spacing: 8,
                runSpacing: 8,
                children: [
                  if (d.status == DeviceBindingStatus.notEnabled)
                    FilledButton(
                      key: const Key('device_enable'),
                      onPressed: s.busy ? null : _enable,
                      child: const Text('Require registered device'),
                    ),
                  if (d.status == DeviceBindingStatus.active)
                    OutlinedButton(
                      key: const Key('device_change'),
                      onPressed: s.busy ? null : _change,
                      child: const Text('Change Registered Device'),
                    ),
                  if (d.status == DeviceBindingStatus.active)
                    OutlinedButton(
                      key: const Key('device_revoke'),
                      onPressed: s.busy ? null : _revoke,
                      child: const Text('Revoke Device Access'),
                    ),
                  if (d.status == DeviceBindingStatus.revoked ||
                      d.status == DeviceBindingStatus.unenrolled)
                    FilledButton(
                      key: const Key('device_open_enrollment'),
                      onPressed: s.busy ? null : _openEnrollment,
                      child: const Text('Enable enrollment'),
                    ),
                  if (d.status != DeviceBindingStatus.notEnabled)
                    TextButton(
                      key: const Key('device_history'),
                      onPressed: _history,
                      child: const Text('Device Change History'),
                    ),
                ],
              ),
            ],
          );
        }
        return GlassCard(
          key: const Key('registered_device_admin_card'),
          margin: const EdgeInsets.only(top: 12),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                children: [
                  const IconBadge(
                    icon: Icons.smartphone,
                    accent: Accent.blue,
                    size: 32,
                  ),
                  const SizedBox(width: 10),
                  Expanded(
                    child: Text(
                      'Registered Device',
                      style: theme.textTheme.titleMedium,
                    ),
                  ),
                  if (s.status == LoadStatus.ready &&
                      (s.device?.enforced ?? false))
                    PopupMenuButton<String>(
                      key: const Key('device_overflow'),
                      tooltip: 'More device actions',
                      enabled: !s.busy,
                      onSelected: (_) => _disable(),
                      itemBuilder: (_) => const [
                        PopupMenuItem(
                          key: Key('device_disable'),
                          value: 'disable',
                          child: Text('Disable device binding'),
                        ),
                      ],
                    ),
                ],
              ),
              const SizedBox(height: 8),
              body,
            ],
          ),
        );
      },
    );
  }
}

/// The enrollment code, shown exactly once. It is held only by this dialog's widget and is never stored or logged.
class EnrollmentCodeDialog extends StatelessWidget {
  const EnrollmentCodeDialog({super.key, required this.issue, this.onCopy});
  final EnrollmentCodeIssue issue;
  final Future<void> Function(String text)? onCopy;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return AlertDialog(
      title: const Text('Enrollment code'),
      content: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Center(
              child: SelectableText(
                issue.code,
                key: const Key('enrollment_code_value'),
                style: const TextStyle(
                  fontFamily: 'monospace',
                  fontSize: 30,
                  fontWeight: FontWeight.w700,
                  letterSpacing: 4,
                ),
              ),
            ),
            const SizedBox(height: 12),
            if (issue.expiresAt != null)
              Text(
                'Expires ${formatDeviceDateTime(issue.expiresAt)}. Single use.',
                key: const Key('enrollment_code_expiry'),
              ),
            const SizedBox(height: 8),
            Text(
              'This code is shown only once. Give it to the employee now; it cannot be shown again.',
              key: const Key('enrollment_code_warning'),
              style: theme.textTheme.bodyMedium?.copyWith(
                color: Accent.rose.ink,
              ),
            ),
          ],
        ),
      ),
      actions: [
        if (onCopy != null)
          TextButton.icon(
            key: const Key('enrollment_code_copy'),
            onPressed: () async {
              await onCopy!(issue.code);
              if (context.mounted) {
                ScaffoldMessenger.of(context)
                  ..hideCurrentSnackBar()
                  ..showSnackBar(const SnackBar(content: Text('Code copied.')));
              }
            },
            icon: const Icon(Icons.copy, size: 18),
            label: const Text('Copy'),
          ),
        FilledButton(
          key: const Key('enrollment_code_done'),
          onPressed: () => Navigator.of(context).pop(),
          child: const Text('Done'),
        ),
      ],
    );
  }
}

class _WindowDialog extends StatefulWidget {
  const _WindowDialog();
  @override
  State<_WindowDialog> createState() => _WindowDialogState();
}

class _WindowDialogState extends State<_WindowDialog> {
  int _hours = 1;

  @override
  Widget build(BuildContext context) => AlertDialog(
    title: const Text('Enable enrollment'),
    content: Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        const Text(
          'A one-time code is issued. The employee must enter it on their phone before it expires.',
        ),
        const SizedBox(height: 8),
        DropdownButton<int>(
          key: const Key('window_hours'),
          value: _hours,
          items: [
            for (final h in [1, 2, 4, 8, 12, 24])
              DropdownMenuItem(
                value: h,
                child: Text(h == 1 ? '1 hour' : '$h hours'),
              ),
          ],
          onChanged: (v) => setState(() => _hours = v ?? 1),
        ),
      ],
    ),
    actions: [
      TextButton(
        key: const Key('enable_cancel'),
        onPressed: () => Navigator.of(context).pop(),
        child: const Text('Cancel'),
      ),
      FilledButton(
        key: const Key('enable_confirm'),
        onPressed: () => Navigator.of(context).pop(_hours),
        child: const Text('Issue code'),
      ),
    ],
  );
}
