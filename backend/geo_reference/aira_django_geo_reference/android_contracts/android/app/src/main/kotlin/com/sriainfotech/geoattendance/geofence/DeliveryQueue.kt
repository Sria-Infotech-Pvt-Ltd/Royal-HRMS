package com.sriainfotech.geoattendance.geofence

/** Whose events a sync run may touch: one Firebase UID in one project/environment. */
data class SyncIdentity(val employeeUid: String, val projectId: String, val environment: String)

/** The immutable payload of one event, exactly as detected. Never altered or re-keyed on retry. */
data class DeliveryEvent(
    val id: String,
    val employeeUid: String,
    val officeId: String,
    val officeConfigVersion: Int,
    val projectId: String,
    val environment: String,
    val registrationGeneration: Int,
    val type: String,
    val detectedAtMs: Long,
    val source: String,
    val classification: String,
    val latitude: Double?,
    val longitude: Double?,
    val accuracyMeters: Double?,
    val attempt: Int,
)

data class Claim(val claimId: String, val events: List<DeliveryEvent>, val expiresAtMs: Long)

/** What a worker decided for one claimed event. */
sealed class Resolution {
    data class Synced(val ackAtMs: Long) : Resolution()
    data class RetryAt(val atMs: Long, val code: String) : Resolution()
    data class Blocked(val code: String) : Resolution()
    data class Rejected(val code: String) : Resolution()
}

data class QueueStatus(
    val pending: Int = 0,
    val inFlight: Int = 0,
    val retryWait: Int = 0,
    val blockedAuth: Int = 0,
    val rejected: Int = 0,
    val synced: Int = 0,
    val lastSyncedAtMs: Long? = null,
    val nextAttemptAtMs: Long? = null,
) {
    /** Events that exist locally but are not yet acknowledged by the server. */
    val unsynced get() = pending + inFlight + retryWait + blockedAuth
}

data class AckSummary(val applied: Int, val stale: Int)

/**
 * The delivery queue over the existing events table (no second attendance store).
 *
 * Every state transition is one conditional UPDATE inside a transaction, so two workers can never
 * claim the same event and a worker whose claim was replaced can never acknowledge it
 * ("stale acknowledgement"). Only employee events of the requested identity are ever visible;
 * lab and legacy events are excluded by the query AND by database triggers.
 */
class DeliveryQueue(private val db: SqlDb) {
    private val scope =
        "monitoring_mode = 'EMPLOYEE' AND employee_uid = ? AND project_id = ? AND environment = ?"

    private fun identityArgs(i: SyncIdentity) = listOf(i.employeeUid, i.projectId, i.environment)

    /**
     * Claims whose lease ran out (the worker died) go back to RETRY_WAIT, eligible immediately.
     * The attempt stays counted: the request may or may not have reached the server, so the retry
     * relies on the server's idempotency by event UUID.
     */
    fun recoverExpiredClaims(nowMs: Long): Int = db.update(
        "UPDATE events SET delivery_state = 'RETRY_WAIT', delivery_failure_code = 'CLAIM_EXPIRED', " +
            "delivery_next_attempt_at = ?, delivery_claim_id = NULL, delivery_claim_expires_at = NULL " +
            "WHERE delivery_state = 'IN_FLIGHT' AND delivery_claim_expires_at <= ?",
        listOf(nowMs, nowMs),
    )

