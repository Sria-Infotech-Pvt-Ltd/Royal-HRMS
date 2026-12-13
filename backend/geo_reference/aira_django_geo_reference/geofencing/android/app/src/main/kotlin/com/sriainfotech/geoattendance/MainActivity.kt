package com.sriainfotech.geoattendance

import com.sriainfotech.geoattendance.geofence.AuthDiagnostics
import com.sriainfotech.geoattendance.geofence.ConfigCheck
import com.sriainfotech.geoattendance.geofence.DebugFaults
import com.sriainfotech.geoattendance.geofence.ConfigResult
import com.sriainfotech.geoattendance.geofence.NativeFirebaseConfig
import com.sriainfotech.geoattendance.geofence.NativeFirebaseConfigValidator
import com.sriainfotech.geoattendance.geofence.ProcessFacts
import com.sriainfotech.geoattendance.geofence.EventScope
import com.sriainfotech.geoattendance.geofence.GeofenceEventRecord
import com.sriainfotech.geoattendance.geofence.GeofenceManager
import com.sriainfotech.geoattendance.geofence.MonitoringConfig
import com.sriainfotech.geoattendance.geofence.MonitoringConfigValidator
import com.sriainfotech.geoattendance.geofence.MonitoringMode
import com.sriainfotech.geoattendance.geofence.SyncComponents
import com.sriainfotech.geoattendance.geofence.SyncIdentity
import com.sriainfotech.geoattendance.geofence.SyncScheduler
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodCall
import io.flutter.plugin.common.MethodChannel

