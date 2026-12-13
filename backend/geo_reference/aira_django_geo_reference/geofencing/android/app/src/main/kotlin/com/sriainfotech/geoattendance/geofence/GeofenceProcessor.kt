package com.sriainfotech.geoattendance.geofence

import java.util.UUID

data class Observation(
    val state: Presence,
    val kind: ObservationKind,
    val source: String,
    val latitude: Double? = null,
    val longitude: Double? = null,
    val accuracyMeters: Double? = null,
    val nowMs: Long = System.currentTimeMillis(),
    /** Registration generation the observation was produced for; null = "the current one". */
    val generation: Int? = null,
)

/**
 * Applies observations to the persisted state machine. State change and event insert
 * happen in one transaction; a process-wide lock serialises concurrent callbacks.
 *
 * Ownership is captured HERE, at detection time, from the registration record of the
 * generation that produced the observation.
 */
class GeofenceProcessor(
    private val store: GeofenceStore,
    /** Called AFTER the event is committed (never inside the transaction), e.g. to schedule delivery. */
    private val onRecorded: ((GeofenceEventRecord) -> Unit)? = null,
) {
    /** Returns the recorded event, or null when the observation was ignored. */
    fun process(obs: Observation): GeofenceEventRecord? {
        val recorded = record(obs)
        if (recorded != null) runCatching { onRecorded?.invoke(recorded) }
        // Post-commit local notification (never affects recording; failures are swallowed).
        if (recorded != null) runCatching { recordedHook?.invoke(recorded) }
        // Post-commit push to the live dashboard (employee events only; no-op when nobody listens).
        if (recorded != null && recorded.employeeUid != null) runCatching { LocalEventBus.publish(recorded) }
        return recorded
    }

    private fun record(obs: Observation): GeofenceEventRecord? = synchronized(LOCK) {
        store.transaction {
            // Stale callbacks after Stop must not be recorded.
            if (!store.monitoringEnabled()) return@transaction null
            val generation = store.generation()
            // A delayed callback of an obsolete registration generation is dropped.
            if (obs.generation != null && obs.generation != generation) return@transaction null
            val reg = store.registration(generation)
            val injected = obs.source == Source.INJECTED_TEST
            // Debug injection can never become (or touch) employee attendance.
            if (injected && reg?.mode == MonitoringMode.EMPLOYEE) return@transaction null

            val prev = store.presence()
            val d = PresenceMachine.decide(prev, obs.state, obs.kind)
            if (d.newState != prev) store.setPresence(d.newState)
            val type = d.eventType ?: return@transaction null

            val employeeOwned = reg?.mode == MonitoringMode.EMPLOYEE && !injected
            val event = GeofenceEventRecord(
                id = UUID.randomUUID().toString(),
                type = type,
                detectedAtMs = obs.nowMs,
                geofenceId = GEOFENCE_ID,
                latitude = obs.latitude,
                longitude = obs.longitude,
                accuracyMeters = obs.accuracyMeters,
                source = obs.source,
                classification = if (injected) Classification.INJECTED_TEST else d.classification!!,
                employeeUid = if (employeeOwned) reg!!.employeeUid else null,
                officeId = if (employeeOwned) reg!!.officeId else null,
                officeConfigVersion = if (employeeOwned) reg!!.officeConfigVersion else null,
                projectId = if (employeeOwned) reg!!.projectId else null,
                environment = when {
                    injected -> "lab"
                    reg != null -> reg.environment
                    else -> "legacy"
                },
                registrationGeneration = if (employeeOwned) generation else null,
                monitoringMode = when {
                    employeeOwned -> MonitoringMode.EMPLOYEE
                    injected -> MonitoringMode.LAB
                    else -> reg?.mode ?: MonitoringMode.LEGACY
                },
                deliveryState = if (employeeOwned) DeliveryState.PENDING else DeliveryState.NOT_SYNCABLE,
            )
            store.insertEvent(event)
            event
        }
    }

    companion object {
        const val GEOFENCE_ID = "test-office"

        /** Native request ID; the generation changes whenever the registration changes. */
        fun requestId(generation: Int) = "$GEOFENCE_ID-g$generation"

        /** True only for transitions of the currently registered geofence generation. */
        fun isCurrent(triggeringIds: List<String>?, generation: Int): Boolean =
            triggeringIds != null && triggeringIds.contains(requestId(generation))
        private val LOCK = Any()

        /** Installed by the Application at process start; invoked after an event is durably committed. */
        @Volatile var recordedHook: ((GeofenceEventRecord) -> Unit)? = null
    }
}
