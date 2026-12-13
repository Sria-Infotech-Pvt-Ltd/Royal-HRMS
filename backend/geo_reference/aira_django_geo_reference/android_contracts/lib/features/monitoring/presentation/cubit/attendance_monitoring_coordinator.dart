import 'dart:async';

import 'package:flutter_bloc/flutter_bloc.dart';

import '../../../../core/diagnostics/session_diagnostics.dart';
import '../../../../core/errors/app_failure.dart';
import '../../../../core/logging/app_logger.dart';
import '../../../../core/result/result.dart';
import '../../../geofencing/domain/geofence_models.dart';
import '../../../geofencing/domain/geofence_repository.dart';
import '../../../geofencing/domain/permission_gateway.dart';
import '../../../office/domain/office_config.dart';
import '../../../office/domain/office_repository.dart';
import '../../domain/monitoring_eligibility.dart';
import 'monitoring_state.dart';

/// Owns the employee monitoring lifecycle for the whole app, independent of any
/// screen. It never owns authentication: the composition layer feeds it the
/// session derived from AuthBloc ([onSession]); AuthBloc stays the only owner.
///
///  session → observe the server-confirmed office → evaluate eligibility
///  → (permissions) → configure + register the native geofence → expose the
///  CONFIRMED status (read back from the native layer, never assumed).
///
/// Concurrency: `_generation` is bumped (synchronously) by every change of who
/// the session belongs to. Each asynchronous step re-checks it, so a late office
/// result, permission result or native reply of an old session can never start
/// or flip monitoring for a new one. Identical repeated notifications are no-ops,
/// so lifecycle noise cannot create duplicate registrations (the native layer is
/// idempotent as well).
///
/// Persisted native monitoring is not proof of authorization: it is stopped when
/// the session is gone/different, and replaced or stopped once the office is
/// confirmed by the server. While the server cannot be reached, a registration
/// that was authorized for the SAME employee keeps running (documented limitation).
class AttendanceMonitoringCoordinator extends Cubit<MonitoringState> {
  AttendanceMonitoringCoordinator({
    required this._geofence,
    required this._office,
    required this._permissions,
    required this._projectId,
    required this._environment,
    this._firebaseSettings,
    this._syncPollInterval,
    AppLogger? logger,
    SessionDiagnostics? diagnostics,
  }) : _logger = logger ?? AppLogger(),
       _diagnostics = diagnostics ?? const NoopSessionDiagnostics(),
       super(const MonitoringState());

  final GeofenceRepository _geofence;
  final OfficeRepository _office;
  final PermissionGateway _permissions;
  final String _projectId;

  /// `production` or `emulator`.
  final String _environment;
  final NativeFirebaseSettings? _firebaseSettings;

  /// How often the delivery counts are re-read while an employee session exists (background delivery changes them
  /// without any UI event). Null disables polling (tests).
  final Duration? _syncPollInterval;
  Timer? _syncTimer;
  final AppLogger _logger;
  final SessionDiagnostics _diagnostics;
  String? _lastPause;

  /// Never throws: diagnostics must not affect monitoring.
  void _diag(DiagnosticKind kind, String reason) {
    try {
      _diagnostics.record(kind, reason, DiagnosticSource.coordinator);
    } catch (_) {}
  }

  int _generation = 0;
  MonitoringSession? _session;
  StreamSubscription<Result<OfficeConfig?>>? _officeSub;
  OfficeConfig? _lastOffice;
  bool _officeLoaded = false;
  EmployeeMonitoringConfig? _applied;

  /// For tests: the session this coordinator currently serves.
  MonitoringSession? get session => _session;

  /// Emits [s], carrying the last known delivery status along (it is orthogonal to the
  /// monitoring status) unless the session ended.
  void _safeEmit(MonitoringState s, {bool keepSync = true}) {
    if (isClosed) return;
    var next = keepSync && s.sync == null ? s.copyWith(sync: state.sync) : s;
    // Presence is refreshed by the status poll; a status change alone does not resolve it.
    if (keepSync && next.presence == Presence.unknown) {
      next = next.copyWith(presence: state.presence);
    }
    final tz = _lastOffice?.timezone;
    if (next.officeTimezone == null && tz != null) {
      next = next.copyWith(officeTimezone: tz);
    }
    final office = _lastOffice;
    if (office != null && next.officeName == null) {
      next = next.copyWith(
        officeName: office.name,
        officeLatitude: office.latitude,
        officeLongitude: office.longitude,
        officeRadiusMeters: office.radiusMeters,
      );
    }
    emit(next);
  }

