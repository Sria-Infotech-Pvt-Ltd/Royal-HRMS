package com.sriainfotech.geoattendance.geofence

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test
import java.util.Collections

class DeliveryQueueTest {
    private val f = Fixture()
    private val now = 1_000_000L

    private fun claim(who: SyncIdentity = ALICE, limit: Int = 50, id: String = "c1", at: Long = now, lease: Long = 60_000) =
        f.queue.claim(who, limit, at, lease, id)

    @Test fun newEmployeeEventsAreQueuedAsPending() {
        f.add(employeeEvent("e1"))
        assertEquals(DeliveryState.PENDING, f.state("e1"))
        assertEquals(1, f.queue.status(ALICE).pending)
    }

    @Test fun claimingMarksEventsInFlightWithALeaseAndCountsTheAttempt() {
        f.add(employeeEvent("e1"), employeeEvent("e2", at = 2_000))
        val c = claim()!!
        assertEquals(listOf("e1", "e2"), c.events.map { it.id }) // oldest first
        assertEquals(DeliveryState.IN_FLIGHT, f.state("e1"))
        assertEquals("c1", f.column("e1", "delivery_claim_id"))
        assertEquals((now + 60_000).toString(), f.column("e1", "delivery_claim_expires_at"))
        assertEquals(1, f.attempts("e1"))
        assertEquals(now.toString(), f.column("e1", "delivery_last_attempt_at"))
        assertNull(claim(id = "c2")) // nothing left to claim
    }

    @Test fun twoWorkersCanNeverClaimTheSameEvent() {
        repeat(40) { f.add(employeeEvent("e$it", at = it.toLong())) }
        val claimed = Collections.synchronizedList(mutableListOf<String>())
        val threads = List(6) { n ->
            Thread {
                repeat(10) { k ->
                    f.queue.claim(ALICE, 7, now, 60_000, "w$n-$k")?.events?.forEach { claimed.add(it.id) }
                }
            }
        }
        threads.forEach { it.start() }
        threads.forEach { it.join() }
        assertEquals(40, claimed.size)
        assertEquals(40, claimed.toSet().size)
    }

    @Test fun anAbandonedClaimIsRecoveredAndRetriedUnderANewClaim() {
        f.add(employeeEvent("e1"))
        claim(id = "dead", lease = 10_000)
        assertNull(claim(id = "early", at = now + 5_000)) // lease still valid
        assertEquals(1, f.queue.recoverExpiredClaims(now + 10_000))
        assertEquals(DeliveryState.RETRY_WAIT, f.state("e1"))
        assertEquals("CLAIM_EXPIRED", f.column("e1", "delivery_failure_code"))
        val c = claim(id = "alive", at = now + 10_000)!!
        assertEquals(listOf("e1"), c.events.map { it.id })
        assertEquals("the abandoned attempt stays counted", 2, c.events.single().attempt)
    }

    @Test fun claimingItselfRecoversExpiredClaims() {
        f.add(employeeEvent("e1"))
        claim(id = "dead", lease = 1_000)
        assertNotNull(claim(id = "next", at = now + 2_000))
    }

    @Test fun aStaleWorkerCannotAcknowledgeAnEventARecentClaimOwns() {
        f.add(employeeEvent("e1"))
        claim(id = "old", lease = 1_000)
        val fresh = claim(id = "new", at = now + 2_000)!!
        val stale = f.queue.applyResolutions("old", mapOf("e1" to Resolution.Synced(now + 3_000)))
        assertEquals(AckSummary(applied = 0, stale = 1), stale)
        assertEquals(DeliveryState.IN_FLIGHT, f.state("e1"))
        assertEquals("new", f.column("e1", "delivery_claim_id"))
        assertEquals(AckSummary(1, 0), f.queue.applyResolutions(fresh.claimId, mapOf("e1" to Resolution.Synced(now + 4_000))))
        assertEquals(DeliveryState.SYNCED, f.state("e1"))
    }