class MainActivity : FlutterActivity() {
    private lateinit var manager: GeofenceManager

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        ProcessFacts.flutterEngineConfigured = true
        manager = GeofenceManager(applicationContext)
        flutterEngine.plugins.add(LocationServicesPlugin())
        AppInfoPlugin.register(flutterEngine.dartExecutor.binaryMessenger, applicationContext)
        com.sriainfotech.geoattendance.device.DeviceIdentityPlugin.register(flutterEngine.dartExecutor.binaryMessenger, applicationContext)
        LocalEventsPlugin.register(flutterEngine.dartExecutor.binaryMessenger)
        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "geo_attendance/geofence")
            .setMethodCallHandler { call, result -> handle(call, result) }
        com.sriainfotech.geoattendance.notifications.NotificationChannelHandler.register(flutterEngine.dartExecutor.binaryMessenger, applicationContext)
    }

    private fun reply(result: MethodChannel.Result): (String?) -> Unit =
        { err -> result.success(mapOf("ok" to (err == null), "error" to err)) }

    private fun start(parsed: ConfigResult, result: MethodChannel.Result) = when (parsed) {
        is ConfigResult.Invalid -> result.success(mapOf("ok" to false, "error" to parsed.message))
        is ConfigResult.Ok -> manager.start(parsed.config, reply(result))
    }

    private fun handle(call: MethodCall, result: MethodChannel.Result) {
        if (com.sriainfotech.geoattendance.geofence.SessionDiagnosticsHandler.handle(applicationContext, call, result)) return
        if (call.method == "startEmployeeMonitoring") com.sriainfotech.geoattendance.notifications.AndroidAttendanceNotifier.rememberOfficeName(applicationContext, call.argument("officeId"), call.argument("officeName"))
        when (call.method) {
            "getStatus" -> result.success(status())
            "getDetectionLatency" -> result.success(com.sriainfotech.geoattendance.geofence.DetectionLatencyLog(java.io.File(filesDir, com.sriainfotech.geoattendance.geofence.DetectionLatencyLog.FILE)).json())
            // The lab sees only lab/legacy events; employee events are never exposed through it.
            "getEvents" -> result.success(manager.store().events(EventScope.UNOWNED).map { it.toMap() })
            // Bound to the CURRENT authorized identity: another account's events are never readable through
            // this channel, whatever argument a caller passes (uid + project + environment must all match).
            "getEmployeeEvents" -> {
                val uid = call.argument<String>("employeeUid")
                // Optional lower bound (epoch ms): the dashboard only needs today's events, not the whole history.
                val sinceMs = call.argument<Number>("sinceMs")?.toLong() ?: 0L
                val identity = SyncComponents.identities(applicationContext).current()
                result.success(
                    if (uid.isNullOrBlank() || identity == null || identity.employeeUid != uid || !nativeUserMatches(identity)) {
                        emptyList<Map<String, Any?>>()
                    } else {
                        manager.store().events(EventScope.EMPLOYEE)
                            .filter { it.employeeUid == uid && it.projectId == identity.projectId && it.environment == identity.environment && it.detectedAtMs >= sinceMs }
                            .map { it.toMap() }
                    },
                )
            }
            "setSyncIdentity" -> {
                val uid = call.argument<String>("employeeUid")
                val project = call.argument<String>("projectId")
                val env = call.argument<String>("environment")
                val fb = call.argument<Map<String, Any?>>("firebase")
                val config = fb?.let {
                    NativeFirebaseConfig(
                        environment = env ?: "", appName = it["appName"] as? String ?: "", projectId = project ?: "",
                        applicationId = it["applicationId"] as? String, apiKey = it["apiKey"] as? String,
                        emulatorHost = it["emulatorHost"] as? String, authPort = (it["authPort"] as? Number)?.toInt(),
                        firestorePort = (it["firestorePort"] as? Number)?.toInt(),
                        functionsPort = (it["functionsPort"] as? Number)?.toInt(),
                    )
                }
                val checked = config?.let { NativeFirebaseConfigValidator.validate(it, SyncComponents.debuggable(applicationContext)) }
                if (uid.isNullOrBlank() || uid.length > 128 || uid.contains('/') || project.isNullOrBlank() ||
                    (env != "production" && env != "emulator")
                ) {
                    result.success(mapOf("ok" to false, "error" to "INVALID_CONFIG: sync identity"))
                } else if (checked !is ConfigCheck.Valid) {
                    result.success(
                        mapOf("ok" to false, "error" to "INVALID_CONFIG: firebase " + ((checked as? ConfigCheck.Invalid)?.field ?: "missing")),
                    )
                } else {
                    SyncComponents.firebaseConfigs(applicationContext).save(checked.config)
                    SyncComponents.identities(applicationContext).set(SyncIdentity(uid, project, env!!))
                    SyncScheduler(applicationContext).enqueue()
                    result.success(mapOf("ok" to true, "error" to null))
                }
            }
            // Logout / loss of authorization: no new delivery attempt under the previous session. Events are kept.
            "clearSyncIdentity" -> {
                SyncComponents.identities(applicationContext).clear()
                SyncComponents.firebaseConfigs(applicationContext).clear()
                result.success(mapOf("ok" to true, "error" to null))
            }
            // Device binding: an authorized (or unrestricted) session was established; uploads and monitoring may resume.
            "clearDeviceRevoked" -> {
                SyncComponents.identities(applicationContext).setDeviceRevoked(false)
                SyncScheduler(applicationContext).enqueue()
                result.success(mapOf("ok" to true, "error" to null))
            }
            // A different employee's own server-confirmed state (unrestricted/authorized) lifts a flag owned by someone else.
            "clearDeviceRevokedForOtherEmployee" -> {
                val uid = call.argument<String>("uid")
                if (uid.isNullOrEmpty()) {
                    result.success(mapOf("ok" to false, "error" to "uid"))
                } else {
                    val cleared = SyncComponents.identities(applicationContext).clearDeviceRevokedForOtherEmployee(uid)
                    if (cleared) SyncScheduler(applicationContext).enqueue()
                    result.success(mapOf("ok" to true, "cleared" to cleared, "error" to null))
                }
            }
            "requestSync" -> {
                SyncScheduler(applicationContext).enqueue()
                result.success(mapOf("ok" to true, "error" to null))
            }
            "getSyncStatus" -> syncStatus(call.argument<String>("employeeUid"), result)
            // Debug lab monitoring (no owner, environment "lab").
            "startMonitoring" -> start(
                MonitoringConfigValidator.lab(
                    call.argument<Double>("latitude"), call.argument<Double>("longitude"),
                    call.argument<Double>("radiusMeters"),
                ),
                result,
            )
            // Authenticated employee monitoring (ownership captured natively at detection time).
            "startEmployeeMonitoring" -> start(
                MonitoringConfigValidator.employee(
                    employeeUid = call.argument<String>("employeeUid"),
                    projectId = call.argument<String>("projectId"),
                    environment = call.argument<String>("environment"),
                    officeId = call.argument<String>("officeId"),
                    officeConfigVersion = call.argument<Int>("officeConfigVersion"),
                    latitude = call.argument<Double>("latitude"),
                    longitude = call.argument<Double>("longitude"),
                    radiusMeters = call.argument<Double>("radiusMeters"),
                    timezone = call.argument<String>("timezone"),
                ),
                result,
            )
            "stopMonitoring" -> manager.stop(MonitoringMode.LAB, reply(result))
            "stopEmployeeMonitoring" -> manager.stop(MonitoringMode.EMPLOYEE, reply(result))
            "restoreMonitoring" -> manager.restore(reconcile = false) { result.success(status()) }
            "getCurrentLocation" -> manager.currentLocation { loc, err ->
                if (loc == null) {
                    result.success(mapOf("ok" to false, "error" to err))
                } else {
                    result.success(
                        mapOf(
                            "ok" to true, "latitude" to loc.latitude, "longitude" to loc.longitude,
                            "accuracyMeters" to if (loc.hasAccuracy()) loc.accuracy.toDouble() else null,
                        ),
                    )
                }
            }
            // Lab/legacy events only: employee events are never deleted by the lab.
            "clearEvents" -> { manager.store().clearUnownedEvents(); result.success(null) }
            "debugInject" -> {
                if ((applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) == 0) {
                    result.error("NOT_ALLOWED", "Debug only", null)
                } else {
                    val e = manager.injectTransition(call.argument<Boolean>("enter") == true)
                    result.success(e?.toMap())
                }
            }
            // DEBUG-ONLY (debuggable build AND emulator Firebase config): records a boundary through the real path.
            "debugRecordBoundary" -> {
                val debuggable = SyncComponents.debuggable(applicationContext)
                val cfg = (SyncComponents.firebaseConfigs(applicationContext).load(debuggable) as? ConfigCheck.Valid)?.config
                val refusal = com.sriainfotech.geoattendance.geofence.DebugBoundaryGate.check(debuggable, cfg)
                if (refusal != null) {
                    result.error("NOT_ALLOWED", refusal, null)
                } else {
                    val (e, err) = manager.debugRecordBoundary(
                        call.argument<String>("type") ?: "", (call.argument<Number>("detectedAtOffsetMs") ?: 0).toLong(),
                    )
                    result.success(if (e != null) e.toMap() + ("ok" to true) else mapOf("ok" to false, "error" to err))
                }
            }
            // DEBUG-ONLY auth diagnostics (refuse in non-debuggable builds): run the real provider in-process / via WorkManager.
            "debugResolveSession" -> {
                if (!SyncComponents.debuggable(applicationContext)) {
                    result.error("NOT_ALLOWED", "Debug only", null)
                } else {
                    val force = call.argument<Boolean>("forceRefresh") == true
                    Thread {
                        val m = AuthDiagnostics.run(applicationContext, force)
                        runOnUiThread { result.success(m) }
                    }.start()
                }
            }
            // DEBUG-ONLY failure seam: the next [count] real calls succeed on the server but their ACK is dropped client-side.
            "debugSetOutage" -> {
                if (!SyncComponents.debuggable(applicationContext)) {
                    result.error("NOT_ALLOWED", "Debug only", null)
                } else {
                    DebugFaults.outage = call.argument<Boolean>("enabled") == true
                    result.success(mapOf("ok" to true, "error" to null))
                }
            }
            "debugDropNextAcks" -> {
                if (!SyncComponents.debuggable(applicationContext)) {
                    result.error("NOT_ALLOWED", "Debug only", null)
                } else {
                    DebugFaults.dropNextAcks = (call.argument<Number>("count") ?: 0).toInt().coerceIn(0, 10)
                    result.success(mapOf("ok" to true, "error" to null))
                }
            }
            "debugScheduleAuthDiagnostic" -> {
                val ok = AuthDiagnostics.scheduleWorker(
                    applicationContext, (call.argument<Number>("delaySeconds") ?: 5).toLong(), call.argument<Boolean>("forceRefresh") == true,
                )
                if (ok) result.success(mapOf("ok" to true, "error" to null)) else result.error("NOT_ALLOWED", "Debug only", null)
            }
            else -> result.notImplemented()
        }
    }

    /** The channel only exposes events while the SDK's persisted native user is the identity's employee (same project/env). */
    private fun nativeUserMatches(identity: SyncIdentity): Boolean {
        val config = (SyncComponents.firebaseConfigs(applicationContext).load(SyncComponents.debuggable(applicationContext)) as? ConfigCheck.Valid)?.config
            ?: return false
        if (config.projectId != identity.projectId || config.environment != identity.environment) return false
        val uid = SyncComponents.nativeFirebase(applicationContext).open(config)?.second?.currentUid()
        return uid == identity.employeeUid
    }

    /** Counts for the CURRENT sync identity only (and only if the caller asks for that same employee). */
    private fun syncStatus(requestedUid: String?, result: MethodChannel.Result) {
        val identities = SyncComponents.identities(applicationContext)
        val identity = identities.current()
        val applicable = identity != null && identity.employeeUid == requestedUid
        val q = if (applicable) SyncComponents.queue(applicationContext).status(identity!!) else null
        SyncScheduler(applicationContext).activeWorkCount { work ->
            result.success(
                mapOf(
                    "applicable" to applicable,
                    "pending" to (q?.pending ?: 0),
                    "inFlight" to (q?.inFlight ?: 0),
                    "retryWait" to (q?.retryWait ?: 0),
                    "blockedAuth" to (q?.blockedAuth ?: 0),
                    "rejected" to (q?.rejected ?: 0),
                    "synced" to (q?.synced ?: 0),
                    "lastSyncedAtMs" to q?.lastSyncedAtMs,
                    "nextAttemptAtMs" to q?.nextAttemptAtMs,
                    "transportAvailable" to SyncComponents.transport(applicationContext).isAvailable(),
                    "lastRunAtMs" to if (applicable) identities.lastRunAt() else null,
                    "lastResult" to if (applicable) identities.lastResult() else null,
                    "workScheduled" to (work > 0),
                    "sessionCode" to if (applicable) identities.lastSessionCode(identities.epoch()) else null,
                    "sessionCheckedAtMs" to if (applicable) identities.lastSessionAt() else null,
                ),
            )
        }
    }

    private fun status(): Map<String, Any?> {
        val s = manager.store()
        val office = s.office()
        val reg = s.registration(s.generation())
        return mapOf(
            "locationEnabled" to manager.locationEnabled(),
            "fineGranted" to manager.fineGranted(),
            "coarseGranted" to manager.coarseGranted(),
            "backgroundGranted" to manager.backgroundGranted(),
            "office" to office?.let {
                mapOf("latitude" to it.latitude, "longitude" to it.longitude, "radiusMeters" to it.radiusMeters)
            },
            "monitoringEnabled" to s.monitoringEnabled(),
            "deviceRevoked" to manager.deviceRevoked(),
            "registered" to s.registered(),
            "presence" to s.presence().name,
            "lastError" to s.lastError(),
            "generation" to s.generation(),
            // Diagnostics: live Dart push subscriptions on the local event bus (one expected while the dashboard is visible).
            "localEventListeners" to com.sriainfotech.geoattendance.geofence.LocalEventBus.listenerCount(),
            // Who the active registration belongs to (null when there is none).
            "mode" to reg?.takeIf { it.endedAtMs == null }?.mode,
            "ownerUid" to reg?.takeIf { it.endedAtMs == null }?.employeeUid,
            "projectId" to reg?.projectId,
            "environment" to reg?.environment,
            "officeId" to reg?.officeId,
            "officeConfigVersion" to reg?.officeConfigVersion,
        )
    }

    private fun GeofenceEventRecord.toMap() = mapOf(
        "id" to id, "type" to type, "detectedAtMs" to detectedAtMs, "geofenceId" to geofenceId,
        "latitude" to latitude, "longitude" to longitude, "accuracyMeters" to accuracyMeters,
        "source" to source, "classification" to classification,
        "employeeUid" to employeeUid, "officeId" to officeId, "officeConfigVersion" to officeConfigVersion,
        "projectId" to projectId, "environment" to environment,
        "registrationGeneration" to registrationGeneration, "monitoringMode" to monitoringMode,
        "deliveryState" to deliveryState, "deliveryAttempts" to deliveryAttempts,
    )
}
