package com.sriainfotech.geoattendance.notifications

import com.sriainfotech.geoattendance.geofence.Classification
import com.sriainfotech.geoattendance.geofence.GeofenceEventRecord
import com.sriainfotech.geoattendance.geofence.GeofenceStore
import com.sriainfotech.geoattendance.geofence.MonitoringMode
import com.sriainfotech.geoattendance.geofence.SqlDb

/** Android seam (faked in JVM tests). */
interface AttendanceNotifier {
    /** False when the permission/app/channel is blocked; posting is then skipped silently. */
    fun canPost(): Boolean
    fun post(notificationId: Int, text: NotificationText)
}

/** Durable, atomic notified-state in the existing kv table (no schema change). */
class NotificationLedger(private val db: SqlDb) {
    /** True exactly once per event id (INSERT OR IGNORE changes a row only the first time). */
    fun claimEvent(eventId: String): Boolean =
        db.update("INSERT OR IGNORE INTO kv(k, v) VALUES(?, '1')", listOf("notified:$eventId")) == 1

    private fun get(k: String) = db.query("SELECT v FROM kv WHERE k=?", listOf(k)) { it.string(0) }.firstOrNull()
    private fun put(k: String, v: String) = db.execute("INSERT OR REPLACE INTO kv(k, v) VALUES(?, ?)", listOf(k, v))

    /** Atomically applies the per-day initial-presence rule and claims the event. */
    fun claim(eventId: String, uid: String, isInitial: Boolean, day: String): Boolean = db.inTransaction {
        val boundaryKey = "notif_boundary_day:$uid"
        val initialKey = "notif_initial_day:$uid"
        if (isInitial && (get(initialKey) == day || get(boundaryKey) == day)) return@inTransaction false
        if (!claimEvent(eventId)) return@inTransaction false
        put(if (isInitial) initialKey else boundaryKey, day)
        true
    }

    /** Whether the notification permission prompt was already shown (non-sensitive flag, durable in the kv table). */
    fun permissionRequested(): Boolean = get("notif_permission_requested") == "1"
    fun markPermissionRequested() = put("notif_permission_requested", "1")

    fun rememberOfficeName(officeId: String, name: String) = put("office_name:$officeId", name)
    fun officeName(officeId: String?): String? = officeId?.let { get("office_name:$it") }
}

/**
 * Decides whether a just-recorded event is notified. Called only from the processor AFTER the event transaction
 * committed (first local recording of a live-pipeline event); never from sync. Any failure is swallowed so attendance
 * recording is never affected.
 *
 * There is deliberately NO age cutoff: a genuine boundary transition whose OS callback arrived late is still new to the
 * employee at the moment it is first recorded (detected_at is that recording instant and is never altered). Replay
 * protection does not depend on age: the sync/ack path never calls this service, and each event id is claimed once in
 * the ledger, so a restored, retried, acknowledged or re-synced event can never notify.
 */
class AttendanceNotificationService(
    private val store: GeofenceStore,
    private val ledger: NotificationLedger,
    private val notifier: AttendanceNotifier,
    /** Instrumentation seam: (eventId, shownAtMs) after a SUCCESSFUL post. Failures here never matter. */
    private val onShown: (String, Long) -> Unit = { _, _ -> },
    private val clock: () -> Long = System::currentTimeMillis,
) {
    fun onRecorded(e: GeofenceEventRecord) {
        runCatching { handle(e) }
    }

    private fun handle(e: GeofenceEventRecord) {
        if (e.monitoringMode != MonitoringMode.EMPLOYEE || e.employeeUid == null) return
        if (e.classification == Classification.INJECTED_TEST) return
        val reg = e.registrationGeneration?.let { store.registration(it) }
        val tz = AttendanceNotificationMessage.zone(reg?.timezone)
        val text = AttendanceNotificationMessage.build(e.type, e.classification, ledger.officeName(e.officeId), e.detectedAtMs, tz)
            ?: return
        val day = AttendanceNotificationMessage.localDay(e.detectedAtMs, tz)
        if (!ledger.claim(e.id, e.employeeUid, e.classification == Classification.INITIAL_PRESENCE, day)) return
        if (!notifier.canPost()) return
        notifier.post(e.id.hashCode(), text)
        runCatching { onShown(e.id, clock()) }
    }
}
