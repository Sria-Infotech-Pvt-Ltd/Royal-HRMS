import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';

import '../../../../core/theme/app_theme.dart';
import '../../../../core/widgets/glass_card.dart';
import '../../../../core/widgets/state_views.dart';
import '../../domain/device_admin_repository.dart';
import '../cubit/device_admin_cubits.dart';
import '../widgets/device_format.dart';

String deviceEventLabel(String type) => switch (type) {
  'enforcement_enabled' => 'Device registration required',
  'registered' => 'Device registered',
  'authenticated_blocked' => 'Sign-in blocked (other device)',
  'change_requested' => 'Device change requested',
  'change_cancelled' => 'Device change request cancelled',
  'change_approved' => 'Device change approved',
  'change_rejected' => 'Device change rejected',
  'revoked' => 'Device access revoked',
  'enforcement_disabled' => 'Device registration turned off',
  'enrollment_opened' => 'Enrollment opened',
  'enrollment_consumed' => 'Enrollment used',
  'late_upload_flagged' => 'Late upload flagged',
  _ => 'Device event',
};

/// Audit list for one employee (administrator only).
class DeviceHistoryPage extends StatefulWidget {
  const DeviceHistoryPage({
    super.key,
    required this.repository,
    required this.uid,
    required this.employeeName,
  });
  final DeviceAdminRepository repository;
  final String uid;
  final String employeeName;

  @override
  State<DeviceHistoryPage> createState() => _DeviceHistoryPageState();
}

class _DeviceHistoryPageState extends State<DeviceHistoryPage> {
  late final DeviceHistoryCubit _cubit = DeviceHistoryCubit(
    widget.repository,
    widget.uid,
  )..load();

  @override
  void dispose() {
    _cubit.close();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Scaffold(
      appBar: AppBar(title: const Text('Device Change History')),
      body: BlocBuilder<DeviceHistoryCubit, DeviceHistoryState>(
        bloc: _cubit,
        builder: (context, s) {
          switch (s.status) {
            case LoadStatus.loading:
              return const LoadingView(
                label: 'Loading history…',
                indicatorKey: Key('history_loading'),
              );
            case LoadStatus.failure:
              return ErrorStateView(
                message: s.error ?? 'Could not load history.',
                offline: s.offline,
                retryKey: const Key('history_retry'),
                onRetry: _cubit.load,
              );
            case LoadStatus.ready:
              if (s.entries.isEmpty) {
                return const EmptyStateView(
                  icon: Icons.history,
                  title: 'No device history',
                  message: 'Device events for this employee will appear here.',
                );
              }
              return ListView.builder(
                padding: AppTheme.pagePadding,
                itemCount: s.entries.length,
                itemBuilder: (context, i) {
                  final e = s.entries[i];
                  return GlassCard(
                    key: Key('history_entry_$i'),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          deviceEventLabel(e.type),
                          style: theme.textTheme.titleSmall,
                        ),
                        Text(
                          formatDeviceDateTime(e.at),
                          style: theme.textTheme.bodySmall,
                        ),
                        if (e.deviceTitle != null) Text(e.deviceTitle!),
                        if (e.byAdmin != null)
                          Text(
                            'By ${e.byAdmin}',
                            style: theme.textTheme.bodySmall,
                          ),
                        if (e.reason != null) Text('Reason: ${e.reason}'),
                      ],
                    ),
                  );
                },
              );
          }
        },
      ),
    );
  }
}
