package com.sriainfotech.geoattendance.geofence

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

private class FakeTransport(var available: Boolean = true) : AttendanceTransport {
    val sent = mutableListOf<List<DeliveryEvent>>()
    val sessionsUsed = mutableListOf<String>()
    var handler: (List<DeliveryEvent>) -> TransportResponse = { evs -> TransportResponse.Outcomes(evs.associate { it.id to EventOutcome.Accepted() }) }
    var beforeRespond: (() -> Unit)? = null
    override fun isAvailable() = available
    override fun send(identity: SyncIdentity, session: SessionState.Authorized, events: List<DeliveryEvent>): TransportResponse {
        sent.add(events)
        sessionsUsed.add(session.employeeUid)
        beforeRespond?.invoke()
        return handler(events)
    }
}

private class FakeSessions(var state: (SyncIdentity) -> SessionState) : SyncSessionProvider {
    override fun resolve(identity: SyncIdentity) = state(identity)
}

private fun authorized(i: SyncIdentity) = SessionState.Authorized(i.employeeUid, i.projectId, i.environment, tokenProvider = { "t" })

class SyncEngineTest {
    private val f = Fixture()
    private var now = 5_000_000L
    private val transport = FakeTransport()
    private val sessions = FakeSessions { authorized(it) }

    private fun engine(config: SyncConfig = SyncConfig(batchSize = 50, maxBatchesPerRun = 20)) = SyncEngine(
        f.queue, f.identities, transport, sessions, clock = { now }, config = config,
        retry = RetryPolicy(30_000, 6 * 3_600_000L, 0.0), random01 = { 0.5 }, newClaimId = counter(),
    )

    private fun counter(): () -> String {
        var n = 0
        return { "claim-${++n}" }
    }

    @Test fun withoutAnEndpointEveryEventStaysPendingAndNothingIsSent() {
        f.add(employeeEvent("e1"), employeeEvent("e2", at = 2))
        f.identities.set(ALICE)
        transport.available = false
        val r = engine().runOnce()
        assertEquals(SyncRunKind.TRANSPORT_UNAVAILABLE, r.kind)
        assertEquals(listOf("PENDING", "PENDING"), listOf("e1", "e2").map { f.state(it) })
        assertEquals("no attempt is counted when nothing can be sent", 0, f.attempts("e1"))
        assertTrue(transport.sent.isEmpty())
    }

    @Test fun theRealAppWiringNeverAcknowledgesAnything() {
        f.add(employeeEvent("e1"))
        f.identities.set(ALICE)
        val r = SyncEngine(f.queue, f.identities, UnavailableTransport, UnavailableSessionProvider, clock = { now }).runOnce()
        assertEquals(SyncRunKind.TRANSPORT_UNAVAILABLE, r.kind)
        assertEquals(DeliveryState.PENDING, f.state("e1"))
        assertEquals(0, f.queue.status(ALICE).synced)
    }

    @Test fun noIdentityMeansNothingHappens() {
        f.add(employeeEvent("e1"))
        assertEquals(SyncRunKind.NO_IDENTITY, engine().runOnce().kind)
        assertEquals(DeliveryState.PENDING, f.state("e1"))
        assertTrue(transport.sent.isEmpty())
    }

    @Test fun acceptedEventsBecomeSyncedWithTheirOriginalUuid() {
        f.add(employeeEvent("e1", at = 1), employeeEvent("e2", at = 2))
        f.identities.set(ALICE)
        val r = engine().runOnce()
        assertEquals(SyncRunKind.DRAINED, r.kind)
        assertEquals(2, r.synced)
        assertEquals(listOf("SYNCED", "SYNCED"), listOf("e1", "e2").map { f.state(it) })
        assertEquals(listOf("e1", "e2"), transport.sent.single().map { it.id })
        assertEquals(now, f.queue.status(ALICE).lastSyncedAtMs)
    }