    /** Atomically claims up to [limit] eligible events (oldest first) under a new lease. */
    fun claim(identity: SyncIdentity, limit: Int, nowMs: Long, leaseMs: Long, claimId: String): Claim? =
        db.inTransaction {
            recoverExpiredClaims(nowMs)
            val ids = db.query(
                "SELECT id FROM events WHERE $scope AND (delivery_state = 'PENDING' OR " +
                    "(delivery_state = 'RETRY_WAIT' AND COALESCE(delivery_next_attempt_at, 0) <= ?)) " +
                    "ORDER BY detected_at, seq LIMIT ?",
                identityArgs(identity) + listOf(nowMs, limit),
            ) { it.string(0)!! }
            if (ids.isEmpty()) return@inTransaction null
            var claimed = 0
            for (id in ids) {
                claimed += db.update(
                    "UPDATE events SET delivery_state = 'IN_FLIGHT', delivery_claim_id = ?, " +
                        "delivery_claim_expires_at = ?, delivery_attempts = delivery_attempts + 1, " +
                        "delivery_last_attempt_at = ? WHERE id = ? AND delivery_state IN ('PENDING','RETRY_WAIT')",
                    listOf(claimId, nowMs + leaseMs, nowMs, id),
                )
            }
            if (claimed == 0) return@inTransaction null
            val events = db.query(
                "SELECT id, employee_uid, office_id, office_config_version, project_id, environment, " +
                    "registration_generation, type, detected_at, source, classification, lat, lng, accuracy, " +
                    "delivery_attempts FROM events WHERE delivery_claim_id = ? AND delivery_state = 'IN_FLIGHT' " +
                    "ORDER BY detected_at, seq",
                listOf(claimId),
            ) { r ->
                DeliveryEvent(
                    id = r.string(0)!!, employeeUid = r.string(1)!!, officeId = r.string(2)!!,
                    officeConfigVersion = r.long(3)!!.toInt(), projectId = r.string(4)!!, environment = r.string(5)!!,
                    registrationGeneration = r.long(6)!!.toInt(), type = r.string(7)!!, detectedAtMs = r.long(8)!!,
                    source = r.string(9)!!, classification = r.string(10)!!, latitude = r.double(11),
                    longitude = r.double(12), accuracyMeters = r.double(13), attempt = r.long(14)!!.toInt(),
                )
            }
            Claim(claimId, events, nowMs + leaseMs)
        }

    /**
     * Applies per-event results. An update only matches while the event is still IN_FLIGHT under
     * [claimId]; if the lease expired and a newer worker re-claimed it, this is "stale" and ignored.
     */
    fun applyResolutions(claimId: String, resolutions: Map<String, Resolution>): AckSummary =
        db.inTransaction {
            var applied = 0
            var stale = 0
            for ((id, r) in resolutions) {
                val n = when (r) {
                    is Resolution.Synced -> db.update(
                        "UPDATE events SET delivery_state = 'SYNCED', delivered_at = ?, delivery_claim_id = NULL, " +
                            "delivery_claim_expires_at = NULL, delivery_next_attempt_at = NULL, delivery_failure_code = NULL " +
                            "WHERE id = ? AND delivery_claim_id = ? AND delivery_state = 'IN_FLIGHT'",
                        listOf(r.ackAtMs, id, claimId),
                    )
                    is Resolution.RetryAt -> db.update(
                        "UPDATE events SET delivery_state = 'RETRY_WAIT', delivery_next_attempt_at = ?, " +
                            "delivery_failure_code = ?, delivery_claim_id = NULL, delivery_claim_expires_at = NULL " +
                            "WHERE id = ? AND delivery_claim_id = ? AND delivery_state = 'IN_FLIGHT'",
                        listOf(r.atMs, r.code, id, claimId),
                    )
                    is Resolution.Blocked -> db.update(
                        "UPDATE events SET delivery_state = 'BLOCKED_AUTH', delivery_failure_code = ?, " +
                            "delivery_claim_id = NULL, delivery_claim_expires_at = NULL, delivery_next_attempt_at = NULL " +
                            "WHERE id = ? AND delivery_claim_id = ? AND delivery_state = 'IN_FLIGHT'",
                        listOf(r.code, id, claimId),
                    )
                    is Resolution.Rejected -> db.update(
                        "UPDATE events SET delivery_state = 'REJECTED', delivery_failure_code = ?, " +
                            "delivery_claim_id = NULL, delivery_claim_expires_at = NULL, delivery_next_attempt_at = NULL " +
                            "WHERE id = ? AND delivery_claim_id = ? AND delivery_state = 'IN_FLIGHT'",
                        listOf(r.code, id, claimId),
                    )
                }
                if (n == 1) applied++ else stale++
            }
            AckSummary(applied, stale)
        }

