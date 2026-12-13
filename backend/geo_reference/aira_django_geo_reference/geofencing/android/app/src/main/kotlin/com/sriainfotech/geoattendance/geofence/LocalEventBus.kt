package com.sriainfotech.geoattendance.geofence

import java.util.concurrent.CopyOnWriteArrayList

/**
 * Process-wide, thread-safe fan-out of "an employee event was durably recorded on this phone". Listener install order is
 * irrelevant and a listener that throws never affects the others or the recording. Carries NO secrets: ids, type,
 * classification, time and the owner scope only. Nothing is buffered: a listener that attaches later reads the durable
 * snapshot instead.
 */
object LocalEventBus {
    private val listeners = CopyOnWriteArrayList<(GeofenceEventRecord) -> Unit>()

    /** Returns a handle that removes the listener (idempotent). */
    fun add(listener: (GeofenceEventRecord) -> Unit): () -> Unit {
        listeners.add(listener)
        return { listeners.remove(listener) }
    }

    fun publish(event: GeofenceEventRecord) {
        for (l in listeners) runCatching { l(event) }
    }

    fun listenerCount(): Int = listeners.size

    /** Wire payload for the Flutter EventChannel. */
    fun payload(e: GeofenceEventRecord): Map<String, Any?> = mapOf(
        "id" to e.id, "type" to e.type, "classification" to e.classification, "detectedAtMs" to e.detectedAtMs,
        "employeeUid" to e.employeeUid, "projectId" to e.projectId, "environment" to e.environment,
    )
}
