package com.sriainfotech.geoattendance.geofence

import java.util.UUID

enum class SyncRunKind {
    NO_IDENTITY, TRANSPORT_UNAVAILABLE, BLOCKED_AUTH, DRAINED, MORE_WORK, RETRY_LATER, INTERRUPTED,
}

/** [retryAtMs] / [moreWork] tell the scheduler what to do next; [code] is a sanitized status. */
data class SyncRunResult(
    val kind: SyncRunKind,
    val retryAtMs: Long? = null,
    val sent: Int = 0,
    val synced: Int = 0,
)

const val DEVICE_NOT_AUTHORIZED = "DEVICE_NOT_AUTHORIZED"
const val PROBE_MIN_INTERVAL_MS = 5 * 60 * 1000L

class SyncConfig(
    val batchSize: Int = 50,
    val maxBatchesPerRun: Int = 20,
    val leaseMs: Long = 2 * 60 * 1000,
)

/**
 * One synchronization pass. Free of Android so every rule is unit-tested with fakes:
 * identity/epoch checks, session matching, bounded batches, retry scheduling, partial acceptance.
 *
 * It only marks an event SYNCED for an explicit per-event Accepted/AlreadyAccepted outcome of the
 * transport. Timeouts, exceptions, missing outcomes and unavailable transports never do.
 */
