import 'package:flutter_bloc/flutter_bloc.dart';

import '../../domain/device_admin_repository.dart';

enum LoadStatus { loading, ready, failure }

class EmployeeDeviceViewState {
  const EmployeeDeviceViewState({
    this.status = LoadStatus.loading,
    this.device,
    this.error,
    this.offline = false,
    this.busy = false,
  });
  final LoadStatus status;
  final EmployeeDeviceState? device;
  final String? error;
  final bool offline;
  final bool busy;
}

/// One employee's device card. Every action returns an error message (null = success) and reloads the state.
class EmployeeDeviceCubit extends Cubit<EmployeeDeviceViewState> {
  EmployeeDeviceCubit(this._repo, this.uid)
    : super(const EmployeeDeviceViewState());

  final DeviceAdminRepository _repo;
  final String uid;

  Future<void> load() async {
    emit(
      EmployeeDeviceViewState(
        status: state.device == null ? LoadStatus.loading : LoadStatus.ready,
        device: state.device,
        busy: state.device != null,
      ),
    );
    try {
      final d = await _repo.getEmployeeDevice(uid);
      if (!isClosed) {
        emit(EmployeeDeviceViewState(status: LoadStatus.ready, device: d));
      }
    } on DeviceAdminException catch (e) {
      if (!isClosed) {
        emit(
          EmployeeDeviceViewState(
            status: state.device == null
                ? LoadStatus.failure
                : LoadStatus.ready,
            device: state.device,
            error: e.message,
            offline: e.offline,
          ),
        );
      }
    }
  }

  Future<DeviceActionOutcome> _act(
    Future<EnrollmentCodeIssue?> Function() action,
  ) async {
    if (state.busy) {
      return const DeviceActionOutcome(
        error: 'Please wait for the current action to finish.',
      );
    }
    emit(
      EmployeeDeviceViewState(
        status: LoadStatus.ready,
        device: state.device,
        busy: true,
      ),
    );
    String? error;
    EnrollmentCodeIssue? issue;
    try {
      issue = await action();
    } on DeviceAdminException catch (e) {
      error = e.message;
    }
    if (!isClosed) await load();
    return DeviceActionOutcome(error: error, issue: issue);
  }

  Future<DeviceActionOutcome> enable() => _act(() async {
    await _repo.enableBinding(uid: uid);
    return null;
  });
  Future<DeviceActionOutcome> disable(String reason) => _act(() async {
    await _repo.disableBinding(uid: uid, reason: reason);
    return null;
  });
  Future<DeviceActionOutcome> revoke(String reason) => _act(() async {
    await _repo.revokeDevice(uid: uid, reason: reason);
    return null;
  });
  Future<DeviceActionOutcome> changeDevice(String reason) =>
      _act(() => _repo.changeRegisteredDevice(uid: uid, reason: reason));
  Future<DeviceActionOutcome> openEnrollment(int hours) =>
      _act(() => _repo.openEnrollment(uid: uid, windowHours: hours));
}

class DeviceActionOutcome {
  const DeviceActionOutcome({this.error, this.issue});
  final String? error;
  final EnrollmentCodeIssue? issue;
}

class PendingChangesState {
  const PendingChangesState({
    this.status = LoadStatus.loading,
    this.items = const [],
    this.error,
    this.offline = false,
  });
  final LoadStatus status;
  final List<PendingDeviceChange> items;
  final String? error;
  final bool offline;
  int get count => items.length;
}

class PendingDeviceChangesCubit extends Cubit<PendingChangesState> {
  PendingDeviceChangesCubit(this._repo) : super(const PendingChangesState());

  final DeviceAdminRepository _repo;

  Future<void> load() async {
    if (state.items.isEmpty) emit(const PendingChangesState());
    try {
      final items = await _repo.listPendingChanges();
      if (!isClosed) {
        emit(PendingChangesState(status: LoadStatus.ready, items: items));
      }
    } on DeviceAdminException catch (e) {
      if (!isClosed) {
        emit(
          PendingChangesState(
            status: LoadStatus.failure,
            items: state.items,
            error: e.message,
            offline: e.offline,
          ),
        );
      }
    }
  }

  int pendingFor(String uid) => state.items.where((i) => i.uid == uid).length;

  /// Returns an error message, or null on success (list reloaded either way).
  Future<String?> review(
    PendingDeviceChange change, {
    required bool approve,
    required String reason,
  }) async {
    String? error;
    try {
      await _repo.reviewChange(
        requestId: change.request.id,
        approve: approve,
        reason: reason,
      );
    } on DeviceAdminException catch (e) {
      error = e.message;
    }
    if (!isClosed) await load();
    return error;
  }
}

class DeviceHistoryState {
  const DeviceHistoryState({
    this.status = LoadStatus.loading,
    this.entries = const [],
    this.error,
    this.offline = false,
  });
  final LoadStatus status;
  final List<DeviceHistoryEntry> entries;
  final String? error;
  final bool offline;
}

class DeviceHistoryCubit extends Cubit<DeviceHistoryState> {
  DeviceHistoryCubit(this._repo, this.uid) : super(const DeviceHistoryState());
  final DeviceAdminRepository _repo;
  final String uid;

  Future<void> load() async {
    emit(const DeviceHistoryState());
    try {
      final e = await _repo.listHistory(uid);
      if (!isClosed) {
        emit(DeviceHistoryState(status: LoadStatus.ready, entries: e));
      }
    } on DeviceAdminException catch (e) {
      if (!isClosed) {
        emit(
          DeviceHistoryState(
            status: LoadStatus.failure,
            error: e.message,
            offline: e.offline,
          ),
        );
      }
    }
  }
}
