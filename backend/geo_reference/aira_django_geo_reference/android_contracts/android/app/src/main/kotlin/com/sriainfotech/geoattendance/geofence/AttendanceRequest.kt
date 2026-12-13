package com.sriainfotech.geoattendance.geofence

import org.json.JSONObject

/** Result of serializing a claimed batch into the server's schemaVersion 1 request. */
class BuiltRequest(
    /** The exact `data` of the callable: `{schemaVersion, events}` (plain maps/lists/numbers/strings). */
    val payload: Map<String, Any?>,
    /** The events actually in [payload], in order. The server's result `index` refers to this list. */
    val included: List<DeliveryEvent>,
    /** Events that could not be sent in this request, with the explicit outcome to apply to them. */
    val excluded: Map<String, EventOutcome>,
)

/**
 * Builds the callable request from the immutable queued events, exactly as the server contract
 * (`functions/src/attendance/ingest_validation.ts`) defines it. Nothing is rounded, rewritten or invented:
 * ids, ownership, versions, timestamps and the optional location are sent as detected; absent optionals are OMITTED
 * (the server treats missing and null alike); `monitoringMode` is always EMPLOYEE (only those events are queued).
 *
 * Numbers: the Firebase Functions SDK encodes a Kotlin `Long` as a typed Int64 wrapper object, which the server
 * does not accept. A detection time in epoch milliseconds (< 2^53) is therefore sent as a Double, which is exact
 * and parses to the identical integer on the server. Integers that fit stay Int.
 */
object AttendanceRequestBuilder {
    const val SCHEMA_VERSION = 1
    const val MAX_EVENTS = 50
    /** The server limit is 128 KiB of UTF-8 JSON (bytes, not characters); stay well below it. */
    const val MAX_REQUEST_BYTES = 120_000
    private const val MAX_SAFE_MS = 9_007_199_254_740_991L

    fun build(events: List<DeliveryEvent>): BuiltRequest {
        val included = ArrayList<DeliveryEvent>()
        val maps = ArrayList<Map<String, Any?>>()
        val excluded = LinkedHashMap<String, EventOutcome>()
        var size = 40 // envelope
        for (e in events) {
            if (included.size >= MAX_EVENTS) { excluded[e.id] = EventOutcome.Retryable("BATCH_FULL"); continue }
            val map = serialize(e)
            if (map == null) { excluded[e.id] = EventOutcome.Rejected("NOT_SERIALIZABLE"); continue }
            // UTF-8 BYTES of the serialized event: a multi-byte character costs up to 4, so characters would undercount.
            val chars = JSONObject(map).toString().toByteArray(Charsets.UTF_8).size + 1
            if (size + chars > MAX_REQUEST_BYTES) { excluded[e.id] = EventOutcome.Retryable("REQUEST_FULL"); continue }
            size += chars
            included += e
            maps += map
        }
        return BuiltRequest(mapOf("schemaVersion" to SCHEMA_VERSION, "events" to maps), included, excluded)
    }

    /** Null when the event cannot be represented (never happens for validated native events). */
    fun serialize(e: DeliveryEvent): Map<String, Any?>? {
        if (e.detectedAtMs <= 0 || e.detectedAtMs > MAX_SAFE_MS) return null
        if ((e.latitude == null) != (e.longitude == null)) return null
        for (d in listOf(e.latitude, e.longitude, e.accuracyMeters)) if (d != null && !d.isFinite()) return null
        val m = LinkedHashMap<String, Any?>()
        m["id"] = e.id
        m["employeeUid"] = e.employeeUid
        m["projectId"] = e.projectId
        m["environment"] = e.environment
        m["officeId"] = e.officeId
        m["officeConfigVersion"] = e.officeConfigVersion
        m["registrationGeneration"] = e.registrationGeneration
        m["type"] = e.type
        m["detectedAtMs"] = e.detectedAtMs.toDouble()
        m["source"] = e.source
        m["classification"] = e.classification
        m["monitoringMode"] = "EMPLOYEE"
        if (e.latitude != null && e.longitude != null) { m["latitude"] = e.latitude; m["longitude"] = e.longitude }
        if (e.accuracyMeters != null) m["accuracyMeters"] = e.accuracyMeters
        m["attempt"] = e.attempt
        return m
    }
}
