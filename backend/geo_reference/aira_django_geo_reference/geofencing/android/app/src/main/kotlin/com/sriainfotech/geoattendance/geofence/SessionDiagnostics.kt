package com.sriainfotech.geoattendance.geofence

import android.content.Context
import io.flutter.plugin.common.MethodCall
import io.flutter.plugin.common.MethodChannel

/** One persisted diagnostic entry. Only allow-listed codes: never a message, email, uid, token or secret. */
data class DiagnosticEntry(val atMs: Long, val kind: String, val reason: String, val source: String)

/** Seam so engines/managers/JVM tests can record without Android. Implementations never throw. */
interface SessionDiagnosticsSink {
    fun record(kind: String, reason: String, source: String)
}

object NoSessionDiagnostics : SessionDiagnosticsSink {
    override fun record(kind: String, reason: String, source: String) = Unit
}

/**
 * Bounded persistent record of automatic session/monitoring endings, in the existing kv table (no schema change): ONE key
 * holding the last [MAX_ENTRIES] entries, one per line as `atMs|KIND|reason|SOURCE` (none of those fields can contain `|` or
 * a newline: kind/source are allow-listed, reason is restricted to [A-Za-z0-9_./-]). Append + trim is one transaction.
 * Failures to record are swallowed: diagnostics must never affect monitoring or sync.
 */
class SessionDiagnostics(private val db: SqlDb, private val clock: () -> Long = System::currentTimeMillis) : SessionDiagnosticsSink {
    override fun record(kind: String, reason: String, source: String) {
        if (kind !in KINDS || source !in SOURCES) return
        try {
            val now = clock()
            val line = "$now|$kind|${sanitizeReason(reason)}|$source"
            db.inTransaction {
                val kept = (read() + line).filter { fresh(it, now) }.takeLast(MAX_ENTRIES)
                db.execute("INSERT OR REPLACE INTO kv(k, v) VALUES(?, ?)", listOf(KEY, kept.joinToString("\n")))
            }
        } catch (e: Exception) {
            // never propagate
        }
    }

    /** Entries older than [MAX_AGE_MS] are dropped on write and hidden on read; unparsable lines are dropped on write. */
    private fun fresh(line: String, now: Long): Boolean {
        val at = line.substringBefore('|').toLongOrNull() ?: return false
        return now - at <= MAX_AGE_MS
    }

    /** Oldest first. Malformed and expired lines are skipped. */
    fun entries(): List<DiagnosticEntry> = try {
        read().mapNotNull { parse(it) }.filter { clock() - it.atMs <= MAX_AGE_MS }
    } catch (e: Exception) {
        emptyList()
    }

    private fun read(): List<String> =
        (db.query("SELECT v FROM kv WHERE k=?", listOf(KEY)) { it.string(0) }.firstOrNull() ?: "")
            .split('\n').filter { it.isNotEmpty() }

    private fun parse(line: String): DiagnosticEntry? {
        val p = line.split('|')
        if (p.size != 4) return null
        val at = p[0].toLongOrNull() ?: return null
        if (p[1] !in KINDS || p[3] !in SOURCES || sanitizeReason(p[2]) != p[2]) return null
        return DiagnosticEntry(at, p[1], p[2], p[3])
    }

    companion object {
        const val KEY = "diag_session_events"
        const val MAX_ENTRIES = 200
        const val MAX_AGE_MS = 14L * 24 * 60 * 60 * 1000
        const val MAX_REASON = 64
        val KINDS = setOf(
            "SESSION_ENDED", "ACCESS_DENIED", "MONITORING_STOPPED", "MONITORING_PAUSED",
            "DEVICE_REVOKED", "SESSION_RECOVERABLE_ERROR", "SESSION_RESTORED",
            // Auth (Dart)
            "RESTORATION_UNAVAILABLE", "VERIFICATION_FAILED", "SIGN_OUT", "EMPLOYEE_DEACTIVATED", "DEVICE_AUTH_FAILED",
            // Monitoring
            "REGISTRATION_REQUESTED", "REGISTRATION_OK", "REGISTRATION_FAILED", "PERMISSION_UNAVAILABLE", "LOCATION_DISABLED",
            "MONITORING_RECOVERY", "APP_UPDATE_RECOVERY", "BOOT_RECOVERY",
            // Sync
            "SYNC_EVENT_RECORDED", "SYNC_UPLOAD_SCHEDULED", "SYNC_UPLOAD_ATTEMPTED", "SYNC_UPLOAD_ACKED", "SYNC_RETRY_SCHEDULED",
            "SYNC_AUTH_BLOCKED", "SYNC_EVENT_REJECTED", "SYNC_QUEUE_RECOVERY",
            // App
            "APP_STARTED", "APP_ERROR",
        )
        val SOURCES = setOf("AUTH_BLOC", "COORDINATOR", "NATIVE_SYNC", "NATIVE_MONITOR", "NATIVE_BOOT", "APP")
        private val ALLOWED = Regex("^[A-Za-z0-9_./-]+$")

        /**
         * A reason is kept only if it is entirely within the allow-list charset and short. Anything else (an email, a token, free
         * text, a JWT-looking string) is replaced wholesale, never truncated or partially kept.
         */
        fun sanitizeReason(raw: String?): String {
            if (raw.isNullOrEmpty()) return "unspecified"
            if (raw.length > MAX_REASON || !ALLOWED.matches(raw)) return "invalid_reason"
            if (raw.length >= 40 && raw.count { it == '.' } >= 2) return "invalid_reason"
            return raw
        }

        fun get(context: Context): SessionDiagnostics = SessionDiagnostics(SqliteGeofenceStore.database(context.applicationContext))
    }
}

/** MethodChannel handlers (on 'geo_attendance/geofence'): `recordDiagnostic`, `getDiagnostics`. Returns true when handled. */
object SessionDiagnosticsHandler {
    fun handle(context: Context, call: MethodCall, result: MethodChannel.Result): Boolean {
        when (call.method) {
            "recordDiagnostic" -> {
                SessionDiagnostics.get(context).record(
                    call.argument<String>("kind") ?: "", call.argument<String>("reason") ?: "", call.argument<String>("source") ?: "",
                )
                result.success(null)
            }
            "getDiagnostics" -> result.success(
                try {
                    SessionDiagnostics.get(context).entries().map { mapOf("atMs" to it.atMs, "kind" to it.kind, "reason" to it.reason, "source" to it.source) }
                } catch (e: Exception) {
                    emptyList<Map<String, Any?>>()
                },
            )
            else -> return false
        }
        return true
    }
}
