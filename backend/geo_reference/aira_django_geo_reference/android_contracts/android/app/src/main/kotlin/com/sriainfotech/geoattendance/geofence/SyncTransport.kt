package com.sriainfotech.geoattendance.geofence

/** The server's verdict for ONE event. Only [Accepted] / [AlreadyAccepted] may lead to SYNCED. */
sealed class EventOutcome {
    /** The trusted server stored the event. */
    data class Accepted(val ackedAtMs: Long? = null) : EventOutcome()

    /** The server already has this event; [eventId] must equal the event's UUID (identity match). */
    data class AlreadyAccepted(val eventId: String, val ackedAtMs: Long? = null) : EventOutcome()
    data class Retryable(val code: String) : EventOutcome()
    data object AuthRequired : EventOutcome()
    data object AuthorizationDenied : EventOutcome()

    /** This phone is not (or no longer) the employee's registered device: rows are parked, nothing is deleted or altered. */
    data object DeviceNotAuthorized : EventOutcome()

    /** A permanent validation rejection: kept for review, never retried automatically. */
    data class Rejected(val code: String) : EventOutcome()
}

sealed class TransportResponse {
    /** No ingestion endpoint exists (Task 7.3). Nothing was sent. */
    data object Unavailable : TransportResponse()

    /**
     * The request as a whole failed (timeout, offline, 5xx, rate limit). No event is acknowledged; the events stay queued
     * and are retried with their ORIGINAL ids. [minDelayMs] raises the retry delay (for example for rate limiting).
     */
    data class Failed(val code: String, val minDelayMs: Long = 0) : TransportResponse()

    /** Per-event outcomes (partial batch acceptance). Events without an outcome are NOT acknowledged. */
    data class Outcomes(val byEventId: Map<String, EventOutcome>) : TransportResponse()
}

/**
 * The seam to the future trusted attendance-ingestion endpoint (Task 7.3). Implementations send
 * the immutable payload with the original event UUID as the idempotency key.
 */
interface AttendanceTransport {
    fun isAvailable(): Boolean
    fun send(identity: SyncIdentity, session: SessionState.Authorized, events: List<DeliveryEvent>): TransportResponse
}

/** Used only when no transport is configured (tests): it can never acknowledge anything. */
object UnavailableTransport : AttendanceTransport {
    override fun isAvailable() = false
    override fun send(identity: SyncIdentity, session: SessionState.Authorized, events: List<DeliveryEvent>) =
        TransportResponse.Unavailable
}

sealed class SessionState {
    data object None : SessionState()

    /** A session may exist but this process cannot prove it (e.g. no native Firebase session access). */
    data object Unavailable : SessionState()

    /**
     * The session could not be established. [SessionFailure.definite] failures (no user, mismatch, inactive...) block
     * delivery; transient ones (network, refresh) keep the events pending for a retry. Events are never touched.
     */
    data class Failed(val reason: SessionFailure) : SessionState()

    /** A verified session for exactly this employee/project/environment. */
    data class Authorized(
        val employeeUid: String,
        val projectId: String,
        val environment: String,
        val tokenProvider: () -> String?,
        /** Cheap re-check (no network, no token): the identity epoch and the signed-in user are still the ones resolved. */
        val isCurrent: () -> Boolean = { true },
    ) : SessionState()
}

/**
 * Resolves the authorized session a background worker may deliver under. No credential is ever
 * stored in SQLite, SharedPreferences or WorkManager input: implementations must use the Firebase
 * SDK's own session/token handling.
 */
interface SyncSessionProvider {
    fun resolve(identity: SyncIdentity): SessionState
}

/**
 * Task 7.2: native Firebase sessions are not wired (see docs): without a transport this is moot,
 * and pretending to have a session would bypass authentication.
 */
object UnavailableSessionProvider : SyncSessionProvider {
    override fun resolve(identity: SyncIdentity): SessionState = SessionState.Unavailable
}