  // ------------------------------------------------------------------ session

  /// Feeds the authenticated session; `null` means "no authorization" (signed
  /// out, access denied, signing out). Call only with SETTLED auth states.
  Future<void> onSession(MonitoringSession? session) async {
    if (isClosed) return;
    final current = _session;
    if (session != null &&
        current != null &&
        session.uid == current.uid &&
        session.sessionId == current.sessionId &&
        session.role == current.role &&
        session.isActive == current.isActive) {
      return; // duplicate lifecycle notification
    }
    // Invalidate everything belonging to the previous session, synchronously.
    final generation = ++_generation;
    if (session == null || !session.isEligibleEmployee) {
      // Only an ended/ineligible session is worth a record (not the initial signed-out notification).
      if (current != null || _applied != null) {
        _diag(
          DiagnosticKind.monitoringStopped,
          session == null ? 'session_cleared' : 'not_eligible',
        );
      }
    }
    _lastPause = null;
    await _officeSub?.cancel();
    _officeSub = null;
    _lastOffice = null;
    _officeLoaded = false;
    _session = session;

    if (session == null || !session.isEligibleEmployee) {
      _applied = null;
      _safeEmit(const MonitoringState(), keepSync: false);
      // Logout, loss of authorization or an administrator: nothing of a previous
      // employee may keep monitoring, and no new delivery attempt may run under
      // the previous session. Queued events are kept natively.
      _stopSyncPolling();
      await _geofence.clearSyncIdentity();
      await _stopNative('session ended');
      return;
    }

    _applied = null;
    _safeEmit(
      const MonitoringState(status: MonitoringStatus.checking),
      keepSync: false,
    );
    // Delivery follows the authenticated employee (never a credential): from now on only
    // this employee's queued events may be sent.
    await _geofence.setSyncIdentity(
      EmployeeSyncIdentity(
        employeeUid: session.uid,
        projectId: _projectId,
        environment: _environment,
        firebase: _firebaseSettings,
      ),
    );
    if (generation != _generation || isClosed) return;
    _startSyncPolling(generation);
    // Monitoring left behind by ANOTHER employee must not continue.
    final status = await _geofence.getStatus();
    if (generation != _generation || isClosed) return;
    final snapshot = status.valueOrNull;
    if (snapshot != null &&
        snapshot.isEmployeeMode &&
        snapshot.monitoringEnabled &&
        snapshot.ownerUid != session.uid) {
      await _stopNative('different owner');
      if (generation != _generation || isClosed) return;
    }
    _subscribeOffice(generation);
  }

  void _subscribeOffice(int generation) {
    unawaited(_officeSub?.cancel());
    _officeSub = _office.watchOffice().listen((result) {
      if (generation != _generation || isClosed) return; // stale
      result.when(
        success: (office) {
          _officeLoaded = true;
          _lastOffice = office;
          unawaited(_apply(generation));
        },
        failure: (f) => unawaited(_onOfficeFailure(generation, f)),
      );
    });
  }

  Future<void> _onOfficeFailure(int generation, AppFailure failure) async {
    _logger.warning('Office observation failed (${failure.code})');
    final session = _session;
    if (session == null) return;
    // Authorized earlier in this run, or persisted for the same employee?
    var previouslyAuthorized = _applied != null;
    if (!previouslyAuthorized) {
      final native = (await _geofence.getStatus()).valueOrNull;
      if (generation != _generation || isClosed) return;
      previouslyAuthorized =
          native != null &&
          native.isEmployeeMode &&
          native.ownerUid == session.uid &&
          native.monitoringActive;
    }
    _safeEmit(
      state.copyWith(
        status: previouslyAuthorized
            ? MonitoringStatus.offlineAuthorized
            : MonitoringStatus.error,
        failure: failure,
      ),
    );
  }

  // -------------------------------------------------------------- evaluation

  /// Re-evaluates eligibility from the last server-confirmed office and the
  /// device state, and starts/replaces/stops native monitoring accordingly.
  Future<void> _apply(int generation) async {
    await _applyMonitoring(generation);
    await _refreshSync(generation);
  }