    /**
     * The claim was never sent (logout, transport gone): the events go back to PENDING and the
     * attempt that was reserved for them is not counted.
     */
    fun releaseClaim(claimId: String): Int = db.update(
        "UPDATE events SET delivery_state = 'PENDING', delivery_claim_id = NULL, delivery_claim_expires_at = NULL, " +
            "delivery_attempts = MAX(delivery_attempts - 1, 0) " +
            "WHERE delivery_claim_id = ? AND delivery_state = 'IN_FLIGHT'",
        listOf(claimId),
    )

    /** No usable session: waiting events are parked (kept) until an authorized session exists. */
    fun blockWaiting(identity: SyncIdentity, code: String): Int = db.update(
        "UPDATE events SET delivery_state = 'BLOCKED_AUTH', delivery_failure_code = ?, delivery_next_attempt_at = NULL " +
            "WHERE $scope AND delivery_state IN ('PENDING','RETRY_WAIT')",
        listOf(code) + identityArgs(identity),
    )

    /** A matching authorized session exists again. */
    fun unblockAuth(identity: SyncIdentity): Int = db.update(
        "UPDATE events SET delivery_state = 'PENDING', delivery_failure_code = NULL " +
            "WHERE $scope AND delivery_state = 'BLOCKED_AUTH'",
        identityArgs(identity),
    )

    fun hasEligible(identity: SyncIdentity, nowMs: Long): Boolean = db.query(
        "SELECT 1 FROM events WHERE $scope AND (delivery_state = 'PENDING' OR " +
            "(delivery_state = 'RETRY_WAIT' AND COALESCE(delivery_next_attempt_at, 0) <= ?)) LIMIT 1",
        identityArgs(identity) + listOf(nowMs),
    ) { it.long(0) }.isNotEmpty()

    /** Earliest time a RETRY_WAIT event becomes eligible again (null when none). */
    fun earliestRetryAt(identity: SyncIdentity): Long? = db.query(
        "SELECT MIN(delivery_next_attempt_at) FROM events WHERE $scope AND delivery_state = 'RETRY_WAIT'",
        identityArgs(identity),
    ) { it.long(0) }.firstOrNull()

    /** Counts for exactly this identity; nothing about anyone else's events. */
    fun status(identity: SyncIdentity): QueueStatus {
        val counts = db.query(
            "SELECT delivery_state, COUNT(*) FROM events WHERE $scope GROUP BY delivery_state",
            identityArgs(identity),
        ) { it.string(0)!! to it.long(1)!!.toInt() }.toMap()
        val last = db.query(
            "SELECT MAX(delivered_at) FROM events WHERE $scope AND delivery_state = 'SYNCED'",
            identityArgs(identity),
        ) { it.long(0) }.firstOrNull()
        return QueueStatus(
            pending = counts[DeliveryState.PENDING] ?: 0,
            inFlight = counts[DeliveryState.IN_FLIGHT] ?: 0,
            retryWait = counts[DeliveryState.RETRY_WAIT] ?: 0,
            blockedAuth = counts[DeliveryState.BLOCKED_AUTH] ?: 0,
            rejected = counts[DeliveryState.REJECTED] ?: 0,
            synced = counts[DeliveryState.SYNCED] ?: 0,
            lastSyncedAtMs = last,
            nextAttemptAtMs = earliestRetryAt(identity),
        )
    }
}

