package com.sriainfotech.geoattendance.geofence

import android.content.Context
import androidx.work.Constraints
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequest
import androidx.work.WorkManager
import androidx.work.Worker
import androidx.work.WorkerParameters
import java.util.concurrent.TimeUnit

/**
 * Wires the native sync components. The transport and session provider default to the
 * "unavailable" implementations; they are replaceable for Task 7.3 (and in unit tests) but are
 * never swapped for a fake in the real app.
 */
object SyncComponents {
    /** Unit-test seam only; the real app always uses [CallableAttendanceTransport] (never a fake successful transport). */
    @Volatile var transportOverride: AttendanceTransport? = null

    fun transport(context: Context): AttendanceTransport = transportOverride ?: CallableAttendanceTransport(
        SdkFunctionsGateway(context.applicationContext), firebaseConfigs(context), debuggable(context),
        proofSigner = com.sriainfotech.geoattendance.device.KeystoreDeviceProofSigner(
            com.sriainfotech.geoattendance.device.DeviceIdentityPlugin.shared,
        ),
    )
    /** Unit-test seam only; the real app always uses [NativeSessionProvider] (never a fake authorized session). */
    @Volatile var sessionsOverride: SyncSessionProvider? = null

    fun debuggable(context: Context) =
        (context.applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0

    fun queue(context: Context) = DeliveryQueue(SqliteGeofenceStore.database(context))
    fun identities(context: Context) = SyncIdentityStore(SqliteGeofenceStore.database(context))
    fun firebaseConfigs(context: Context) = NativeFirebaseConfigStore(SqliteGeofenceStore.database(context))

    private val firebase = java.util.concurrent.atomic.AtomicReference<NativeFirebase?>()

    /** One native Firebase initializer per process (its own lock makes concurrent opens safe). */
    fun nativeFirebase(context: Context): NativeFirebase =
        firebase.get() ?: synchronized(this) {
            firebase.get() ?: NativeFirebase(SdkAppFactory(context.applicationContext), SdkAuthGateway(context.applicationContext))
                .also { firebase.set(it) }
        }

    fun sessions(context: Context): SyncSessionProvider = sessionsOverride ?: NativeSessionProvider(
        firebaseConfigs(context), identities(context), nativeFirebase(context),
        RestEmployeeProfileReader(), debuggable(context),
        // Device binding: a session whose `dev` claim is not THIS phone's key is foreign (parked, nothing deleted).
        localDeviceFingerprint = { com.sriainfotech.geoattendance.device.DeviceIdentityPlugin.shared.existingFingerprint() },
    )

    fun engine(context: Context) = SyncEngine(
        queue(context), identities(context), transport(context), sessions(context),
        onAcked = { id, at -> DetectionLatencyLog(java.io.File(context.applicationContext.filesDir, DetectionLatencyLog.FILE)).markAcked(id, at) },
        // Revoked device: the existing stop path (no check-out or any other event is created; recorded events are kept).
        onDiag = { kind, reason -> runCatching { SessionDiagnostics.get(context).record(kind, reason, "NATIVE_SYNC") } },
        onDeviceRevoked = {
            SessionDiagnostics.get(context).record("DEVICE_REVOKED", DEVICE_NOT_AUTHORIZED, "NATIVE_SYNC")
            GeofenceManager(context.applicationContext).stop(MonitoringMode.EMPLOYEE) { }
        },
    )
}

/**
 * Schedules deduplicated, network-constrained background sync. Never exact alarms, never a service.
 *
 * Two unique chains: [IMMEDIATE_NAME] for "something changed, look now" and [RETRY_NAME] for delayed
 * backoff retries, so a long wait can never block a fresh trigger.
 */
class SyncScheduler(private val context: Context) {
    private fun request(delayMs: Long): OneTimeWorkRequest {
        val b = OneTimeWorkRequest.Builder(AttendanceSyncWorker::class.java)
            .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build())
            .addTag(TAG)
        if (SyncSchedulingPolicy.useExpedited(delayMs, android.os.Build.VERSION.SDK_INT)) {
            // A freshly recorded attendance event is time-sensitive: an expedited job is not deferred by Doze/standby job
            // batching. When the expedited quota is exhausted it silently runs as ordinary work (never dropped).
            b.setExpedited(androidx.work.OutOfQuotaPolicy.RUN_AS_NON_EXPEDITED_WORK_REQUEST)
        } else {
            b.setInitialDelay(delayMs, TimeUnit.MILLISECONDS)
        }
        return b.build()
    }

    /**
     * An immediate trigger. [APPEND_OR_REPLACE] queues it AFTER a run that is finishing (so a late event
     * is never missed) and, because a waiting run already covers any trigger, at most ONE waiting run is
     * ever queued however many triggers arrive (no unbounded chain of work).
     */
    fun enqueue() {
        val work = WorkManager.getInstance(context)
        val infos = work.getWorkInfosForUniqueWork(IMMEDIATE_NAME)
        infos.addListener(
            {
                val states = runCatching { infos.get().map { it.state.name } }.getOrDefault(emptyList())
                if (SyncSchedulingPolicy.needsImmediateRun(states)) {
                    work.enqueueUniqueWork(IMMEDIATE_NAME, ExistingWorkPolicy.APPEND_OR_REPLACE, request(0))
                }
            },
            context.mainExecutor,
        )
    }

    /** A backoff retry: the newest information wins, and it never delays [IMMEDIATE_NAME]. */
    fun enqueueRetry(delayMs: Long) {
        WorkManager.getInstance(context).enqueueUniqueWork(RETRY_NAME, ExistingWorkPolicy.REPLACE, request(delayMs))
    }

    /** Active (queued/running) work count across both chains, for diagnostics; [onResult] runs on the main thread. */
    fun activeWorkCount(onResult: (Int) -> Unit) {
        val work = WorkManager.getInstance(context)
        val a = work.getWorkInfosForUniqueWork(IMMEDIATE_NAME)
        val b = work.getWorkInfosForUniqueWork(RETRY_NAME)
        a.addListener(
            {
                b.addListener(
                    {
                        val n = runCatching { (a.get() + b.get()).count { !it.state.isFinished } }.getOrDefault(0)
                        onResult(n)
                    },
                    context.mainExecutor,
                )
            },
            context.mainExecutor,
        )
    }

    companion object {
        const val IMMEDIATE_NAME = "attendance-sync"
        const val RETRY_NAME = "attendance-sync-retry"
        const val TAG = "attendance-sync"
    }
}

/**
 * Runs one sync pass in the background process (no Flutter engine, no UI). It always completes
 * successfully after scheduling its own follow-up; WorkManager's retry is only used for crashes.
 */
class AttendanceSyncWorker(context: Context, params: WorkerParameters) : Worker(context, params) {
    override fun doWork(): Result {
        return try {
            val engine = SyncComponents.engine(applicationContext)
            val result = engine.runOnce()
            // DEBUG ONLY: a record of where this run happened (process, Flutter engine presence, outcome), for the
            // background-delivery proofs. No event data, no token. Never written in a non-debuggable build.
            if (SyncComponents.debuggable(applicationContext)) AuthDiagnostics.recordSyncRun(applicationContext, result)
            SyncSchedulingPolicy.decide(result, System.currentTimeMillis())?.let {
                val scheduler = SyncScheduler(applicationContext)
                when (it.kind) {
                    ScheduleKind.IMMEDIATE -> scheduler.enqueue()
                    ScheduleKind.RETRY -> scheduler.enqueueRetry(it.delayMs)
                }
            }
            Result.success()
        } catch (e: Exception) {
            Result.retry()
        }
    }
}