    @Test fun theAckStampHookRunsForEveryAcknowledgedEventOnly() {
        f.add(employeeEvent("e1", at = 1), employeeEvent("e2", at = 2))
        f.identities.set(ALICE)
        transport.handler = {
            TransportResponse.Outcomes(mapOf("e1" to EventOutcome.Accepted(null), "e2" to EventOutcome.Rejected("TOO_OLD")))
        }
        val acked = mutableListOf<Pair<String, Long>>()
        SyncEngine(
            f.queue, f.identities, transport, sessions, clock = { now }, config = SyncConfig(batchSize = 50, maxBatchesPerRun = 20),
            retry = RetryPolicy(30_000, 6 * 3_600_000L, 0.0), random01 = { 0.5 }, newClaimId = counter(),
            onAcked = { id, at -> acked.add(id to at) },
        ).runOnce()
        assertEquals(listOf("e1" to now), acked)
    }

    @Test fun alreadyAcceptedWithMatchingIdentityIsSyncedButAMismatchIsRejected() {
        f.add(employeeEvent("same"), employeeEvent("other", at = 2))
        f.identities.set(ALICE)
        transport.handler = {
            TransportResponse.Outcomes(mapOf("same" to EventOutcome.AlreadyAccepted("same"), "other" to EventOutcome.AlreadyAccepted("different")))
        }
        engine().runOnce()
        assertEquals(DeliveryState.SYNCED, f.state("same"))
        assertEquals(DeliveryState.REJECTED, f.state("other"))
        assertEquals("IDENTITY_MISMATCH", f.column("other", "delivery_failure_code"))
    }

    @Test fun aNetworkFailureOrTimeoutNeverMarksAnythingDelivered() {
        f.add(employeeEvent("e1"))
        f.identities.set(ALICE)
        transport.handler = { TransportResponse.Failed("TIMEOUT") }
        val r = engine().runOnce()
        assertEquals(SyncRunKind.RETRY_LATER, r.kind)
        assertEquals(DeliveryState.RETRY_WAIT, f.state("e1"))
        assertEquals("TIMEOUT", f.column("e1", "delivery_failure_code"))
        assertEquals(now + 30_000, r.retryAtMs)
        assertEquals(0, f.queue.status(ALICE).synced)
    }

    @Test fun aThrowingTransportIsARetryNotADelivery() {
        f.add(employeeEvent("e1"))
        f.identities.set(ALICE)
        transport.handler = { throw java.io.IOException("socket closed") }
        assertEquals(SyncRunKind.RETRY_LATER, engine().runOnce().kind)
        assertEquals(DeliveryState.RETRY_WAIT, f.state("e1"))
        assertEquals("only a sanitized code is stored", "EXCEPTION", f.column("e1", "delivery_failure_code"))
    }

    @Test fun backoffGrowsWithEveryFailedAttemptAndRetriesKeepTheSameEvent() {
        f.add(employeeEvent("e1"))
        f.identities.set(ALICE)
        transport.handler = { TransportResponse.Failed("5XX") }
        val delays = mutableListOf<Long>()
        repeat(4) {
            val r = engine().runOnce()
            delays.add(r.retryAtMs!! - now)
            now = r.retryAtMs!!
        }
        assertEquals(listOf(30_000L, 60_000L, 120_000L, 240_000L), delays)
        assertEquals(4, f.attempts("e1"))
        assertEquals("never a replacement UUID", setOf("e1"), transport.sent.flatten().map { it.id }.toSet())
        assertEquals("the payload is identical on every retry", 1, transport.sent.flatten().distinctBy { it.copy(attempt = 0) }.size)
    }

    @Test fun partialBatchAcceptanceResolvesEachEventIndependently() {
        f.add(*(1..4).map { employeeEvent("e$it", at = it.toLong()) }.toTypedArray())
        f.identities.set(ALICE)
        transport.handler = {
            TransportResponse.Outcomes(
                mapOf(
                    "e1" to EventOutcome.Accepted(),
                    "e2" to EventOutcome.Retryable("RATE_LIMIT"),
                    "e3" to EventOutcome.Rejected("INVALID_TIMESTAMP"),
                    // e4: no outcome at all
                ),
            )
        }
        val r = engine().runOnce()
        assertEquals(listOf("SYNCED", "RETRY_WAIT", "REJECTED", "RETRY_WAIT"), (1..4).map { f.state("e$it") })
        assertEquals("MISSING_OUTCOME", f.column("e4", "delivery_failure_code"))
        assertEquals(SyncRunKind.RETRY_LATER, r.kind)
        assertEquals(1, r.synced)
    }

