package com.sriainfotech.geoattendance.geofence

enum class Presence { UNKNOWN, INSIDE, OUTSIDE }

/** How an observation was obtained. Drives how the state machine treats it. */
enum class ObservationKind {
    /** A real ENTER/EXIT callback from the platform geofence engine. */
    BOUNDARY,

    /** One-shot location check when monitoring is (re)started; previous state is discarded. */
    INITIAL,

    /** One-shot location check after reboot; previous state is kept and compared. */
    RECONCILE,
}

object EventType {
    const val CHECK_IN = "CHECK_IN"
    const val CHECK_OUT = "CHECK_OUT"
}

object Classification {
    const val BOUNDARY_TRANSITION = "BOUNDARY_TRANSITION"
    const val INITIAL_PRESENCE = "INITIAL_PRESENCE"
    const val RECONCILIATION = "RECONCILIATION"

    /** Never a real GPS transition: produced only by the debug injection control. */
    const val INJECTED_TEST = "INJECTED_TEST"
}

object Source {
    const val GEOFENCE_TRANSITION = "GEOFENCE_TRANSITION"
    const val INITIAL_LOCATION_CHECK = "INITIAL_LOCATION_CHECK"
    const val BOOT_RECONCILIATION = "BOOT_RECONCILIATION"
    const val INJECTED_TEST = "INJECTED_TEST"
}

data class Decision(
    val newState: Presence,
    val eventType: String?,
    val classification: String?,
)

/** Pure, platform-independent presence state machine. */
object PresenceMachine {
    fun decide(previous: Presence, observed: Presence, kind: ObservationKind): Decision {
        if (observed == Presence.UNKNOWN) return Decision(previous, null, null)

        val effectivePrev = if (kind == ObservationKind.INITIAL) Presence.UNKNOWN else previous
        if (effectivePrev == observed) return Decision(previous, null, null) // duplicate

        return when (effectivePrev) {
            Presence.UNKNOWN ->
                when {
                    // A platform callback is crossing evidence (origin vetted by CallbackOrigin before it gets here;
                    // an uncertain ENTER is submitted as an INITIAL observation instead). An EXIT from UNKNOWN is
                    // recorded too: the server treats an exit without a verified arrival as unmatched.
                    kind == ObservationKind.BOUNDARY -> Decision(
                        observed,
                        if (observed == Presence.INSIDE) EventType.CHECK_IN else EventType.CHECK_OUT,
                        Classification.BOUNDARY_TRANSITION,
                    )
                    observed == Presence.INSIDE -> {
                        // Presence discovered by a one-shot check, not a confirmed boundary crossing.
                        val cls = if (kind == ObservationKind.RECONCILE) {
                            Classification.RECONCILIATION
                        } else {
                            Classification.INITIAL_PRESENCE
                        }
                        Decision(Presence.INSIDE, EventType.CHECK_IN, cls)
                    }
                    // One-shot check found OUTSIDE: establish silently, no false check-out.
                    else -> Decision(Presence.OUTSIDE, null, null)
                }
            Presence.OUTSIDE, Presence.INSIDE -> {
                val type = if (observed == Presence.INSIDE) EventType.CHECK_IN else EventType.CHECK_OUT
                val cls = if (kind == ObservationKind.RECONCILE) {
                    Classification.RECONCILIATION
                } else {
                    Classification.BOUNDARY_TRANSITION
                }
                Decision(observed, type, cls)
            }
        }
    }
}