    @Test fun syncedStoresTheAcknowledgementAndClearsTheClaim() {
        f.add(employeeEvent("e1"))
        claim()
        f.queue.applyResolutions("c1", mapOf("e1" to Resolution.Synced(now + 50)))
        assertEquals((now + 50).toString(), f.column("e1", "delivered_at"))
        assertNull(f.column("e1", "delivery_claim_id"))
        assertNull(f.column("e1", "delivery_failure_code"))
        assertEquals(now + 50, f.queue.status(ALICE).lastSyncedAtMs)
    }

    @Test fun duplicateAcknowledgementIsIgnored() {
        f.add(employeeEvent("e1"))
        claim()
        assertEquals(AckSummary(1, 0), f.queue.applyResolutions("c1", mapOf("e1" to Resolution.Synced(now + 1))))
        assertEquals(AckSummary(0, 1), f.queue.applyResolutions("c1", mapOf("e1" to Resolution.Synced(now + 2))))
        assertEquals("the first acknowledgement stands", (now + 1).toString(), f.column("e1", "delivered_at"))
    }

    @Test fun retryWaitIsNotEligibleUntilItsScheduledTime() {
        f.add(employeeEvent("e1"))
        claim()
        f.queue.applyResolutions("c1", mapOf("e1" to Resolution.RetryAt(now + 60_000, "NETWORK")))
        assertEquals(DeliveryState.RETRY_WAIT, f.state("e1"))
        assertFalse(f.queue.hasEligible(ALICE, now + 59_999))
        assertTrue(f.queue.hasEligible(ALICE, now + 60_000))
        assertEquals(now + 60_000, f.queue.earliestRetryAt(ALICE))
        assertNull(claim(id = "early", at = now + 59_999))
        assertEquals(2, claim(id = "ok", at = now + 60_000)!!.events.single().attempt)
    }

    @Test fun partialBatchResultsAreAppliedPerEvent() {
        f.add(employeeEvent("a", at = 1), employeeEvent("b", at = 2), employeeEvent("c", at = 3), employeeEvent("d", at = 4))
        claim()
        f.queue.applyResolutions(
            "c1",
            mapOf(
                "a" to Resolution.Synced(now), "b" to Resolution.RetryAt(now + 1000, "5XX"),
                "c" to Resolution.Rejected("INVALID_EVENT"), "d" to Resolution.Blocked("AUTH_REQUIRED"),
            ),
        )
        assertEquals(
            listOf("SYNCED", "RETRY_WAIT", "REJECTED", "BLOCKED_AUTH"),
            listOf("a", "b", "c", "d").map { f.state(it) },
        )
    }

    @Test fun anUnsentClaimIsReleasedWithoutCountingTheAttempt() {
        f.add(employeeEvent("e1"))
        claim()
        assertEquals(1, f.queue.releaseClaim("c1"))
        assertEquals(DeliveryState.PENDING, f.state("e1"))
        assertEquals(0, f.attempts("e1"))
        assertNull(f.column("e1", "delivery_claim_id"))
    }

    @Test fun waitingEventsAreParkedWhenThereIsNoSessionAndResumeWhenOneExists() {
        f.add(employeeEvent("e1", at = 1), employeeEvent("e2", at = 2))
        claim(limit = 1)
        f.queue.applyResolutions("c1", mapOf("e1" to Resolution.RetryAt(now + 1000, "X")))
        assertEquals(2, f.queue.blockWaiting(ALICE, "NO_SESSION"))
        assertEquals(listOf("BLOCKED_AUTH", "BLOCKED_AUTH"), listOf("e1", "e2").map { f.state(it) })
        assertFalse(f.queue.hasEligible(ALICE, now + 10_000_000))
        assertEquals(2, f.queue.unblockAuth(ALICE))
        assertEquals(DeliveryState.PENDING, f.state("e1"))
    }

    // ------------------------------------------------------------ isolation

    @Test fun onlyTheMatchingEmployeeProjectAndEnvironmentAreClaimed() {
        val prod = ALICE.copy(projectId = "geo-attendance-cfff0", environment = "production")
        f.add(
            employeeEvent("alice", ALICE), employeeEvent("bob", BOB), employeeEvent("prod", prod),
            employeeEvent("other-project", ALICE.copy(projectId = "someone-elses-project")),
        )
        assertEquals(listOf("alice"), claim(ALICE)!!.events.map { it.id })
        assertEquals(listOf("bob"), f.queue.claim(BOB, 50, now, 1000, "b")!!.events.map { it.id })
        assertEquals(listOf("prod"), f.queue.claim(prod, 50, now, 1000, "p")!!.events.map { it.id })
        // Emulator events are invisible to a production identity and vice versa.
        assertEquals(DeliveryState.PENDING, f.state("other-project"))
    }