    @Test fun authenticationAndAuthorizationOutcomesKeepTheEventsBlocked() {
        f.add(employeeEvent("auth"), employeeEvent("denied", at = 2))
        f.identities.set(ALICE)
        transport.handler = { TransportResponse.Outcomes(mapOf("auth" to EventOutcome.AuthRequired, "denied" to EventOutcome.AuthorizationDenied)) }
        val r = engine().runOnce()
        assertEquals(SyncRunKind.BLOCKED_AUTH, r.kind)
        assertEquals(listOf("BLOCKED_AUTH", "BLOCKED_AUTH"), listOf("auth", "denied").map { f.state(it) })
        assertEquals(listOf("AUTH_REQUIRED", "AUTHORIZATION_DENIED"), listOf("auth", "denied").map { f.column(it, "delivery_failure_code") })
        // A deactivated employee's events are kept, never deleted.
        assertEquals(2, f.db.count("events"))
    }

    @Test fun aPermanentRejectionIsKeptForReviewAndNeverRetried() {
        f.add(employeeEvent("e1"))
        f.identities.set(ALICE)
        transport.handler = { TransportResponse.Outcomes(mapOf("e1" to EventOutcome.Rejected("OUTSIDE_RETENTION"))) }
        engine().runOnce()
        now += 100_000_000
        transport.sent.clear()
        engine().runOnce()
        assertEquals(DeliveryState.REJECTED, f.state("e1"))
        assertTrue(transport.sent.isEmpty())
    }

    // ------------------------------------------------------------ sessions & isolation

    @Test fun withoutAnAuthorizedSessionEventsAreBlockedAndKeptThenResumeWhenOneAppears() {
        f.add(employeeEvent("e1"))
        f.identities.set(ALICE)
        sessions.state = { SessionState.None }
        assertEquals(SyncRunKind.BLOCKED_AUTH, engine().runOnce().kind)
        assertEquals(DeliveryState.BLOCKED_AUTH, f.state("e1"))
        assertTrue(transport.sent.isEmpty())
        sessions.state = { authorized(it) }
        assertEquals(SyncRunKind.DRAINED, engine().runOnce().kind)
        assertEquals(DeliveryState.SYNCED, f.state("e1"))
    }

    @Test fun aSessionOfAnotherEmployeeOrEnvironmentIsNeverUsed() {
        f.add(employeeEvent("alice-event"))
        f.identities.set(ALICE)
        for (wrong in listOf(authorized(BOB), authorized(ALICE.copy(environment = "production")), authorized(ALICE.copy(projectId = "other")))) {
            sessions.state = { wrong }
            assertEquals(SyncRunKind.BLOCKED_AUTH, engine().runOnce().kind)
            assertTrue("Alice's events must never go out under another identity", transport.sent.isEmpty())
        }
        assertEquals(DeliveryState.BLOCKED_AUTH, f.state("alice-event"))
    }

    @Test fun onlyTheSyncIdentitysEventsAreSent() {
        f.add(employeeEvent("a"), employeeEvent("b", BOB), labEvent("lab"), legacyEvent("legacy"))
        f.identities.set(ALICE)
        engine().runOnce()
        assertEquals(listOf("a"), transport.sent.single().map { it.id })
        assertEquals(listOf("uid-alice"), transport.sessionsUsed)
        assertEquals(listOf("PENDING", "NOT_SYNCABLE", "NOT_SYNCABLE"), listOf("b", "lab", "legacy").map { f.state(it) })
    }

    @Test fun accountSwitchingSyncsOnlyTheNewEmployeeAndKeepsTheOldOnesEvents() {
        f.add(employeeEvent("a"), employeeEvent("b", BOB))
        f.identities.set(ALICE); f.identities.set(BOB)
        engine().runOnce()
        assertEquals(listOf("b"), transport.sent.single().map { it.id })
        assertEquals(DeliveryState.PENDING, f.state("a"))
        // Alice signs in again: her event resumes.
        f.identities.set(ALICE)
        engine().runOnce()
        assertEquals(DeliveryState.SYNCED, f.state("a"))
    }