class SyncEngine(
    private val queue: DeliveryQueue,
    private val identities: SyncIdentityStore,
    private val transport: AttendanceTransport,
    private val sessions: SyncSessionProvider,
    private val clock: () -> Long = System::currentTimeMillis,
    private val retry: RetryPolicy = RetryPolicy(),
    private val config: SyncConfig = SyncConfig(),
    private val random01: () -> Double = { Math.random() },
    private val newClaimId: () -> String = { UUID.randomUUID().toString() },
    /** Instrumentation only (diagnostic latency log): (eventId, appliedAtMs) per event marked synced. Never affects sync. */
    private val onAcked: (String, Long) -> Unit = { _, _ -> },
    /** Called once when the server reports DEVICE_NOT_AUTHORIZED: stops geofence monitoring (no event is created). */
    private val onDeviceRevoked: () -> Unit = {},
    /** Privacy-safe diagnostic hook: (kind, allow-listed reason code). Never affects sync; failures are swallowed. */
    private val onDiag: (String, String) -> Unit = { _, _ -> },
) {
    private fun diag(kind: String, reason: String) { runCatching { onDiag(kind, reason) } }

    fun runOnce(): SyncRunResult {
        val result = run()
        identities.recordRun(clock(), result.kind.name)
        when (result.kind) {
            SyncRunKind.BLOCKED_AUTH -> diag("SYNC_AUTH_BLOCKED", "blocked_auth")
            SyncRunKind.RETRY_LATER -> diag("SYNC_RETRY_SCHEDULED", "retry_later")
            SyncRunKind.MORE_WORK -> diag("SYNC_UPLOAD_SCHEDULED", "more_work")
            else -> Unit
        }
        if (result.synced > 0) diag("SYNC_UPLOAD_ACKED", "acked_${result.synced.coerceAtMost(999)}")
        return result
    }

    private fun run(): SyncRunResult {
        val identity = identities.current() ?: return SyncRunResult(SyncRunKind.NO_IDENTITY)
        val epoch = identities.epoch()
        if (queue.recoverExpiredClaims(clock()) > 0) diag("SYNC_QUEUE_RECOVERY", "expired_claims")

        // Device binding: parked until an authorized session clears the flag. Nothing is sent, deleted or altered.
        if (identities.deviceRevoked()) {
            queue.blockWaiting(identity, DEVICE_NOT_AUTHORIZED)
            return SyncRunResult(SyncRunKind.BLOCKED_AUTH)
        }

        // Nothing can be delivered without an endpoint: leave every event untouched (PENDING). The session is still
        // probed (throttled) so the app can show an honest authentication status; the probe never changes any event.
        if (!transport.isAvailable()) {
            probeSession(identity, epoch)
            return SyncRunResult(SyncRunKind.TRANSPORT_UNAVAILABLE)
        }

        val session = sessions.resolve(identity)
        identities.recordSession(clock(), epoch, sessionCode(session, identity))
        if (session is SessionState.Failed && !session.reason.definite) {
            // Offline / refresh trouble: nothing is lost, nothing is blocked; try again later.
            val at = clock() + retry.delayMs(0, random01())
            return SyncRunResult(SyncRunKind.RETRY_LATER, retryAtMs = at)
        }
        if (session !is SessionState.Authorized || !matches(session, identity)) {
            queue.blockWaiting(identity, sessionCode(session, identity))
            return SyncRunResult(SyncRunKind.BLOCKED_AUTH)
        }
        queue.unblockAuth(identity)

        var sent = 0
        var synced = 0
        repeat(config.maxBatchesPerRun) {
            if (stale(identity, epoch)) return SyncRunResult(SyncRunKind.INTERRUPTED, sent = sent, synced = synced)
            val now = clock()
            val claim = queue.claim(identity, config.batchSize, now, config.leaseMs, newClaimId())
                ?: return finish(identity, sent, synced)
            // Logout / account switch between the claim and the request: never send under a stale session.
            if (stale(identity, epoch) || !session.isCurrent()) {
                queue.releaseClaim(claim.claimId)
                return SyncRunResult(SyncRunKind.INTERRUPTED, sent = sent, synced = synced)
            }
            sent += claim.events.size
            if (sent == claim.events.size) diag("SYNC_UPLOAD_ATTEMPTED", "batch")
            val response = try {
                transport.send(identity, session, claim.events)
            } catch (e: Exception) {
                TransportResponse.Failed("EXCEPTION")
            }
            when (response) {
                TransportResponse.Unavailable -> {
                    queue.releaseClaim(claim.claimId)
                    return SyncRunResult(SyncRunKind.TRANSPORT_UNAVAILABLE, sent = sent - claim.events.size, synced = synced)
                }
                is TransportResponse.Failed -> {
                    val at = retryAllAt(claim, response.code, response.minDelayMs)
                    return SyncRunResult(SyncRunKind.RETRY_LATER, retryAtMs = at, sent = sent, synced = synced)
                }
                is TransportResponse.Outcomes -> {
                    // The result is applied by claim id even if the user logged out meanwhile: the server's
                    // acknowledgement belongs to the event's own employee, never to the current session.
                    val applied = resolve(claim, response)
                    synced += applied.synced
                    if (applied.deviceRevoked) {
                        identities.setDeviceRevoked(true, identity.employeeUid)
                        queue.blockWaiting(identity, DEVICE_NOT_AUTHORIZED)
                        runCatching { onDeviceRevoked() }
                        return SyncRunResult(SyncRunKind.BLOCKED_AUTH, sent = sent, synced = synced)
                    }
                    if (applied.stop) {
                        return SyncRunResult(applied.kind, retryAtMs = applied.retryAtMs, sent = sent, synced = synced)
                    }
                }
            }
        }
        return finish(identity, sent, synced)
    }

    private fun sessionCode(session: SessionState, identity: SyncIdentity): String = when (session) {
        is SessionState.Authorized -> if (matches(session, identity)) "AUTHORIZED" else "SESSION_MISMATCH"
        is SessionState.Failed -> session.reason.code
        SessionState.None -> "NO_SESSION"
        SessionState.Unavailable -> "SESSION_UNAVAILABLE"
    }

    private fun probeSession(identity: SyncIdentity, epoch: Int) {
        val now = clock()
        val last = identities.lastSessionAt()
        if (identities.lastSessionEpoch() == epoch && last != null && now - last < PROBE_MIN_INTERVAL_MS) return
        val session = sessions.resolve(identity)
        if (!stale(identity, epoch)) identities.recordSession(now, epoch, sessionCode(session, identity))
    }

    private fun finish(identity: SyncIdentity, sent: Int, synced: Int): SyncRunResult =
        if (queue.hasEligible(identity, clock())) SyncRunResult(SyncRunKind.MORE_WORK, sent = sent, synced = synced)
        else queue.earliestRetryAt(identity)?.let { SyncRunResult(SyncRunKind.RETRY_LATER, retryAtMs = it, sent = sent, synced = synced) }
            ?: SyncRunResult(SyncRunKind.DRAINED, sent = sent, synced = synced)

    private fun stale(identity: SyncIdentity, epoch: Int) =
        identities.epoch() != epoch || identities.current() != identity

    private fun matches(s: SessionState.Authorized, i: SyncIdentity) =
        s.employeeUid == i.employeeUid && s.projectId == i.projectId && s.environment == i.environment

    private fun retryAllAt(claim: Claim, code: String, minDelayMs: Long = 0): Long {
        var earliest = Long.MAX_VALUE
        val now = clock()
        val resolutions = claim.events.associate { e ->
            val at = now + maxOf(minDelayMs, retry.delayMs(e.attempt, random01()))
            earliest = minOf(earliest, at)
            e.id to Resolution.RetryAt(at, code)
        }
        queue.applyResolutions(claim.claimId, resolutions)
        return earliest
    }

    private class Applied(
        val synced: Int, val stop: Boolean, val kind: SyncRunKind = SyncRunKind.MORE_WORK, val retryAtMs: Long? = null,
        val deviceRevoked: Boolean = false,
    )

    private fun resolve(claim: Claim, response: TransportResponse.Outcomes): Applied {
        val now = clock()
        var authProblem = false
        var deviceProblem = false
        var retryable = false
        var earliest = Long.MAX_VALUE
        val resolutions = HashMap<String, Resolution>()
        for (e in claim.events) {
            val outcome = response.byEventId[e.id]
            resolutions[e.id] = when (outcome) {
                is EventOutcome.Accepted -> Resolution.Synced(outcome.ackedAtMs ?: now)
                is EventOutcome.AlreadyAccepted ->
                    if (outcome.eventId == e.id) Resolution.Synced(outcome.ackedAtMs ?: now) else Resolution.Rejected("IDENTITY_MISMATCH")
                is EventOutcome.Rejected -> Resolution.Rejected(outcome.code.take(40))
                EventOutcome.AuthRequired -> { authProblem = true; Resolution.Blocked("AUTH_REQUIRED") }
                EventOutcome.DeviceNotAuthorized -> { deviceProblem = true; Resolution.Blocked(DEVICE_NOT_AUTHORIZED) }
                EventOutcome.AuthorizationDenied -> { authProblem = true; Resolution.Blocked("AUTHORIZATION_DENIED") }
                is EventOutcome.Retryable, null -> {
                    retryable = true
                    val at = now + retry.delayMs(e.attempt, random01())
                    earliest = minOf(earliest, at)
                    Resolution.RetryAt(at, (outcome as? EventOutcome.Retryable)?.code?.take(40) ?: "MISSING_OUTCOME")
                }
            }
        }
        queue.applyResolutions(claim.claimId, resolutions)
        resolutions.values.filterIsInstance<Resolution.Rejected>().firstOrNull()?.let { diag("SYNC_EVENT_REJECTED", SessionDiagnostics.sanitizeReason(it.code)) }
        // Measurement only: stamp the local ack time of every event the server acknowledged (accepted / already accepted).
        for ((id, r) in resolutions) if (r is Resolution.Synced) runCatching { onAcked(id, now) }
        val synced = resolutions.values.count { it is Resolution.Synced }
        return when {
            deviceProblem -> Applied(synced, true, SyncRunKind.BLOCKED_AUTH, deviceRevoked = true)
            authProblem -> Applied(synced, true, SyncRunKind.BLOCKED_AUTH)
            retryable -> Applied(synced, true, SyncRunKind.RETRY_LATER, earliest)
            else -> Applied(synced, false)
        }
    }
}

