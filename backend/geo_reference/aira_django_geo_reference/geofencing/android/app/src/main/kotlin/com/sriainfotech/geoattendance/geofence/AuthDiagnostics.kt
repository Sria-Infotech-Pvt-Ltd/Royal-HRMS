package com.sriainfotech.geoattendance.geofence

import android.content.Context
import android.os.Process
import android.os.SystemClock
import androidx.work.Constraints
import androidx.work.OneTimeWorkRequest
import androidx.work.WorkManager
import androidx.work.Worker
import androidx.work.WorkerParameters
import java.io.File
import java.util.concurrent.TimeUnit

/** Process facts used to prove where native authentication ran. */
object ProcessFacts {
    /** Set only by MainActivity.configureFlutterEngine; false in a process that never created a Flutter engine. */
    @Volatile var flutterEngineConfigured = false

    fun pid(): Int = Process.myPid()

    /** Milliseconds since this process started (small values mean a freshly created process). */
    fun uptimeMs(): Long = SystemClock.elapsedRealtime() - Process.getStartElapsedRealtime()
}

/**
 * DEBUG-ONLY diagnostics for the real-emulator proofs. Every entry point refuses to run in a non-debuggable build, so
 * none of this is reachable in production. It runs the REAL provider; it never fakes a session and never records a token.
 */
object AuthDiagnostics {
    const val FILE = "auth_diag.json"
    const val TAG_FORCE_REFRESH = "auth-diagnostic-force-refresh"
    const val TAG_PLAIN = "auth-diagnostic"

    fun run(context: Context, forceRefresh: Boolean): Map<String, Any?> {
        if (!SyncComponents.debuggable(context)) return mapOf("error" to "NOT_ALLOWED")
        val identities = SyncComponents.identities(context)
        val identity = identities.current()
        val out = linkedMapOf<String, Any?>(
            "pid" to ProcessFacts.pid(), "uptimeMs" to ProcessFacts.uptimeMs(),
            "flutterEngineConfigured" to ProcessFacts.flutterEngineConfigured,
            "hasIdentity" to (identity != null), "atMs" to System.currentTimeMillis(),
        )
        if (identity == null) return out + ("result" to "NO_IDENTITY")
        if (forceRefresh) {
            val config = (SyncComponents.firebaseConfigs(context).load(true) as? ConfigCheck.Valid)?.config
            val opened = config?.let { SyncComponents.nativeFirebase(context).open(it) }
            val refreshed = opened?.second?.idToken(forceRefresh = true)
            out["forcedRefresh"] = when (refreshed) {
                is TokenResult.Ok -> "OK"
                is TokenResult.Failed -> refreshed.reason.code
                null -> "NO_APP"
            }
        }
        val state = SyncComponents.sessions(context).resolve(identity)
        out["result"] = when (state) {
            is SessionState.Authorized -> "AUTHORIZED"
            is SessionState.Failed -> state.reason.code
            SessionState.None -> "NO_SESSION"
            SessionState.Unavailable -> "SESSION_UNAVAILABLE"
        }
        if (state is SessionState.Authorized) {
            out["uidMatches"] = state.employeeUid == identity.employeeUid
            out["projectMatches"] = state.projectId == identity.projectId
            out["environment"] = state.environment
        }
        return out
    }

    const val SYNC_FILE = "sync_run_diag.json"

    /** Debug-only: the latest worker run (pid, engine flag, outcome counts). */
    fun recordSyncRun(context: Context, r: SyncRunResult) {
        val m = linkedMapOf<String, Any?>(
            "pid" to ProcessFacts.pid(), "uptimeMs" to ProcessFacts.uptimeMs(),
            "flutterEngineConfigured" to ProcessFacts.flutterEngineConfigured,
            "kind" to r.kind.name, "sent" to r.sent, "synced" to r.synced, "atMs" to System.currentTimeMillis(),
        )
        runCatching { File(context.filesDir, SYNC_FILE).writeText(toJson(m)) }
    }

    fun toJson(m: Map<String, Any?>) =
        m.entries.joinToString(prefix = "{", postfix = "}") { (k, v) ->
            "\"$k\":" + when (v) { null -> "null"; is Number, is Boolean -> v.toString(); else -> "\"$v\"" }
        }

    fun scheduleWorker(context: Context, delaySeconds: Long, forceRefresh: Boolean): Boolean {
        if (!SyncComponents.debuggable(context)) return false
        val req = OneTimeWorkRequest.Builder(AuthDiagnosticWorker::class.java)
            .setInitialDelay(delaySeconds, TimeUnit.SECONDS)
            .addTag(if (forceRefresh) TAG_FORCE_REFRESH else TAG_PLAIN)
            .setConstraints(Constraints.NONE)
            .build()
        WorkManager.getInstance(context).enqueue(req)
        return true
    }
}

class AuthDiagnosticWorker(context: Context, params: WorkerParameters) : Worker(context, params) {
    override fun doWork(): Result {
        if (!SyncComponents.debuggable(applicationContext)) return Result.failure()
        val m = AuthDiagnostics.run(applicationContext, tags.contains(AuthDiagnostics.TAG_FORCE_REFRESH))
        File(applicationContext.filesDir, AuthDiagnostics.FILE).writeText(AuthDiagnostics.toJson(m))
        return Result.success()
    }
}