  Future<void> _applyMonitoring(int generation) async {
    final session = _session;
    if (session == null) return;
    final office = _lastOffice;
    final deviceResult = await _geofence.getStatus();
    if (generation != _generation || isClosed) return;
    final device = deviceResult.valueOrNull;
    if (device == null) {
      _safeEmit(
        state.copyWith(
          status: MonitoringStatus.error,
          failure: deviceResult.failureOrNull,
        ),
      );
      return;
    }
    final eligibility = MonitoringEligibility.evaluate(
      session: session,
      officeLoaded: _officeLoaded,
      office: office,
      device: device,
    );
    switch (eligibility) {
      case MonitoringStatus.officeNotConfigured:
      case MonitoringStatus.officeInactive:
        // The previously authorized registration is obsolete.
        _applied = null;
        _diag(DiagnosticKind.monitoringStopped, eligibility.name);
        await _stopNative('office unavailable');
        if (generation != _generation || isClosed) return;
        _safeEmit(
          MonitoringState(
            status: eligibility,
            officeConfigVersion: office?.configVersion,
          ),
        );
      case MonitoringStatus.deviceNotAuthorized:
        _applied = null;
        _diag(DiagnosticKind.monitoringStopped, 'device_not_authorized');
        await _stopNative('device not authorized');
        if (generation != _generation || isClosed) return;
        _safeEmit(
          const MonitoringState(status: MonitoringStatus.deviceNotAuthorized),
        );
      case MonitoringStatus.starting:
        await _start(generation, session, office!, device);
      case MonitoringStatus.checking:
      case MonitoringStatus.notApplicable:
        break;
      default:
        // A permission / location-services prerequisite is missing. A
        // registration may still exist natively but cannot deliver events.
        // Forget the applied config so restoring the prerequisite re-registers.
        _applied = null;
        if (_lastPause != eligibility.name) {
          _lastPause = eligibility.name;
          _diag(DiagnosticKind.monitoringPaused, eligibility.name);
        }
        _safeEmit(
          MonitoringState(
            status: eligibility,
            needsSettings:
                state.needsSettings &&
                eligibility != MonitoringStatus.locationServicesDisabled,
            officeConfigVersion: office?.configVersion,
          ),
        );
    }
  }

  Future<void> _start(
    int generation,
    MonitoringSession session,
    OfficeConfig office,
    MonitoringSnapshot device,
  ) async {
    final config = MonitoringEligibility.configFor(
      session: session,
      office: office,
      projectId: _projectId,
      environment: _environment,
    );
    // Already registered for exactly this: no native call, no duplicate.
    if (config == _applied &&
        device.isEmployeeMode &&
        device.ownerUid == session.uid &&
        device.monitoringActive &&
        device.officeConfigVersion == config.officeConfigVersion) {
      _safeEmit(
        MonitoringState(
          status: MonitoringStatus.active,
          officeConfigVersion: config.officeConfigVersion,
        ),
      );
      return;
    }
    _safeEmit(
      MonitoringState(
        status: MonitoringStatus.starting,
        officeConfigVersion: config.officeConfigVersion,
      ),
    );
    final result = await _geofence.startEmployeeMonitoring(config);
    if (generation != _generation || isClosed) {
      return; // session changed meanwhile
    }
    if (result.isFailure) {
      final failure = result.failureOrNull!;
      _logger.warning('Employee monitoring start failed (${failure.code})');
      _applied = null;
      _safeEmit(_stateForStartFailure(failure, config));
      return;
    }
    _applied = config;
    // Report what the native layer CONFIRMS, not what was requested.
    final confirmed = (await _geofence.getStatus()).valueOrNull;
    if (generation != _generation || isClosed) return;
    final ok =
        confirmed != null &&
        confirmed.isEmployeeMode &&
        confirmed.ownerUid == session.uid &&
        confirmed.monitoringActive;
    _safeEmit(
      ok
          ? MonitoringState(
              status: MonitoringStatus.active,
              officeConfigVersion: config.officeConfigVersion,
            )
          : MonitoringState(
              status: MonitoringStatus.error,
              failure: AppFailure.of(
                FailureCategory.platform,
                reason: 'monitoring_not_confirmed',
                message:
                    confirmed?.lastError ??
                    'Monitoring could not be confirmed on this device.',
              ),
            ),
    );
  }

  MonitoringState _stateForStartFailure(
    AppFailure failure,
    EmployeeMonitoringConfig config,
  ) {
    final status = switch (failure.code) {
      'permission/permission_fine' =>
        MonitoringStatus.locationPermissionRequired,
      'permission/permission_background' =>
        MonitoringStatus.backgroundLocationRequired,
      'locationUnavailable/disabled' =>
        MonitoringStatus.locationServicesDisabled,
      _ => MonitoringStatus.error,
    };
    return MonitoringState(
      status: status,
      failure: status == MonitoringStatus.error ? failure : null,
    );
  }