    @Test fun labAndLegacyEventsAreNeverClaimedOrChanged() {
        f.add(labEvent("lab"), legacyEvent("legacy"), employeeEvent("real"))
        assertEquals(listOf("real"), claim()!!.events.map { it.id })
        assertEquals(DeliveryState.NOT_SYNCABLE, f.state("lab"))
        assertEquals(DeliveryState.NOT_SYNCABLE, f.state("legacy"))
        f.queue.blockWaiting(ALICE, "X"); f.queue.unblockAuth(ALICE)
        assertEquals(DeliveryState.NOT_SYNCABLE, f.state("lab"))
        for (id in listOf("lab", "legacy")) {
            try {
                f.db.execute("UPDATE events SET delivery_state='PENDING' WHERE id=?", listOf(id))
                fail("lab/legacy events must stay undeliverable")
            } catch (e: Exception) {
                assertTrue(e.message!!.contains("never delivered"))
            }
        }
    }

    @Test fun statusCountsOnlyTheRequestedIdentity() {
        f.add(employeeEvent("a1"), employeeEvent("a2", at = 2), employeeEvent("b1", BOB))
        claim(ALICE, limit = 1)
        val s = f.queue.status(ALICE)
        assertEquals(1, s.pending); assertEquals(1, s.inFlight)
        assertEquals(1, f.queue.status(BOB).pending)
        assertEquals(QueueStatus(), f.queue.status(SyncIdentity("nobody", "demo-geo-attendance", "emulator")))
    }

    @Test fun anotherEmployeesEventsStayQueuedAcrossAccountSwitching() {
        f.add(employeeEvent("a1"), employeeEvent("b1", BOB))
        claim(BOB)
        f.queue.applyResolutions("c1", mapOf("b1" to Resolution.Synced(now)))
        assertEquals("Alice's event waits for Alice", DeliveryState.PENDING, f.state("a1"))
        assertEquals(listOf("a1"), claim(ALICE, id = "later")!!.events.map { it.id })
    }

    // ------------------------------------------------------------ integrity

    @Test fun deliveryTransitionsNeverTouchImmutableEventData() {
        f.add(employeeEvent("e1"), employeeEvent("e2", at = 2), labEvent("lab"))
        val before = f.immutableSnapshot()
        claim()
        f.queue.applyResolutions("c1", mapOf("e1" to Resolution.RetryAt(now + 1, "X"), "e2" to Resolution.Synced(now)))
        claim(id = "c2", at = now + 5)
        f.queue.releaseClaim("c2")
        f.queue.blockWaiting(ALICE, "X"); f.queue.unblockAuth(ALICE)
        assertEquals(before, f.immutableSnapshot())
    }

    @Test fun terminalStatesCannotBeLeftAndUndeliveredEventsCannotBeDeleted() {
        f.add(employeeEvent("synced", at = 1), employeeEvent("rejected", at = 2), employeeEvent("pending", at = 3))
        claim(limit = 2)
        f.queue.applyResolutions("c1", mapOf("synced" to Resolution.Synced(now), "rejected" to Resolution.Rejected("BAD")))
        for (sql in listOf(
            "UPDATE events SET delivery_state='PENDING' WHERE id='synced'",
            "UPDATE events SET delivery_state='RETRY_WAIT' WHERE id='rejected'",
            "UPDATE events SET delivery_state='NOT_SYNCABLE' WHERE id='pending'",
            "UPDATE events SET delivery_state='WHATEVER' WHERE id='pending'",
        )) {
            try { f.db.execute(sql); fail("should be rejected: $sql") } catch (_: Exception) { }
        }
        for (id in listOf("rejected", "pending")) {
            try { f.db.execute("DELETE FROM events WHERE id=?", listOf(id)); fail("undelivered/rejected events are kept") } catch (_: Exception) { }
        }
        f.db.execute("DELETE FROM events WHERE id='synced'") // delivered events may be pruned later
    }