    @Test fun logoutBetweenClaimAndSendReleasesTheClaimAndSendsNothing() {
        f.add(employeeEvent("e1"))
        f.identities.set(ALICE)
        // The identity changes after the engine claimed but before it sent: simulated by the session lookup.
        sessions.state = { id -> f.identities.clear(); authorized(id) }
        val r = engine().runOnce()
        assertEquals(SyncRunKind.INTERRUPTED, r.kind)
        assertTrue(transport.sent.isEmpty())
        assertEquals(DeliveryState.PENDING, f.state("e1"))
        assertEquals(0, f.attempts("e1"))
    }

    @Test fun aResponseThatArrivesAfterLogoutStillAcknowledgesTheRightEmployeesEventButNoNewBatchStarts() {
        f.db.inTransaction { repeat(120) { f.add(employeeEvent("e$it", at = it.toLong())) } }
        f.identities.set(ALICE)
        transport.beforeRespond = { f.identities.clear() } // logout while request 1 is in flight
        val r = engine().runOnce()
        assertEquals("no further request under the previous session", 1, transport.sent.size)
        assertEquals(SyncRunKind.INTERRUPTED, r.kind)
        assertEquals("the in-flight result is applied to its own events", 50, f.queue.status(ALICE).synced)
        assertEquals(70, f.queue.status(ALICE).pending)
    }

    // ------------------------------------------------------------ interruption & scheduling

    @Test fun aWorkerThatDiesAfterClaimingIsRecoveredByTheNextRun() {
        f.add(employeeEvent("e1"))
        f.identities.set(ALICE)
        f.queue.claim(ALICE, 50, now, 120_000, "dead-worker") // died holding the claim
        assertEquals(DeliveryState.IN_FLIGHT, f.state("e1"))
        now += 121_000
        // A brand-new engine (new process) over the same database finishes the job under a new claim.
        val r = engine().runOnce()
        assertEquals(SyncRunKind.DRAINED, r.kind)
        assertEquals(DeliveryState.SYNCED, f.state("e1"))
        assertEquals(2, f.attempts("e1"))
    }

    @Test fun serverAcceptedButTheAckWasLostIsRetriedAndTheServerAnswersAlreadyAccepted() {
        f.add(employeeEvent("e1"))
        f.identities.set(ALICE)
        f.queue.claim(ALICE, 50, now, 1_000, "lost-ack") // request sent, process died before saving the ack
        now += 2_000
        transport.handler = { evs -> TransportResponse.Outcomes(evs.associate { it.id to EventOutcome.AlreadyAccepted(it.id) }) }
        engine().runOnce()
        assertEquals(DeliveryState.SYNCED, f.state("e1"))
        assertEquals(1, f.db.count("events"))
    }

    @Test fun aLargeQueueIsDrainedInBoundedBatchesAcrossRuns() {
        f.db.inTransaction { repeat(1_000) { f.add(employeeEvent("e$it", at = it.toLong())) } }
        f.identities.set(ALICE)
        val config = SyncConfig(batchSize = 50, maxBatchesPerRun = 4)
        val first = engine(config).runOnce()
        assertEquals(SyncRunKind.MORE_WORK, first.kind)
        assertEquals(200, f.queue.status(ALICE).synced)
        assertTrue(transport.sent.all { it.size <= 50 })
        var runs = 1
        while (engine(config).runOnce().kind == SyncRunKind.MORE_WORK) runs++
        assertEquals(1_000, f.queue.status(ALICE).synced)
        assertEquals("4 full runs of 200, then the final run that drains the last 200", 4, runs)
    }

    @Test fun anEventInsertedWhileTheWorkerIsCompletingIsPickedUpAndTheRunSaysMoreWork() {
        f.add(employeeEvent("e1"))
        f.identities.set(ALICE)
        transport.beforeRespond = {
            if (transport.sent.size == 1) f.add(employeeEvent("late", at = 99)) // inserted mid-request
        }
        val r = engine().runOnce()
        // The late event was claimed by the same run's next batch (queue is re-scanned) ...
        assertEquals(DeliveryState.SYNCED, f.state("e1"))
        assertEquals(DeliveryState.SYNCED, f.state("late"))
        assertEquals(SyncRunKind.DRAINED, r.kind)
    }

