package com.sriainfotech.geoattendance.geofence

/** A location reading reduced to what the decision logic needs (JVM-testable, no Android types). */
data class FixSample(
    val distanceToCenterMeters: Double,
    val accuracyMeters: Double?,
    /** Wall-clock time the fix was taken (Location.time); null when unknown. */
    val fixTimeMs: Long?,
)

/**
 * Pure rules for turning one-shot location fixes into a presence observation. A fix that is stale, imprecise
 * or straddles the boundary yields UNKNOWN: no event is created and the existing recovery retries later.
 */
object LocationPolicy {
    /** A last-known fix older than this is never used to establish presence. */
    const val MAX_LAST_KNOWN_AGE_MS = 2 * 60 * 1000L

    /** Fixes less precise than this are not trusted for an initial state (fresh or last-known). */
    const val MAX_ACCURACY_METERS = 100.0

    /** Bounded wait for the fresh high-accuracy one-shot request. */
    const val FRESH_FIX_TIMEOUT_MS = 20_000L

    fun isFresh(fixTimeMs: Long?, nowMs: Long, maxAgeMs: Long = MAX_LAST_KNOWN_AGE_MS): Boolean =
        fixTimeMs != null && nowMs - fixTimeMs in -5_000L..maxAgeMs // small clock skew tolerated

    fun isPrecise(accuracyMeters: Double?, max: Double = MAX_ACCURACY_METERS): Boolean =
        accuracyMeters != null && accuracyMeters >= 0 && accuracyMeters <= max

    /** Fallback (getLastLocation) acceptance: fresh AND precise. */
    fun acceptLastKnown(s: FixSample, nowMs: Long) = isFresh(s.fixTimeMs, nowMs) && isPrecise(s.accuracyMeters)

    /**
     * INSIDE only when the whole accuracy circle is within the radius, OUTSIDE only when it is entirely outside,
     * otherwise (straddles the boundary, or imprecise/unknown accuracy) UNKNOWN. The configured radius is untouched.
     */
    fun classify(s: FixSample, radiusMeters: Double): Presence {
        val acc = s.accuracyMeters
        if (!isPrecise(acc)) return Presence.UNKNOWN
        return when {
            s.distanceToCenterMeters + acc!! <= radiusMeters -> Presence.INSIDE
            s.distanceToCenterMeters - acc > radiusMeters -> Presence.OUTSIDE
            else -> Presence.UNKNOWN
        }
    }

    /**
     * Location evidence stored with a native ENTER/EXIT. The transition itself is ALWAYS accepted (Android already
     * decided it); coordinates are attached only when the triggering location is present and fresh.
     */
    fun boundaryEvidence(loc: FixSample?, nowMs: Long): Boolean = loc != null && isFresh(loc.fixTimeMs, nowMs)
}

/** Verdict on where a native ENTER/EXIT callback came from while presence is UNKNOWN. */
enum class CallbackOrigin {
    /** Treated as a genuine boundary crossing: recorded as GEOFENCE_TRANSITION / BOUNDARY_TRANSITION. */
    GENUINE,

    /** Could be a synthetic/initial callback: an ENTER is kept as observed (INITIAL_PRESENCE) evidence, never verified. */
    UNCERTAIN,

    /** The triggering location clearly contradicts the transition: no verified event is recorded. */
    CONTRADICTED,
}

/**
 * Callback-origin heuristic (pure). Registration uses setInitialTrigger(0), so Play Services emits no synthetic ENTER on
 * (re)registration; a callback of the CURRENT generation is therefore genuine evidence unless:
 *  1. it arrives within [SYNTHETIC_WINDOW_MS] after the last successful addGeofences (could still be an initial/replayed
 *     callback), or
 *  2. a fresh triggering location with a known accuracy clearly contradicts it: an ENTER whose accuracy circle lies
 *     entirely OUTSIDE the radius, or an EXIT whose accuracy circle lies entirely INSIDE it.
 * Limits: a missing/stale/accuracy-less location can never contradict (callback is then trusted); a genuine crossing within
 * the window after a re-registration is downgraded to observed evidence; this is a heuristic, not proof of origin.
 * Only applied while presence is UNKNOWN; with a known state the existing same-state suppression applies.
 */
object CallbackOriginPolicy {
    const val SYNTHETIC_WINDOW_MS = 10_000L

    fun assess(
        observed: Presence, previous: Presence, loc: FixSample?, radiusMeters: Double,
        lastRegistrationOkAtMs: Long?, nowMs: Long,
    ): CallbackOrigin {
        if (previous != Presence.UNKNOWN || observed == Presence.UNKNOWN) return CallbackOrigin.GENUINE
        val acc = loc?.accuracyMeters
        if (loc != null && LocationPolicy.boundaryEvidence(loc, nowMs) && acc != null && acc >= 0) {
            val clearlyOutside = loc.distanceToCenterMeters - acc > radiusMeters
            val clearlyInside = loc.distanceToCenterMeters + acc <= radiusMeters
            if (observed == Presence.INSIDE && clearlyOutside) return CallbackOrigin.UNCERTAIN
            if (observed == Presence.OUTSIDE && clearlyInside) return CallbackOrigin.CONTRADICTED
        }
        if (observed == Presence.INSIDE && lastRegistrationOkAtMs != null &&
            nowMs - lastRegistrationOkAtMs in 0..SYNTHETIC_WINDOW_MS
        ) return CallbackOrigin.UNCERTAIN
        // EXIT inside the window: an EXIT cannot be a synthetic "initial" callback, so it is kept as genuine evidence.
        return CallbackOrigin.GENUINE
    }
}
