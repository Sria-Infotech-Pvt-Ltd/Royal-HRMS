package com.sriainfotech.geoattendance.geofence

sealed class StartDecision {
    /** Refuse with an app-authored `CODE: text` message. */
    data class Refuse(val message: String) : StartDecision()

    /** Same registration already active: keep the generation, presence and ownership. */
    data object Unchanged : StartDecision()

    /** Anything that changes ownership or geometry: new generation, previous one is obsolete. */
    data object NewGeneration : StartDecision()
}

sealed class StopDecision {
    data object Proceed : StopDecision()

    /** The active monitoring belongs to someone else; this caller must not touch it. */
    data object NotOwner : StopDecision()
    data class Refuse(val message: String) : StopDecision()
}

sealed class RestoreDecision {
    data object Restore : RestoreDecision()
    data class Skip(val reason: String, val disable: Boolean = false) : RestoreDecision()
}

/**
 * Pure decisions about who may start/stop/restore monitoring. Kept free of
 * Android so the rules (employee vs lab isolation, ownership, reboot) are unit
 * tested.
 */
object MonitoringPolicy {
    fun decideStart(
        requested: MonitoringConfig,
        current: RegistrationRecord?,
        enabled: Boolean,
        registered: Boolean,
        debuggable: Boolean,
    ): StartDecision {
        if (requested.mode == MonitoringMode.LAB) {
            if (!debuggable) return StartDecision.Refuse("LAB_NOT_ALLOWED: the debug laboratory is not available in this build")
            if (enabled && current?.mode == MonitoringMode.EMPLOYEE) {
                return StartDecision.Refuse("EMPLOYEE_MONITORING_ACTIVE: stop employee monitoring first")
            }
        }
        // A paused (registered=false) but still enabled registration is resumed in place, not replaced:
        // a new generation would reset presence and could duplicate an already-recorded check-in.
        if (enabled && current != null && current.endedAtMs == null && requested.sameRegistrationAs(current)) {
            return StartDecision.Unchanged
        }
        return StartDecision.NewGeneration
    }

    /** [requestedMode] is the caller: the employee coordinator or the debug lab. */
    fun decideStop(requestedMode: String, current: RegistrationRecord?, enabled: Boolean): StopDecision = when {
        requestedMode == MonitoringMode.EMPLOYEE ->
            if (current?.mode == MonitoringMode.EMPLOYEE || !enabled) StopDecision.Proceed else StopDecision.NotOwner
        enabled && current?.mode == MonitoringMode.EMPLOYEE ->
            StopDecision.Refuse("EMPLOYEE_MONITORING_ACTIVE: the lab cannot stop employee monitoring")
        else -> StopDecision.Proceed
    }

    /**
     * Reboot / app-update restoration. A persisted configuration is NOT proof of
     * current server authorisation; it only lets native detection resume until the
     * Flutter coordinator reconciles it with the authenticated session.
     */
    fun decideRestore(current: RegistrationRecord?, enabled: Boolean, debuggable: Boolean): RestoreDecision = when {
        !enabled -> RestoreDecision.Skip("monitoring not enabled")
        current == null || current.endedAtMs != null -> RestoreDecision.Skip("no active registration", disable = true)
        current.mode != MonitoringMode.EMPLOYEE && !debuggable ->
            RestoreDecision.Skip("lab/legacy monitoring is not restored in release builds", disable = true)
        else -> RestoreDecision.Restore
    }

    /** Debug injection must never produce employee attendance. */
    fun mayInject(current: RegistrationRecord?, debuggable: Boolean) =
        debuggable && current?.mode != MonitoringMode.EMPLOYEE
}