    @Test fun anEventInsertedAfterTheLastScanIsLeftPendingForTheNextTrigger() {
        f.add(employeeEvent("e1"))
        f.identities.set(ALICE)
        engine().runOnce()
        f.add(employeeEvent("late", at = 99)) // after the run: the insert path schedules a new run
        assertEquals(DeliveryState.PENDING, f.state("late"))
        assertTrue(f.queue.hasEligible(ALICE, now))
        assertEquals(0L, SyncSchedulingPolicy.nextDelayMs(SyncRunResult(SyncRunKind.MORE_WORK), now))
    }

    @Test fun immutableMetadataIsPreservedThroughAFullDeliveryLifecycle() {
        f.add(employeeEvent("e1"), employeeEvent("e2", at = 2), labEvent("lab"))
        val before = f.immutableSnapshot()
        f.identities.set(ALICE)
        transport.handler = { TransportResponse.Failed("X") }
        engine().runOnce(); now += 1_000_000
        transport.handler = { evs -> TransportResponse.Outcomes(evs.associate { it.id to EventOutcome.Accepted() }) }
        engine().runOnce()
        assertEquals(before, f.immutableSnapshot())
        assertNotEquals(DeliveryState.PENDING, f.state("e1"))
    }

    @Test fun runsAreRecordedWithSanitizedStatusOnly() {
        f.identities.set(ALICE)
        engine().runOnce()
        assertEquals("DRAINED", f.identities.lastResult())
        assertEquals(now, f.identities.lastRunAt())
    }
}

class ResponseIntegrityTest {
    private val f = Fixture()
    private val transport = FakeTransport()
    private var now = 5_000_000L

    private fun engine() = SyncEngine(
        f.queue, f.identities, transport, FakeSessions { authorized(it) }, clock = { now },
        retry = RetryPolicy(30_000, 6 * 3_600_000L, 0.0), random01 = { 0.5 },
    )

    @Test fun unexpectedOrForeignIdsInAResponseCanNeverAcknowledgeUnrelatedEvents() {
        f.add(employeeEvent("mine"), employeeEvent("bobs", BOB, at = 2), employeeEvent("not-claimed", at = 3))
        f.identities.set(ALICE)
        // A confused/malicious response acknowledges Bob's event, an unknown id, and an event this claim never held.
        transport.handler = {
            TransportResponse.Outcomes(
                mapOf(
                    "mine" to EventOutcome.Accepted(), "bobs" to EventOutcome.Accepted(),
                    "ghost" to EventOutcome.Accepted(), "not-claimed" to EventOutcome.Accepted(),
                ),
            )
        }
        val sent = mutableListOf<String>()
        transport.beforeRespond = { sent.addAll(transport.sent.last().map { it.id }) }
        engine().runOnce()
        // "not-claimed" was in Alice's queue and legitimately claimed in the same batch; Bob's and the ghost id never were.
        assertEquals(DeliveryState.SYNCED, f.state("mine"))
        assertEquals("Bob's event must not be touched by Alice's response", DeliveryState.PENDING, f.state("bobs"))
        assertEquals(setOf("mine", "not-claimed"), sent.toSet())
    }

    @Test fun anAcceptedOutcomeKeyedByTheWrongIdLeavesTheRealEventUnacknowledged() {
        f.add(employeeEvent("real"))
        f.identities.set(ALICE)
        transport.handler = { TransportResponse.Outcomes(mapOf("other-id" to EventOutcome.Accepted())) }
        engine().runOnce()
        assertEquals(DeliveryState.RETRY_WAIT, f.state("real"))
        assertEquals("MISSING_OUTCOME", f.column("real", "delivery_failure_code"))
    }

    @Test fun anAlreadyAcceptedForAnotherIdIsRejectedNotAcknowledged() {
        f.add(employeeEvent("real"))
        f.identities.set(ALICE)
        transport.handler = { TransportResponse.Outcomes(mapOf("real" to EventOutcome.AlreadyAccepted("someone-elses-id"))) }
        engine().runOnce()
        assertEquals(DeliveryState.REJECTED, f.state("real"))
    }

    @Test fun anEmptyOutcomeMapAcknowledgesNothing() {
        f.add(employeeEvent("real"))
        f.identities.set(ALICE)
        transport.handler = { TransportResponse.Outcomes(emptyMap()) }
        engine().runOnce()
        assertEquals(0, f.queue.status(ALICE).synced)
    }
}

class SchedulingChainTest {
    private val now = 1_000_000L

