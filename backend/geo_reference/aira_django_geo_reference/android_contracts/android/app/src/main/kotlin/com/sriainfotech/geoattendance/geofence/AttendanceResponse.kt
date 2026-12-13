package com.sriainfotech.geoattendance.geofence

/**
 * Validates the server's response and maps it to per-event outcomes. An event is only ever acknowledged by an entry that
 * names its OWN uuid at its OWN request index; array position alone is never trusted. Anything unclear leaves the event
 * WITHOUT an outcome, which the engine treats as retryable (never SYNCED, never lost).
 */
object AttendanceResponseParser {
    const val SUPPORTED_SCHEMA = 1
    const val DEVICE_NOT_AUTHORIZED = "DEVICE_NOT_AUTHORIZED"
    private val codeShape = Regex("^[A-Z0-9_]{1,40}$")

    fun parse(data: Any?, sent: List<DeliveryEvent>): TransportResponse {
        val root = data as? Map<*, *> ?: return TransportResponse.Failed("PROTOCOL_ERROR")
        val version = (root["schemaVersion"] as? Number)?.toInt()
        if (version != SUPPORTED_SCHEMA) return TransportResponse.Failed("UNSUPPORTED_RESPONSE_VERSION")
        val results = root["results"] as? List<*> ?: return TransportResponse.Failed("PROTOCOL_ERROR")

        val byIndex = HashMap<Int, Map<*, *>>()
        val duplicates = HashSet<Int>()
        for (r in results) {
            val m = r as? Map<*, *> ?: continue
            val idx = (m["index"] as? Number)?.toInt() ?: continue
            if (idx < 0 || idx >= sent.size) continue                                   // unexpected index
            if (byIndex.containsKey(idx)) duplicates += idx else byIndex[idx] = m
        }
        val outcomes = HashMap<String, EventOutcome>()
        sent.forEachIndexed { i, e ->
            if (i in duplicates) return@forEachIndexed                                  // ambiguous: no outcome
            val m = byIndex[i] ?: return@forEachIndexed                                 // missing: no outcome
            if (m["eventId"] != e.id) return@forEachIndexed                             // names another event: no outcome
            mapOutcome(m, e)?.let { outcomes[e.id] = it }
        }
        return TransportResponse.Outcomes(outcomes)
    }

    private fun code(m: Map<*, *>): String = (m["code"] as? String)?.takeIf { codeShape.matches(it) } ?: "UNSPECIFIED"

    private fun mapOutcome(m: Map<*, *>, e: DeliveryEvent): EventOutcome? {
        val ack = (m["ackedAtMs"] as? Number)?.toLong()?.takeIf { it > 0 }
        // Device binding: the verdict is about the PHONE, whichever outcome word the server used for it.
        if (m["outcome"] != "accepted" && m["outcome"] != "alreadyAccepted" && code(m) == DEVICE_NOT_AUTHORIZED) {
            return EventOutcome.DeviceNotAuthorized
        }
        return when (m["outcome"]) {
            // A stored event must carry the server's time; without it the answer is not a valid acknowledgement.
            "accepted" -> if (ack != null) EventOutcome.Accepted(ack) else EventOutcome.Retryable("MALFORMED_ACK")
            "alreadyAccepted" -> if (ack != null) EventOutcome.AlreadyAccepted(e.id, ack) else EventOutcome.Retryable("MALFORMED_ACK")
            "retryable" -> EventOutcome.Retryable(code(m))
            "authRequired" -> EventOutcome.AuthRequired
            "authorizationDenied" -> EventOutcome.AuthorizationDenied
            "rejected" -> when (val c = code(m)) {
                // These mean "this request was not made by the event's owner / environment": a session problem,
                // never a verdict on the event. Blocked (not terminal) so the event can still be delivered by its owner.
                "EMPLOYEE_MISMATCH", "ENVIRONMENT_MISMATCH" -> EventOutcome.AuthorizationDenied
                else -> EventOutcome.Rejected(c)
            }
            else -> null                                                                // unknown outcome: no outcome
        }
    }
}