/** Where a follow-up run goes. Immediate triggers and delayed retries use DIFFERENT unique-work names. */
enum class ScheduleKind { IMMEDIATE, RETRY }

data class ScheduleDecision(val kind: ScheduleKind, val delayMs: Long)

/** Scheduling decisions, kept pure so they can be tested without WorkManager. */
object SyncSchedulingPolicy {
    const val MIN_DELAY_MS = 15_000L

    /**
     * Only an immediate (undelayed) run is expedited: WorkManager forbids delayed expedited work, and on API < 31 expedited
     * work needs a foreground-service notification (not used). Delayed backoff retries stay ordinary work.
     */
    fun useExpedited(delayMs: Long, sdkInt: Int) = delayMs <= 0L && sdkInt >= 31

    /**
     * What to schedule after a run, or null when nothing useful can happen (an explicit trigger will).
     *
     * A delayed retry must never sit in front of an immediate trigger: if one unique chain held both, a
     * 6-hour backoff would block a freshly recorded event behind it (a lost wakeup in practice). So
     * retries live under their own name and never delay the immediate chain.
     */
    fun decide(result: SyncRunResult, nowMs: Long): ScheduleDecision? = when (result.kind) {
        SyncRunKind.MORE_WORK -> ScheduleDecision(ScheduleKind.IMMEDIATE, 0L)
        SyncRunKind.RETRY_LATER ->
            ScheduleDecision(ScheduleKind.RETRY, maxOf(MIN_DELAY_MS, (result.retryAtMs ?: nowMs) - nowMs))
        // No identity / no endpoint / no session: re-running immediately would only burn battery.
        // Login, resume, a new event and the network constraint are the triggers instead.
        SyncRunKind.NO_IDENTITY, SyncRunKind.TRANSPORT_UNAVAILABLE, SyncRunKind.BLOCKED_AUTH, SyncRunKind.DRAINED -> null
        // Logout / switch: the new identity's own trigger schedules its work.
        SyncRunKind.INTERRUPTED -> null
    }

    /** Delay before the next worker run, or null when nothing should be scheduled. */
    fun nextDelayMs(result: SyncRunResult, nowMs: Long): Long? = decide(result, nowMs)?.delayMs

    /**
     * A new immediate trigger is only needed when no run is already waiting: a waiting run will scan
     * the queue after the triggering write was committed, so it covers it. A run that is only RUNNING
     * may already have scanned, so it does NOT cover the trigger.
     */
    fun needsImmediateRun(workStates: List<String>): Boolean = workStates.none { it == "ENQUEUED" || it == "BLOCKED" }
}