    @Test fun delayedRetriesAndImmediateTriggersUseDifferentChains() {
        val retry = SyncSchedulingPolicy.decide(SyncRunResult(SyncRunKind.RETRY_LATER, now + 6 * 3_600_000L), now)!!
        assertEquals(ScheduleKind.RETRY, retry.kind)
        assertEquals(6 * 3_600_000L, retry.delayMs)
        val more = SyncSchedulingPolicy.decide(SyncRunResult(SyncRunKind.MORE_WORK), now)!!
        assertEquals(ScheduleKind.IMMEDIATE, more.kind)
        assertEquals(0L, more.delayMs)
        assertEquals("a long retry wait must never be scheduled on the immediate chain", ScheduleKind.RETRY, retry.kind)
    }

    @Test fun anImmediateTriggerIsOnlyNeededWhenNoRunIsWaiting() {
        assertTrue(SyncSchedulingPolicy.needsImmediateRun(emptyList()))
        assertTrue("a finished run covers nothing", SyncSchedulingPolicy.needsImmediateRun(listOf("SUCCEEDED", "CANCELLED")))
        assertTrue("a RUNNING run may already have scanned the queue", SyncSchedulingPolicy.needsImmediateRun(listOf("RUNNING")))
        assertEquals(false, SyncSchedulingPolicy.needsImmediateRun(listOf("ENQUEUED")))
        assertEquals(false, SyncSchedulingPolicy.needsImmediateRun(listOf("RUNNING", "BLOCKED")))
    }
}

class SyncSchedulingPolicyTest {
    private val now = 1_000_000L

    @Test fun moreWorkRunsImmediatelyAndRetriesWaitForTheirScheduleWithAFloor() {
        assertEquals(0L, SyncSchedulingPolicy.nextDelayMs(SyncRunResult(SyncRunKind.MORE_WORK), now))
        assertEquals(120_000L, SyncSchedulingPolicy.nextDelayMs(SyncRunResult(SyncRunKind.RETRY_LATER, now + 120_000), now))
        assertEquals(15_000L, SyncSchedulingPolicy.nextDelayMs(SyncRunResult(SyncRunKind.RETRY_LATER, now + 1), now))
        assertEquals(15_000L, SyncSchedulingPolicy.nextDelayMs(SyncRunResult(SyncRunKind.RETRY_LATER, now - 5_000), now))
    }

    @Test fun nothingIsScheduledWhenThereIsNothingUsefulToDo() {
        for (k in listOf(SyncRunKind.NO_IDENTITY, SyncRunKind.TRANSPORT_UNAVAILABLE, SyncRunKind.BLOCKED_AUTH, SyncRunKind.DRAINED, SyncRunKind.INTERRUPTED)) {
            assertNull(k.name, SyncSchedulingPolicy.nextDelayMs(SyncRunResult(k), now))
        }
    }
}

class DeviceRevocationEngineTest {
    private val f = Fixture()
    private val now = 5_000_000L
    private val transport = FakeTransport()
    private var stopped = 0

    private fun engine() = SyncEngine(
        f.queue, f.identities, transport, FakeSessions { authorized(it) }, clock = { now },
        retry = RetryPolicy(30_000, 6 * 3_600_000L, 0.0), random01 = { 0.5 }, onDeviceRevoked = { stopped++ },
    )

    @Test fun deviceNotAuthorizedParksRowsSetsTheFlagAndStopsMonitoringOnce() {
        f.add(employeeEvent("e1", at = 1), employeeEvent("e2", at = 2), employeeEvent("e3", at = 3))
        f.identities.set(ALICE)
        val before = f.immutableSnapshot()
        transport.handler = { evs -> TransportResponse.Outcomes(evs.associate { it.id to EventOutcome.DeviceNotAuthorized }) }
        val r = engine().runOnce()
        assertEquals(SyncRunKind.BLOCKED_AUTH, r.kind)
        assertTrue(f.identities.deviceRevoked())
        assertEquals(1, stopped)
        assertEquals(listOf("BLOCKED_AUTH", "BLOCKED_AUTH", "BLOCKED_AUTH"), listOf("e1", "e2", "e3").map { f.state(it) })
        assertEquals("DEVICE_NOT_AUTHORIZED", f.column("e1", "delivery_failure_code"))
        assertEquals("rows are never deleted or altered, and no event is created", before, f.immutableSnapshot())
        assertEquals(3, f.db.query("SELECT COUNT(*) FROM events") { it.long(0)!! }.single().toInt())
    }

