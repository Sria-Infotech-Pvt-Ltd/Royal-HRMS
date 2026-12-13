import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';

import '../../../core/theme/app_theme.dart';
import '../domain/device_admin_repository.dart';
import 'cubit/device_admin_cubits.dart';
import 'pages/pending_device_changes_page.dart';
import 'widgets/employee_device_card.dart';

/// Composition handle for the Employees screen (the app layer wires it; the employees feature only receives widgets).
/// Owns the shared pending-requests cubit; call [dispose] when the host goes away.
class DeviceAdminUi {
  DeviceAdminUi(this.repository, {this.onCopy})
    : pending = PendingDeviceChangesCubit(repository)..load();

  final DeviceAdminRepository repository;
  final Future<void> Function(String text)? onCopy;
  final PendingDeviceChangesCubit pending;

  Widget requestsEntry() => _RequestsEntry(cubit: pending);

  Widget employeeSection(BuildContext context, String uid, String name) =>
      EmployeeDeviceCard(
        key: ValueKey('device-card-$uid'),
        repository: repository,
        uid: uid,
        employeeName: name,
        pending: pending,
        onCopy: onCopy,
      );

  Future<void> dispose() => pending.close();
}

class _RequestsEntry extends StatelessWidget {
  const _RequestsEntry({required this.cubit});
  final PendingDeviceChangesCubit cubit;

  @override
  Widget build(BuildContext context) =>
      BlocBuilder<PendingDeviceChangesCubit, PendingChangesState>(
        bloc: cubit,
        builder: (context, s) {
          if (s.count == 0) return const SizedBox.shrink();
          final accent = Accent.amber;
          return Padding(
            padding: const EdgeInsets.only(top: 8),
            child: Align(
              alignment: Alignment.centerLeft,
              child: ActionChip(
                key: const Key('device_requests_entry'),
                avatar: Icon(Icons.phonelink_lock_outlined, color: accent.ink),
                label: Text('Device change requests (${s.count})'),
                backgroundColor: accent.tint,
                onPressed: () async {
                  cubit.load();
                  await Navigator.of(context, rootNavigator: true).push(
                    MaterialPageRoute<void>(
                      builder: (_) => PendingDeviceChangesPage(cubit: cubit),
                    ),
                  );
                },
              ),
            ),
          );
        },
      );
}
