import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';

import '../../../../core/theme/app_theme.dart';
import '../../../../core/widgets/confirmation_dialog.dart';
import '../../../../core/widgets/glass_card.dart';
import '../../../../core/widgets/state_views.dart';
import '../../domain/device_admin_repository.dart';
import '../../domain/device_models.dart';
import '../cubit/device_admin_cubits.dart';
import '../widgets/device_format.dart';
import '../widgets/reason_dialog.dart';

/// Review screen: pending requests with the CURRENT and REQUESTED device side by side.
class PendingDeviceChangesPage extends StatelessWidget {
  const PendingDeviceChangesPage({super.key, required this.cubit});
  final PendingDeviceChangesCubit cubit;

  Future<void> _decide(
    BuildContext context,
    PendingDeviceChange c,
    bool approve,
  ) async {
    final name = c.employeeName ?? 'this employee';
    final reason = await showReasonDialog(
      context,
      title: approve ? 'Approve device change' : 'Reject device change',
      message: approve
          ? 'The requested phone will replace $name\'s registered device. Add a decision reason.'
          : 'Add a reason. $name will see it.',
      confirmLabel: 'Continue',
      fieldLabel: 'Decision reason',
    );
    if (reason == null || !context.mounted) return;
    if (approve) {
      final ok = await showConfirmationDialog(
        context,
        title: 'Approve this device?',
        message:
            'The current device loses access immediately and the requested device becomes the registered one.',
        confirmLabel: 'Approve',
        cancelLabel: 'Cancel',
      );
      if (!ok || !context.mounted) return;
    }
    final messenger = ScaffoldMessenger.of(context);
    final err = await cubit.review(c, approve: approve, reason: reason);
    messenger
      ..hideCurrentSnackBar()
      ..showSnackBar(
        SnackBar(
          content: Text(
            err ?? (approve ? 'Device change approved.' : 'Request rejected.'),
          ),
        ),
      );
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Device change requests')),
    body: BlocBuilder<PendingDeviceChangesCubit, PendingChangesState>(
      bloc: cubit,
      builder: (context, s) {
        if (s.status == LoadStatus.loading) {
          return const LoadingView(
            label: 'Loading requests…',
            indicatorKey: Key('pending_loading'),
          );
        }
        if (s.status == LoadStatus.failure && s.items.isEmpty) {
          return ErrorStateView(
            message: s.error ?? 'Could not load requests.',
            offline: s.offline,
            retryKey: const Key('pending_retry'),
            onRetry: cubit.load,
          );
        }
        if (s.items.isEmpty) {
          return const EmptyStateView(
            key: Key('pending_empty'),
            icon: Icons.inbox_outlined,
            title: 'No pending requests',
            message: 'Device change requests from employees appear here.',
          );
        }
        return RefreshIndicator(
          onRefresh: cubit.load,
          child: ListView.builder(
            padding: AppTheme.pagePadding,
            itemCount: s.items.length,
            itemBuilder: (context, i) => _RequestCard(
              change: s.items[i],
              onApprove: () => _decide(context, s.items[i], true),
              onReject: () => _decide(context, s.items[i], false),
            ),
          ),
        );
      },
    ),
  );
}

class _RequestCard extends StatelessWidget {
  const _RequestCard({
    required this.change,
    required this.onApprove,
    required this.onReject,
  });
  final PendingDeviceChange change;
  final VoidCallback onApprove, onReject;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final id = change.request.id;
    return GlassCard(
      key: Key('pending_$id'),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            change.employeeName ?? 'Employee',
            style: theme.textTheme.titleMedium,
          ),
          if (change.employeeId != null)
            Text(change.employeeId!, style: theme.textTheme.bodySmall),
          Text(
            'Requested ${formatDeviceDateTime(change.request.createdAt)}',
            style: theme.textTheme.bodySmall,
          ),
          const SizedBox(height: 8),
          Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Expanded(
                child: _DevicePane(
                  key: Key('current_$id'),
                  heading: 'Current',
                  device: change.currentDevice,
                ),
              ),
              const SizedBox(width: 8),
              Expanded(
                child: _DevicePane(
                  key: Key('requested_$id'),
                  heading: 'Requested',
                  device: change.request.requestedDevice,
                  highlight: true,
                ),
              ),
            ],
          ),
          if (change.request.reason != null) ...[
            const SizedBox(height: 8),
            Text('Employee reason: ${change.request.reason}'),
          ],
          const SizedBox(height: 8),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: [
              FilledButton(
                key: Key('approve_$id'),
                onPressed: onApprove,
                child: const Text('Approve'),
              ),
              OutlinedButton(
                key: Key('reject_$id'),
                onPressed: onReject,
                child: const Text('Reject'),
              ),
            ],
          ),
        ],
      ),
    );
  }
}

class _DevicePane extends StatelessWidget {
  const _DevicePane({
    super.key,
    required this.heading,
    required this.device,
    this.highlight = false,
  });
  final String heading;
  final DeviceInfoView? device;
  final bool highlight;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final accent = highlight ? Accent.blue : Accent.slate;
    final d = device;
    return Container(
      padding: const EdgeInsets.all(10),
      decoration: BoxDecoration(
        color: accent.tint,
        borderRadius: BorderRadius.circular(AppTheme.radiusSmall),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            heading,
            style: theme.textTheme.labelMedium?.copyWith(color: accent.ink),
          ),
          const SizedBox(height: 4),
          if (d == null)
            const Text('Not available')
          else ...[
            Text(
              d.manufacturer,
              style: theme.textTheme.bodyMedium?.copyWith(
                fontWeight: FontWeight.w600,
              ),
            ),
            Text(d.model),
            Text('Android ${d.androidVersion ?? '—'}'),
            Text('App ${d.appVersion ?? '—'}'),
          ],
        ],
      ),
    );
  }
}