  /// Reads this employee's delivery queue state (counts only) into the state.
  Future<void> _refreshSync(int generation) async {
    final session = _session;
    if (session == null || !session.isEligibleEmployee) return;
    final result = await _geofence.getSyncStatus(session.uid);
    if (generation != _generation || isClosed) return;
    final status = result.valueOrNull;
    // The device's own presence state, only while the registration is THIS employee's and enabled.
    final device = (await _geofence.getStatus()).valueOrNull;
    if (generation != _generation || isClosed) return;
    final presence =
        device != null &&
            device.isEmployeeMode &&
            device.monitoringEnabled &&
            device.ownerUid == session.uid
        ? device.presence
        : Presence.unknown;
    final next = state.copyWith(
      sync: status != null && status.applicable ? status : null,
      presence: presence,
    );
    if (next != state) emit(next);
  }

  /// Re-reads this phone's presence and delivery counts now (a new local event was just recorded), without waiting
  /// for the periodic status poll. No native registration change.
  Future<void> refreshDeviceStatus() async {
    final session = _session;
    if (session == null || !session.isEligibleEmployee || isClosed) return;
    await _refreshSync(_generation);
  }

  void _startSyncPolling(int generation) {
    final every = _syncPollInterval;
    _syncTimer?.cancel();
    if (every == null) return;
    _syncTimer = Timer.periodic(every, (_) {
      if (generation != _generation || isClosed) return _stopSyncPolling();
      unawaited(_refreshSync(generation));
    });
  }

  void _stopSyncPolling() {
    _syncTimer?.cancel();
    _syncTimer = null;
  }

  Future<void> _stopNative(String why) async {
    final result = await _geofence.stopEmployeeMonitoring();
    if (result.isFailure) {
      _logger.warning('Stopping employee monitoring failed ($why)');
    }
  }

  // ------------------------------------------------------------- user actions

  /// Requests the missing permissions in the Android-supported order:
  /// foreground (precise) first, background second. Never requests anything else.
  Future<void> requestPermissions() async {
    final session = _session;
    if (session == null || !session.isEligibleEmployee) return;
    if (state.requestingPermission) {
      return; // duplicate taps
    }
    final generation = _generation;
    _safeEmit(state.copyWith(requestingPermission: true, needsSettings: false));
    var needsSettings = false;

    var device = (await _geofence.getStatus()).valueOrNull;
    if (generation != _generation || isClosed) return;
    if (device != null && !device.fineGranted) {
      final fg = await _permissions.requestForeground();
      if (generation != _generation || isClosed) return;
      if (fg == PermissionOutcome.permanentlyDenied) needsSettings = true;
      if (fg == PermissionOutcome.granted) {
        device = (await _geofence.getStatus()).valueOrNull;
        if (generation != _generation || isClosed) return;
        // Approximate-only grant: the user must pick "Precise" in settings.
        if (device != null && !device.fineGranted) needsSettings = true;
      }
    }
    if (!needsSettings && device != null && device.fineGranted) {
      if (!device.backgroundGranted) {
        final bg = await _permissions.requestBackground();
        if (generation != _generation || isClosed) return;
        if (bg != PermissionOutcome.granted) needsSettings = true;
      }
    }
    _safeEmit(
      state.copyWith(requestingPermission: false, needsSettings: needsSettings),
    );
    await _apply(generation);
  }

  Future<void> openSettings() => _permissions.openSettings();

  /// Coming back from settings or the background: permissions and location
  /// services may have changed, and a failed office observation is retried.
  Future<void> onAppResumed() async {
    final session = _session;
    if (session == null || !session.isEligibleEmployee) return;
    final generation = _generation;
    // A resume is a cheap, deduplicated trigger for delivery as well.
    await _geofence.requestSync();
    if (generation != _generation || isClosed) return;
    if (_officeSub == null || state.status == MonitoringStatus.error) {
      _subscribeOffice(generation);
      await _refreshSync(generation);
      return;
    }
    if (_officeLoaded) {
      await _apply(generation);
    } else {
      await _refreshSync(generation);
    }
  }

  Future<void> retry() async {
    final session = _session;
    if (session == null || !session.isEligibleEmployee) return;
    final generation = _generation;
    _safeEmit(const MonitoringState(status: MonitoringStatus.checking));
    _subscribeOffice(generation);
  }

  @override
  Future<void> close() async {
    _generation++;
    _stopSyncPolling();
    await _officeSub?.cancel();
    _officeSub = null;
    return super.close();
  }
}