    @Test fun largeQueuesAreProcessedInBoundedBatches() {
        val n = 1_000
        f.db.inTransaction { repeat(n) { f.add(employeeEvent("e$it", at = it.toLong())) } }
        var claimedTotal = 0
        var batches = 0
        while (true) {
            val c = f.queue.claim(ALICE, 50, now, 60_000, "b$batches") ?: break
            assertTrue(c.events.size <= 50)
            claimedTotal += c.events.size
            f.queue.applyResolutions(c.claimId, c.events.associate { it.id to Resolution.Synced(now) })
            batches++
        }
        assertEquals(n, claimedTotal)
        assertEquals(20, batches)
        assertEquals(n, f.queue.status(ALICE).synced)
    }

    @Test fun retriesUseTheOriginalIdAndPayload() {
        f.add(employeeEvent("e1"))
        val first = claim()!!.events.single()
        f.queue.applyResolutions("c1", mapOf("e1" to Resolution.RetryAt(now, "NETWORK")))
        val second = claim(id = "c2", at = now + 1)!!.events.single()
        assertEquals(first.copy(attempt = 0), second.copy(attempt = 0))
        assertEquals(2, second.attempt)
    }

    @Test fun deliveryQueueIndexesExist() {
        val names = f.db.query("SELECT name FROM sqlite_master WHERE type='index'") { it.string(0)!! }
        assertTrue(names.containsAll(listOf("events_queue", "events_claims", "events_delivery", "events_owner")))
    }
}

class RetryPolicyTest {
    private val p = RetryPolicy(baseMs = 30_000, capMs = 6 * 3_600_000L, jitterRatio = 0.2)

    @Test fun backoffDoublesFromTheBaseAndIsCapped() {
        assertEquals(30_000, p.delayMs(1))
        assertEquals(60_000, p.delayMs(2))
        assertEquals(120_000, p.delayMs(3))
        assertEquals(240_000, p.delayMs(4))
        assertEquals(6 * 3_600_000L, p.delayMs(40))
        assertEquals(6 * 3_600_000L, p.delayMs(Int.MAX_VALUE))
    }

    @Test fun jitterIsBoundedAndNeverBelowHalfTheBase() {
        for (a in 1..12) {
            val lo = p.delayMs(a, 0.0)
            val hi = p.delayMs(a, 0.999999)
            assertTrue(lo <= p.delayMs(a, 0.5) && p.delayMs(a, 0.5) <= hi)
            assertTrue(lo >= 15_000)
            assertTrue(hi <= 6 * 3_600_000L)
        }
        assertEquals(24_000, p.delayMs(1, 0.0))
        assertTrue(p.delayMs(1, 0.999999) in 35_900..36_000)
    }

    @Test fun neverAnImmediateRetryLoop() {
        for (a in 0..50) assertTrue(p.delayMs(a, 0.0) >= 15_000)
    }
}

class SyncIdentityStoreTest {
    private val f = Fixture()

    @Test fun identityChangesBumpTheEpochAndRepeatsDoNot() {
        assertNull(f.identities.current())
        assertTrue(f.identities.set(ALICE)); assertEquals(1, f.identities.epoch())
        assertFalse(f.identities.set(ALICE)); assertEquals(1, f.identities.epoch())
        assertTrue(f.identities.set(BOB)); assertEquals(2, f.identities.epoch())
        assertTrue(f.identities.clear()); assertEquals(3, f.identities.epoch())
        assertFalse(f.identities.clear())
        assertNull(f.identities.current())
    }

    @Test fun clearingTheIdentityNeverTouchesEvents() {
        f.add(employeeEvent("e1"))
        f.identities.set(ALICE); f.identities.clear()
        assertEquals(DeliveryState.PENDING, f.state("e1"))
    }

    @Test fun noCredentialsAreStored() {
        f.identities.set(ALICE)
        val keys = f.db.query("SELECT k FROM kv") { it.string(0)!! }
        assertTrue(keys.none { it.contains("token", true) || it.contains("password", true) })
    }
}