/** Retry timing: exponential backoff from [baseMs], capped, with bounded jitter. */
class RetryPolicy(
    private val baseMs: Long = 30_000,
    private val capMs: Long = 6 * 60 * 60 * 1000,
    private val jitterRatio: Double = 0.2,
) {
    /**
     * Delay before attempt number [attempt]+1, where [attempt] is how many were already made (>=1).
     * [random01] in [0,1) spreads clients; 0.5 means no jitter.
     */
    fun delayMs(attempt: Int, random01: Double = 0.5): Long {
        val exp = (attempt - 1).coerceIn(0, 30)
        val raw = minOf(capMs, baseMs * (1L shl exp))
        val jitter = (random01 - 0.5) * 2 * jitterRatio // [-ratio, +ratio)
        return (raw + (raw * jitter).toLong()).coerceIn(baseMs / 2, capMs)
    }
}

/** The employee the device currently syncs for. Persisted (not a credential) and epoch-versioned. */
class SyncIdentityStore(private val db: SqlDb) {
    private fun get(k: String) = db.query("SELECT v FROM kv WHERE k = ?", listOf(k)) { it.string(0) }.firstOrNull()
    private fun put(k: String, v: String?) {
        if (v == null) db.execute("DELETE FROM kv WHERE k = ?", listOf(k))
        else db.execute("INSERT OR REPLACE INTO kv(k, v) VALUES(?, ?)", listOf(k, v))
    }

    fun current(): SyncIdentity? {
        val uid = get("sync_uid") ?: return null
        val project = get("sync_project") ?: return null
        val env = get("sync_env") ?: return null
        return SyncIdentity(uid, project, env)
    }

    /** Incremented whenever who we sync for changes (login, logout, switch). */
    fun epoch(): Int = get("sync_epoch")?.toIntOrNull() ?: 0

    /** Returns true when the identity actually changed. */
    fun set(identity: SyncIdentity): Boolean = db.inTransaction {
        if (current() == identity) return@inTransaction false
        put("sync_uid", identity.employeeUid); put("sync_project", identity.projectId); put("sync_env", identity.environment)
        put("sync_epoch", (epoch() + 1).toString())
        true
    }

    fun clear(): Boolean = db.inTransaction {
        if (current() == null) return@inTransaction false
        put("sync_uid", null); put("sync_project", null); put("sync_env", null)
        put("sync_epoch", (epoch() + 1).toString())
        true
    }

    fun recordRun(atMs: Long, code: String) {
        put("sync_last_run_at", atMs.toString()); put("sync_last_result", code)
    }

    /** The last session-resolution outcome (a stable code, never a token) for the CURRENT identity epoch. */
    fun recordSession(atMs: Long, epoch: Int, code: String) {
        put("sync_session_at", atMs.toString()); put("sync_session_epoch", epoch.toString()); put("sync_session_code", code)
    }

    fun lastSessionAt(): Long? = get("sync_session_at")?.toLongOrNull()
    fun lastSessionEpoch(): Int? = get("sync_session_epoch")?.toIntOrNull()
    fun lastSessionCode(epoch: Int): String? = if (lastSessionEpoch() == epoch) get("sync_session_code") else null

    /**
     * Device binding: the server said this phone is not the registered device. Persisted (kv) so that it survives process
     * death; while set nothing is sent and monitoring cannot start. Cleared only when an authorized session is established.
     */
    fun deviceRevoked(): Boolean = get("device_revoked") == "1"
    fun setDeviceRevoked(v: Boolean, revokedUid: String? = null) {
        put("device_revoked", if (v) "1" else null)
        put("device_revoked_uid", if (v) revokedUid else null)
    }

    /**
     * The flag belongs to the employee whose proof the server rejected. A DIFFERENT employee whose own state the server has just
     * confirmed (unrestricted or authorized) is not affected by it. The revoked employee themself, or a flag whose owner is unknown
     * (set before this record existed), is never cleared here: those still need an authorized session or an administrator rollback.
     */
    fun clearDeviceRevokedForOtherEmployee(uid: String): Boolean {
        val owner = get("device_revoked_uid")
        if (!deviceRevoked() || owner.isNullOrEmpty() || owner == uid) return false
        setDeviceRevoked(false)
        return true
    }

    fun lastRunAt(): Long? = get("sync_last_run_at")?.toLongOrNull()
    fun lastResult(): String? = get("sync_last_result")
}
