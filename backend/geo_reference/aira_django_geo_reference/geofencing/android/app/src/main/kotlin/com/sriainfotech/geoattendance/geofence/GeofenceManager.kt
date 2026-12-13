package com.sriainfotech.geoattendance.geofence

import android.Manifest
import android.annotation.SuppressLint
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.location.Location
import android.location.LocationManager
import android.os.Build
import androidx.core.content.ContextCompat
import com.google.android.gms.common.api.ApiException
import com.google.android.gms.location.CurrentLocationRequest
import com.google.android.gms.location.Geofence
import com.google.android.gms.location.GeofencingRequest
import com.google.android.gms.location.LocationServices
import com.google.android.gms.location.Priority
import com.google.android.gms.tasks.CancellationTokenSource

class GeofenceManager(private val context: Context) {
    private val store: GeofenceStore = SqliteGeofenceStore.get(context)
    private val debuggable =
        (context.applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0
    private val processor = GeofenceProcessor(store) { event ->
        // Only real employee events are ever delivered; lab/legacy events never trigger sync.
        if (event.monitoringMode == MonitoringMode.EMPLOYEE) SyncScheduler(context.applicationContext).enqueue()
    }
    private val client = LocationServices.getGeofencingClient(context)
    private val health = RegistrationHealth(SqliteGeofenceStore.database(context))
    private val memo = PresenceMemoStore(SqliteGeofenceStore.database(context))

    /** Remembers the last known presence of the active employee registration before it is ended/replaced. */
    private fun rememberPresence() {
        val cur = currentRegistration() ?: return
        if (cur.endedAtMs != null) return
        PresenceMemoStore.of(cur, store.presence(), System.currentTimeMillis())?.let { runCatching { memo.save(it) } }
    }

    private fun granted(p: String) =
        ContextCompat.checkSelfPermission(context, p) == PackageManager.PERMISSION_GRANTED

    fun fineGranted() = granted(Manifest.permission.ACCESS_FINE_LOCATION)
    fun coarseGranted() = granted(Manifest.permission.ACCESS_COARSE_LOCATION)
    fun backgroundGranted() =
        Build.VERSION.SDK_INT < Build.VERSION_CODES.Q || granted(Manifest.permission.ACCESS_BACKGROUND_LOCATION)

    fun locationEnabled(): Boolean =
        (context.getSystemService(Context.LOCATION_SERVICE) as LocationManager).isLocationEnabled

    private fun pendingIntent(): PendingIntent {
        val intent = Intent(context, GeofenceReceiver::class.java).setAction(GeofenceReceiver.ACTION)
        // Must be mutable: Play Services adds the transition extras to this intent.
        return PendingIntent.getBroadcast(
            context, 0, intent, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_MUTABLE,
        )
    }

    private fun describe(e: Exception): String {
        val code = (e as? ApiException)?.statusCode
        return when (code) {
            1000 -> "GEOFENCE_NOT_AVAILABLE (1000): location services off or unavailable"
            1001 -> "GEOFENCE_TOO_MANY_GEOFENCES (1001)"
            1002 -> "GEOFENCE_TOO_MANY_PENDING_INTENTS (1002)"
            1004 -> "GEOFENCE_INSUFFICIENT_LOCATION_PERMISSION (1004)"
            else -> "Geofence registration failed: ${e.message ?: e.javaClass.simpleName}" +
                (if (code != null) " (code $code)" else "")
        }
    }

    /** Privacy-safe diagnostic (allow-listed codes only). Never throws. */
    private fun diag(kind: String, reason: String) {
        runCatching { SessionDiagnostics.get(context).record(kind, reason, "NATIVE_MONITOR") }
    }

    private fun preconditionKind(err: String): Pair<String, String> = when {
        err.startsWith("LOCATION_DISABLED") -> "LOCATION_DISABLED" to "location_disabled"
        err.startsWith("PERMISSION_BACKGROUND") -> "PERMISSION_UNAVAILABLE" to "background"
        else -> "PERMISSION_UNAVAILABLE" to "fine"
    }

    private fun precondition(): String? = when {
        !fineGranted() -> "PERMISSION_FINE: precise location permission is required"
        !backgroundGranted() -> "PERMISSION_BACKGROUND: background location (\"Allow all the time\") is required"
        !locationEnabled() -> "LOCATION_DISABLED: device location service is off"
        else -> null
    }

    @SuppressLint("MissingPermission")
    private fun addGeofence(cfg: OfficeConfig, onResult: (String?) -> Unit) {
        val geofence = Geofence.Builder()
            .setRequestId(GeofenceProcessor.requestId(store.generation()))
            .setCircularRegion(cfg.latitude, cfg.longitude, cfg.radiusMeters.toFloat())
            .setExpirationDuration(Geofence.NEVER_EXPIRE)
            .setTransitionTypes(Geofence.GEOFENCE_TRANSITION_ENTER or Geofence.GEOFENCE_TRANSITION_EXIT)
            .build()
        // No initial trigger: the initial state comes from an explicit one-shot location check.
        val request = GeofencingRequest.Builder().setInitialTrigger(0).addGeofence(geofence).build()
        // Only called when the registration is new or may be missing (see RegistrationDecision). Same request ID +
        // remove-first guarantees a single geofence (no duplicates). INITIAL_TRIGGER 0: Play Services emits no synthetic
        // ENTER on (re)add, so a same-generation re-add can never create an initial-presence/transition event.
        client.removeGeofences(pendingIntent()).addOnCompleteListener {
            client.addGeofences(request, pendingIntent())
                .addOnSuccessListener { onResult(null) }
                .addOnFailureListener { onResult(describe(it)) }
        }
    }

    /** Best-effort removal so a failed start/replace never leaves an orphan native geofence. */
    private fun removeQuietly() {
        client.removeGeofences(pendingIntent())
    }

    private fun currentRegistration() = store.registration(store.generation())

    /**
     * Starts (or replaces) monitoring. [onResult] receives an error string or null on success.
     * Any change of owner or office configuration starts a NEW registration generation, so
     * delayed callbacks of the previous one are recognised as obsolete.
     */
    fun start(config: MonitoringConfig, onResult: (String?) -> Unit) {
        if (deviceRevoked()) {
            onResult("DEVICE_NOT_AUTHORIZED: this phone is not the registered device")
            return
        }
        val op = guard.begin()
        diag("REGISTRATION_REQUESTED", "start")
        val cfg = config.office()
        val current = currentRegistration()
        val decision = MonitoringPolicy.decideStart(
            config, current, store.monitoringEnabled(), store.registered(), debuggable,
        )
        if (decision is StartDecision.Refuse) {
            onResult(decision.message)
            return
        }
        val unchanged = decision is StartDecision.Unchanged
        var carried: Presence? = null
        if (!unchanged) {
            // A live registration being replaced (e.g. office version bump): remember what it knew. A registration that was
            // already disabled remembered its presence when it was disabled (stop / failed precondition).
            if (store.monitoringEnabled()) rememberPresence()
            carried = PresenceCarryOver.decide(memo.load(), config, System.currentTimeMillis())
            store.transaction {
                val now = System.currentTimeMillis()
                // The previous registration ends; its generation can no longer produce events.
                current?.let { store.endRegistration(it.generation, now) }
                val next = store.generation() + 1
                store.setGeneration(next)
                store.setOffice(cfg)
                store.saveRegistration(
                    RegistrationRecord(
                        generation = next, mode = config.mode, employeeUid = config.employeeUid,
                        projectId = config.projectId, environment = config.environment, officeId = config.officeId,
                        officeConfigVersion = config.officeConfigVersion, latitude = config.latitude,
                        longitude = config.longitude, radiusMeters = config.radiusMeters,
                        timezone = config.timezone, createdAtMs = now,
                    ),
                )
                // Never across owners/offices/geometry/days; the SAME employee+office+geometry keeps what it knew (verified below).
                store.setPresence(carried ?: Presence.UNKNOWN)
            }
        }
        val err = precondition()
        if (err != null) {
            health.markDirty(err)
            preconditionKind(err).let { diag(it.first, it.second) }
            rememberPresence()
            store.setMonitoringEnabled(false); store.setRegistered(false); store.setLastError(err)
            store.endRegistration(store.generation(), System.currentTimeMillis())
            removeQuietly()
            onResult(err); return
        }
        val generationAtStart = store.generation()
        val plan = RegistrationDecision.decide(
            RegistrationInputs(
                enabled = store.monitoringEnabled(), hasActiveRegistration = unchanged, configEqual = unchanged,
                registered = store.registered(), dirtyReason = health.dirtyReason(), boot = false,
                lastRegisteredAtMs = health.lastRegisteredAtMs(), nowMs = health.now(), presence = store.presence(),
            ).let { if (unchanged) it else it.copy(enabled = false) },
        )
        if (plan.action == RegistrationAction.KEEP) {
            // Valid registration of the same configuration: leave Play Services untouched (no remove/add, no reset).
            onResult(null)
            if (plan.recoverInitial) checkInitialState(ObservationKind.INITIAL, Source.INITIAL_LOCATION_CHECK, cfg, generationAtStart)
            return
        }
        val startedAt = health.now()
        addGeofence(cfg) { regErr ->
            if (!guard.isCurrent(op)) {
                // Superseded. Only a trailing Stop may remove; a newer start owns the registration.
                if (guard.shouldRemoveWhenSuperseded()) removeQuietly()
                onResult("Superseded by a newer monitoring request")
                return@addGeofence
            }
            if (regErr != null) {
                diag("REGISTRATION_FAILED", "add_geofence_failed")
                health.markDirty(regErr)
                rememberPresence()
                store.setMonitoringEnabled(false); store.setRegistered(false); store.setLastError(regErr)
                store.endRegistration(generationAtStart, System.currentTimeMillis())
                removeQuietly()
                onResult(regErr)
                return@addGeofence
            }
            store.transaction {
                store.setMonitoringEnabled(true); store.setRegistered(true); store.setLastError(null)
            }
            health.registrationSucceeded(startedAt)
            diag("REGISTRATION_OK", "registered")
            onResult(null)
            // A new registration, or an unchanged one whose initial check never completed (presence still
            // UNKNOWN: process died / no fix / permission was missing): run the one-shot check.
            if (carried != null) {
                // Presence was carried over: verify with one fix (RECONCILE keeps the previous state; same state records
                // nothing, a different precise state records a non-boundary RECONCILIATION - never a fabricated boundary).
                checkInitialState(ObservationKind.RECONCILE, Source.BOOT_RECONCILIATION, cfg, generationAtStart)
            } else if (!unchanged || plan.recoverInitial) {
                checkInitialState(ObservationKind.INITIAL, Source.INITIAL_LOCATION_CHECK, cfg, generationAtStart)
            }
        }
    }

    /**
     * Stops monitoring if [caller] owns it. Disabling is persisted FIRST so late callbacks are
     * ignored. No artificial check-out is ever generated, and recorded events are kept.
     */
    fun stop(caller: String = MonitoringMode.LAB, onResult: (String?) -> Unit) {
        val current = currentRegistration()
        when (val d = MonitoringPolicy.decideStop(caller, current, store.monitoringEnabled())) {
            is StopDecision.Refuse -> { onResult(d.message); return }
            StopDecision.NotOwner -> { onResult(null); return }
            StopDecision.Proceed -> Unit
        }
        guard.beginStop()
        diag("MONITORING_STOPPED", "stop_requested")
        rememberPresence()
        store.transaction {
            store.setMonitoringEnabled(false); store.setPresence(Presence.UNKNOWN)
            current?.let { store.endRegistration(it.generation, System.currentTimeMillis()) }
        }
        client.removeGeofences(pendingIntent())
            .addOnSuccessListener { store.setRegistered(false); onResult(null) }
            .addOnFailureListener {
                val m = "Failed to remove geofence: ${it.message}"
                store.setLastError(m); onResult(m)
            }
    }

    /**
     * Resumes an already-enabled geofence. Never enables monitoring. [reconcile] marks BOOT_COMPLETED /
     * MY_PACKAGE_REPLACED (Android cleared the geofences): always re-added. On a normal resume a valid registration is
     * left untouched; it is re-added only when [RegistrationDecision] says it may be missing.
     */
    fun restore(reconcile: Boolean, onResult: (String?) -> Unit = {}) {
        if (deviceRevoked()) { onResult(null); return } // never resumes on a phone the server rejected
        val current = currentRegistration()
        when (val d = MonitoringPolicy.decideRestore(current, store.monitoringEnabled(), debuggable)) {
            is RestoreDecision.Skip -> {
                if (d.disable) {
                    store.setMonitoringEnabled(false); store.setRegistered(false)
                }
                onResult(null); return
            }
            RestoreDecision.Restore -> Unit
        }
        val cfg = store.office()
        if (cfg == null) { onResult(null); return }
        val op = guard.begin()
        val err = precondition()
        if (err != null) {
            health.markDirty(err)
            SessionDiagnostics.get(context).record("MONITORING_PAUSED", "precondition_failed", "NATIVE_MONITOR")
            preconditionKind(err).let { diag(it.first, it.second) }
            store.setRegistered(false); store.setLastError("Monitoring paused: $err"); onResult(err); return
        }
        val generationAtStart = store.generation()
        val plan = RegistrationDecision.decide(
            RegistrationInputs(
                enabled = true, hasActiveRegistration = true, configEqual = true,
                registered = store.registered(), dirtyReason = health.dirtyReason(), boot = reconcile,
                lastRegisteredAtMs = health.lastRegisteredAtMs(), nowMs = health.now(), presence = store.presence(),
            ),
        )
        if (plan.action == RegistrationAction.KEEP) {
            if (plan.recoverInitial) {
                checkInitialState(ObservationKind.INITIAL, Source.INITIAL_LOCATION_CHECK, cfg, generationAtStart) { onResult(null) }
            } else onResult(null)
            return
        }
        val startedAt = health.now()
        addGeofence(cfg) { regErr ->
            if (!guard.isCurrent(op) || !store.monitoringEnabled()) {
                // Stopped or replaced while re-registering.
                if (guard.shouldRemoveWhenSuperseded() || (guard.isCurrent(op) && !store.monitoringEnabled())) removeQuietly()
                onResult("Superseded")
                return@addGeofence
            }
            if (regErr != null) {
                health.markDirty(regErr)
                store.setRegistered(false); store.setLastError(regErr); onResult(regErr)
            } else {
                store.setRegistered(true); store.setLastError(null)
                health.registrationSucceeded(startedAt)
                if (plan.recoverInitial) {
                    // The initial check is still pending (interrupted before a result): observed session start.
                    checkInitialState(ObservationKind.INITIAL, Source.INITIAL_LOCATION_CHECK, cfg, generationAtStart) { onResult(null) }
                } else if (reconcile) {
                    // Complete the location check before reporting done (BootReceiver goAsync).
                    checkInitialState(ObservationKind.RECONCILE, Source.BOOT_RECONCILIATION, cfg, generationAtStart) { onResult(null) }
                } else {
                    onResult(null)
                }
            }
        }
    }

    /** Persisted signal that the system registration may be gone (location switched off, GEOFENCE_NOT_AVAILABLE...). */
    fun markRegistrationSuspect(reason: String) = health.markDirty(reason)

    /**
     * One-shot high-accuracy fix with a bounded wait ([LocationPolicy.FRESH_FIX_TIMEOUT_MS]). With [allowLastKnown], a
     * timeout/empty result falls back to getLastLocation ONLY when that fix is fresh (<= 2 min) and precise (<= 100 m);
     * otherwise the result stays "no fix" (presence stays UNKNOWN and the existing recovery retries). Never fabricated.
     */
    @SuppressLint("MissingPermission")
    fun currentLocation(allowLastKnown: Boolean = false, onResult: (Location?, String?) -> Unit) {
        if (!fineGranted() && !coarseGranted()) { onResult(null, "No location permission"); return }
        if (!locationEnabled()) { onResult(null, "Location services are disabled"); return }
        val fused = LocationServices.getFusedLocationProviderClient(context)
        val request = CurrentLocationRequest.Builder()
            .setPriority(Priority.PRIORITY_HIGH_ACCURACY)
            .setDurationMillis(LocationPolicy.FRESH_FIX_TIMEOUT_MS)
            .setMaxUpdateAgeMillis(0) // a genuinely fresh fix, never a cached one
            .build()
        val fallback: (String) -> Unit = { why ->
            if (!allowLastKnown) {
                onResult(null, why)
            } else {
                fused.lastLocation
                    .addOnSuccessListener { l ->
                        val ok = l != null && LocationPolicy.acceptLastKnown(
                            FixSample(0.0, if (l.hasAccuracy()) l.accuracy.toDouble() else null, l.time), System.currentTimeMillis(),
                        )
                        if (ok) onResult(l, null) else onResult(null, "$why (no fresh precise last-known fix)")
                    }
                    .addOnFailureListener { onResult(null, why) }
            }
        }
        fused.getCurrentLocation(request, CancellationTokenSource().token)
            .addOnSuccessListener { l -> if (l != null) onResult(l, null) else fallback("No location fix available") }
            .addOnFailureListener { fallback("Location error: ${it.message}") }
    }

    /** One-shot (not continuous) location check used to establish the starting state. */
    private fun checkInitialState(
        kind: ObservationKind,
        source: String,
        cfg: OfficeConfig,
        generation: Int,
        onDone: () -> Unit = {},
    ) {
        if (kind == ObservationKind.INITIAL && !inFlight.compareAndSet(0, generation)) {
            onDone(); return // an initial check for a registration is already running
        }
        currentLocation(allowLastKnown = true) { loc, err ->
            try {
                if (kind == ObservationKind.INITIAL) inFlight.set(0)
                if (loc == null) {
                    store.setLastError("Initial state unknown: $err"); return@currentLocation
                }
                // Ignore the result if the registration was replaced while waiting for the fix.
                if (store.generation() != generation || store.office() != cfg) return@currentLocation
                // A pending-initial retry must not re-create a presence another path already established.
                if (kind == ObservationKind.INITIAL && store.presence() != Presence.UNKNOWN) return@currentLocation
                val d = FloatArray(1)
                Location.distanceBetween(loc.latitude, loc.longitude, cfg.latitude, cfg.longitude, d)
                val state = LocationPolicy.classify(
                    FixSample(d[0].toDouble(), if (loc.hasAccuracy()) loc.accuracy.toDouble() else null, loc.time),
                    cfg.radiusMeters,
                )
                if (state == Presence.UNKNOWN) {
                    // Imprecise or straddling the boundary: stay UNKNOWN, record nothing, retry via recovery.
                    store.setLastError("Initial state unknown: location too imprecise or too close to the boundary")
                    return@currentLocation
                }
                processor.process(
                    Observation(
                        state, kind, source, loc.latitude, loc.longitude,
                        if (loc.hasAccuracy()) loc.accuracy.toDouble() else null,
                        generation = generation,
                    ),
                )
            } finally {
                onDone()
            }
        }
    }

    /** Debug-only (lab): injects a transition through the real path; refused for employee monitoring. */
    fun injectTransition(enter: Boolean): GeofenceEventRecord? {
        if (!MonitoringPolicy.mayInject(currentRegistration(), debuggable)) return null
        return processor.process(
            Observation(
                if (enter) Presence.INSIDE else Presence.OUTSIDE,
                ObservationKind.BOUNDARY, Source.INJECTED_TEST,
            ),
        )
    }

    /**
     * A native ENTER/EXIT is always accepted (Android already decided it), even with a null/imprecise triggering location.
     * Coordinates are attached only when that location is present and fresh. detected_at is unchanged (now at processing).
     */
    fun processBoundary(
        state: Presence, loc: Location?, generation: Int, callbackReceivedAtMs: Long = System.currentTimeMillis(),
        detectedAtMs: Long? = null,
    ): GeofenceEventRecord? {
        val now = detectedAtMs ?: System.currentTimeMillis()
        val withEvidence = loc != null && LocationPolicy.boundaryEvidence(FixSample(0.0, null, loc.time), now)
        val l = if (withEvidence) loc else null
        val acc = if (l != null && l.hasAccuracy()) l.accuracy.toDouble() else null
        // Origin check (only matters while presence is UNKNOWN; see CallbackOriginPolicy).
        var kind = ObservationKind.BOUNDARY
        var source = Source.GEOFENCE_TRANSITION
        val office = store.office()
        if (office != null && store.presence() == Presence.UNKNOWN) {
            val d = FloatArray(1)
            val sample = l?.let {
                Location.distanceBetween(it.latitude, it.longitude, office.latitude, office.longitude, d)
                FixSample(d[0].toDouble(), acc, it.time)
            }
            when (CallbackOriginPolicy.assess(state, Presence.UNKNOWN, sample, office.radiusMeters, health.lastRegisteredAtMs(), now)) {
                CallbackOrigin.GENUINE -> Unit
                CallbackOrigin.UNCERTAIN -> { kind = ObservationKind.INITIAL; source = Source.INITIAL_LOCATION_CHECK }
                CallbackOrigin.CONTRADICTED -> {
                    store.setLastError("Ignored ${state.name} callback: triggering location contradicts the transition")
                    return null
                }
            }
        }
        val rec = processor.process(
            Observation(
                state, kind, source,
                l?.latitude, l?.longitude, acc,
                nowMs = now,
                generation = generation,
            ),
        )
        if (rec != null) {
            diag("SYNC_EVENT_RECORDED", "recorded")
            runCatching {
                DetectionLatencyLog(java.io.File(context.filesDir, DetectionLatencyLog.FILE))
                    .record(rec.id, rec.detectedAtMs, callbackReceivedAtMs, System.currentTimeMillis(), rec.source)
            }
        }
        return rec
    }

    /**
     * DEBUG/EMULATOR harness (the caller enforces [DebugBoundaryGate]): records a boundary transition for the CURRENT
     * employee registration through the real path (processBoundary: GEOFENCE_TRANSITION / BOUNDARY_TRANSITION, current
     * generation), so the real recordedHook, notification and ledger run. [detectedAtOffsetMs] <= 0 shifts detected_at into
     * the past (bounded to 24 h) to exercise "late" handling. Returns (event, null) or (null, reason).
     */
    fun debugRecordBoundary(type: String, detectedAtOffsetMs: Long = 0): Pair<GeofenceEventRecord?, String?> {
        val reg = currentRegistration()
        if (!store.monitoringEnabled() || reg == null || reg.endedAtMs != null || reg.mode != MonitoringMode.EMPLOYEE) {
            return null to "NO_ACTIVE_EMPLOYEE_REGISTRATION"
        }
        val state = when (type) {
            EventType.CHECK_IN -> Presence.INSIDE
            EventType.CHECK_OUT -> Presence.OUTSIDE
            else -> return null to "INVALID_TYPE"
        }
        val now = System.currentTimeMillis()
        val at = now + offsetMsBounded(detectedAtOffsetMs)
        val rec = processBoundary(state, null, reg.generation, now, at)
        return if (rec == null) null to "NO_TRANSITION: presence already ${store.presence().name}" else rec to null
    }

    private fun offsetMsBounded(v: Long) = v.coerceIn(-24 * 3600_000L, 0L)

    fun store(): GeofenceStore = store

    fun deviceRevoked(): Boolean = SyncIdentityStore(SqliteGeofenceStore.database(context)).deviceRevoked()

    companion object {
        /** Process-wide; Manager instances are created per call/receiver. */
        private val guard = OpGuard()
        private val inFlight = java.util.concurrent.atomic.AtomicInteger(0)
    }
}