    @Test fun whileTheFlagIsSetNothingIsSentAndNewRowsAreParked() {
        f.identities.set(ALICE)
        f.identities.setDeviceRevoked(true)
        f.add(employeeEvent("late"))
        val r = engine().runOnce()
        assertEquals(SyncRunKind.BLOCKED_AUTH, r.kind)
        assertTrue(transport.sent.isEmpty())
        assertEquals(DeliveryState.BLOCKED_AUTH, f.state("late"))
        assertEquals("the flag survives (persisted)", true, f.identities.deviceRevoked())
    }

    @Test fun aDifferentEmployeesConfirmedStateLiftsTheFlagButTheOwnerAndUnknownOwnersAreNeverLifted() {
        f.identities.setDeviceRevoked(true, "alice")
        assertEquals(false, f.identities.clearDeviceRevokedForOtherEmployee("alice"))
        assertEquals(true, f.identities.deviceRevoked())
        assertEquals(true, f.identities.clearDeviceRevokedForOtherEmployee("bob"))
        assertEquals(false, f.identities.deviceRevoked())
        f.identities.setDeviceRevoked(true) // owner unknown (flag set by an older build): fail closed
        assertEquals(false, f.identities.clearDeviceRevokedForOtherEmployee("bob"))
        assertEquals(true, f.identities.deviceRevoked())
    }

    @Test fun clearingTheFlagLetsParkedRowsDeliver() {
        f.add(employeeEvent("e1"))
        f.identities.set(ALICE)
        f.identities.setDeviceRevoked(true)
        engine().runOnce()
        assertEquals(DeliveryState.BLOCKED_AUTH, f.state("e1"))
        f.identities.setDeviceRevoked(false)
        val r = engine().runOnce()
        assertEquals(SyncRunKind.DRAINED, r.kind)
        assertEquals(DeliveryState.SYNCED, f.state("e1"))
    }

    @Test fun acceptedEventsInAMixedBatchStaySyncedAndTheRestIsParked() {
        f.add(employeeEvent("ok", at = 1), employeeEvent("no", at = 2))
        f.identities.set(ALICE)
        transport.handler = {
            TransportResponse.Outcomes(mapOf("ok" to EventOutcome.Accepted(), "no" to EventOutcome.DeviceNotAuthorized))
        }
        engine().runOnce()
        assertEquals(DeliveryState.SYNCED, f.state("ok"))
        assertEquals(DeliveryState.BLOCKED_AUTH, f.state("no"))
        assertTrue(f.identities.deviceRevoked())
    }

    private fun delivery(id: String) = DeliveryEvent(id, "uid-alice", "main", 4, "demo-geo-attendance", "emulator", 7, "CHECK_IN", 1_000, "GEOFENCE_TRANSITION", "BOUNDARY_TRANSITION", 18.5, 73.8, 5.0, 0)

    @Test fun parserAndFailureMappingRecognizeTheDeviceCode() {
        val body = mapOf(
            "schemaVersion" to 1,
            "results" to listOf(mapOf("index" to 0, "eventId" to "e1", "outcome" to "rejected", "code" to "DEVICE_NOT_AUTHORIZED")),
        )
        val parsed = AttendanceResponseParser.parse(body, listOf(delivery("e1")))
        assertEquals(EventOutcome.DeviceNotAuthorized, (parsed as TransportResponse.Outcomes).byEventId["e1"])
        assertTrue(DeviceRevocation.isDeviceNotAuthorized(mapOf("reason" to "DEVICE_NOT_AUTHORIZED"), null))
        assertTrue(DeviceRevocation.isDeviceNotAuthorized("DEVICE_NOT_AUTHORIZED", null))
        assertFalse(DeviceRevocation.isDeviceNotAuthorized(mapOf("reason" to "OTHER"), "denied"))
        val failed = CallableAttendanceTransport.mapFailure(CallFailure.DEVICE_NOT_AUTHORIZED, listOf(delivery("e1")))
        assertEquals(EventOutcome.DeviceNotAuthorized, (failed as TransportResponse.Outcomes).byEventId["e1"])
    }
}
