package com.sriainfotech.geoattendance.geofence

import org.json.JSONArray
import org.json.JSONObject
import java.io.File

/**
 * Measurement only (secondary diagnostics, never the dashboard): for each native boundary event, when the platform
 * callback reached the app, when the event was durably recorded, and the (unchanged) detected_at. Android does not
 * expose when the OS decided the transition, so callback-received is the earliest observable instant.
 * Each entry (by event id) may be completed in any order by independent writers: [record] (callback/recorded times),
 * [markNotificationShown] (the notification layer runs inside the processor, i.e. BEFORE record() returns to the manager)
 * and [markAcked] (sync acknowledgement). Missing parts stay null; derived durations appear only when both ends exist,
 * so entries for events that never notify (or never sync) stay valid.
 */
class DetectionLatencyLog(private val file: File, private val max: Int = 20) {
    fun record(eventId: String, detectedAtMs: Long, callbackReceivedAtMs: Long, recordedAtMs: Long, source: String) = synchronized(LOCK) {
        val arr = read()
        val o = find(arr, eventId) ?: JSONObject().put("eventId", eventId).also { arr.put(it) }
        o.put("source", source)
            .put("callbackReceivedAtMs", callbackReceivedAtMs)
            .put("detectedAtMs", detectedAtMs)
            .put("recordedAtMs", recordedAtMs)
            .put("callbackToRecordedMs", recordedAtMs - callbackReceivedAtMs)
        derive(o)
        write(trim(arr))
    }

    /** Stamps the time the user-visible notification was shown for [eventId]. */
    fun markNotificationShown(eventId: String, shownAtMs: Long) = stamp(eventId, "notificationShownAtMs", shownAtMs)

    /** Stamps the time the sync acknowledgement was applied locally for [eventId] (does not change sync behaviour). */
    fun markAcked(eventId: String, ackedAtMs: Long) = stamp(eventId, "ackedAtMs", ackedAtMs, createIfMissing = false)

    // An ack for an event that was never logged (older/historical event) must not evict real entries: no stub for it.
    private fun stamp(eventId: String, key: String, atMs: Long, createIfMissing: Boolean = true) = synchronized(LOCK) {
        val arr = read()
        val o = find(arr, eventId) ?: if (createIfMissing) JSONObject().put("eventId", eventId).also { arr.put(it) } else return@synchronized
        o.put(key, atMs)
        derive(o)
        write(trim(arr))
    }

    private fun find(a: JSONArray, id: String): JSONObject? {
        for (i in 0 until a.length()) a.optJSONObject(i)?.let { if (it.optString("eventId") == id) return it }
        return null
    }

    private fun derive(o: JSONObject) {
        if (o.has("detectedAtMs")) {
            val d = o.getLong("detectedAtMs")
            if (o.has("notificationShownAtMs")) o.put("detectedToNotificationMs", o.getLong("notificationShownAtMs") - d)
            if (o.has("ackedAtMs")) o.put("detectedToAckedMs", o.getLong("ackedAtMs") - d)
        }
    }

    fun json(): String = synchronized(LOCK) { read().toString() }

    private fun trim(a: JSONArray): JSONArray {
        if (a.length() <= max) return a
        val out = JSONArray()
        for (i in a.length() - max until a.length()) out.put(a.get(i))
        return out
    }

    private fun read(): JSONArray = runCatching { JSONArray(file.readText()) }.getOrElse { JSONArray() }
    private fun write(a: JSONArray) { runCatching { file.writeText(a.toString()) } }

    companion object {
        const val FILE = "detection_latency_diag.json"
        private val LOCK = Any()
    }
}
