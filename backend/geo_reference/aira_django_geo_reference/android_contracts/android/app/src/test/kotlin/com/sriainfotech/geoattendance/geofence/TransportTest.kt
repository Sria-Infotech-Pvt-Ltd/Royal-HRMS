package com.sriainfotech.geoattendance.geofence

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test

private fun ev(
    id: String, at: Long = 1_796_094_239_483L, lat: Double? = 18.5204, lng: Double? = 73.8567, acc: Double? = 7.5,
    who: SyncIdentity = ALICE,
) = DeliveryEvent(id, who.employeeUid, "main", 4, who.projectId, who.environment, 7, "CHECK_IN", at, "INITIAL_LOCATION_CHECK",
    "INITIAL_PRESENCE", lat, lng, acc, 1)

private fun uuid(n: Int) = "00000000-0000-4000-8000-%012d".format(n)

class RequestSerializationTest {
    @Test fun serializesExactlyTheServerContractAndNothingElse() {
        val m = AttendanceRequestBuilder.serialize(ev(uuid(1)))!!
        assertEquals(
            setOf("id", "employeeUid", "projectId", "environment", "officeId", "officeConfigVersion", "registrationGeneration", "type",
                "detectedAtMs", "source", "classification", "monitoringMode", "latitude", "longitude", "accuracyMeters", "attempt"),
            m.keys,
        )
        val allowed = setOf("id", "employeeUid", "projectId", "environment", "officeId", "officeConfigVersion", "registrationGeneration",
            "type", "detectedAtMs", "source", "classification", "monitoringMode", "latitude", "longitude", "accuracyMeters", "attempt")
        assertTrue("only keys the server accepts", allowed.containsAll(m.keys))
        assertEquals("EMPLOYEE", m["monitoringMode"])
        assertEquals(uuid(1), m["id"]); assertEquals("uid-alice", m["employeeUid"]); assertEquals(4, m["officeConfigVersion"])
        assertEquals(7, m["registrationGeneration"]); assertEquals("INITIAL_PRESENCE", m["classification"])
    }

    @Test fun theDetectionTimestampSurvivesTheSdkEncodingExactly() {
        for (at in listOf(1_796_094_239_483L, 1_735_689_600_001L, 9_007_199_254_740_991L)) {
            val m = AttendanceRequestBuilder.serialize(ev(uuid(1), at = at))!!
            assertTrue("a Long would be wrapped as Int64Value by the SDK", m["detectedAtMs"] is Double)
            // The SDK's own serializer, then the wire JSON, then a JS-like parse back to an integer.
            val serializer = Class.forName("com.google.firebase.functions.Serializer").getConstructor().newInstance()
            val encoded = serializer.javaClass.getMethod("encode", Any::class.java).invoke(serializer, m) as JSONObject
            val back = JSONObject(encoded.toString()).getDouble("detectedAtMs")
            assertEquals(at, back.toLong())
            assertEquals(at.toDouble(), back, 0.0)
        }
    }

    @Test fun coordinatesAndAccuracyAreSentUnchangedOrOmittedNeverInvented() {
        val full = AttendanceRequestBuilder.serialize(ev(uuid(1), lat = 18.520430123456, lng = 73.856744, acc = 3.25))!!
        assertEquals(18.520430123456, full["latitude"]); assertEquals(73.856744, full["longitude"]); assertEquals(3.25, full["accuracyMeters"])
        val none = AttendanceRequestBuilder.serialize(ev(uuid(1), lat = null, lng = null, acc = null))!!
        assertFalse(none.containsKey("latitude")); assertFalse(none.containsKey("longitude")); assertFalse(none.containsKey("accuracyMeters"))
        val onlyAcc = AttendanceRequestBuilder.serialize(ev(uuid(1), lat = null, lng = null, acc = 4.0))!!
        assertEquals(4.0, onlyAcc["accuracyMeters"])
    }

    @Test fun unserializableEventsAreExcludedExplicitlyWithoutAffectingOthers() {
        val good = ev(uuid(1)); val nan = ev(uuid(2), lat = Double.NaN, lng = 1.0); val half = ev(uuid(3), lat = 1.0, lng = null)
        val bad = ev(uuid(4), at = 0)
        val b = AttendanceRequestBuilder.build(listOf(nan, good, half, bad))
        assertEquals(listOf(good), b.included)
        assertEquals(setOf(uuid(2), uuid(3), uuid(4)), b.excluded.keys)
        assertTrue(b.excluded.values.all { it == EventOutcome.Rejected("NOT_SERIALIZABLE") })
        assertEquals(1, (b.payload["events"] as List<*>).size)
    }

    @Test fun theBatchIsBoundedBy50EventsAndByRequestSize() {
        val many = (1..80).map { ev(uuid(it)) }
        val b = AttendanceRequestBuilder.build(many)
        assertEquals(50, b.included.size)
        assertEquals(30, b.excluded.size)
        assertTrue(b.excluded.values.all { it == EventOutcome.Retryable("BATCH_FULL") })
        val json = JSONObject(b.payload).toString()
        assertTrue(json.length < 128 * 1024)
        assertEquals("the original ids are kept for the next claim", many.take(50).map { it.id }, b.included.map { it.id })
    }

    @Test fun anOversizedIdFieldCannotPushTheRequestOverTheServerLimit() {
        val huge = (1..20).map { ev(uuid(it)).copy(employeeUid = "u".repeat(10_000)) }
        val b = AttendanceRequestBuilder.build(huge)
        assertTrue(JSONObject(b.payload).toString().toByteArray(Charsets.UTF_8).size <= AttendanceRequestBuilder.MAX_REQUEST_BYTES)
        assertTrue(b.excluded.values.all { it == EventOutcome.Retryable("REQUEST_FULL") })
        assertTrue(b.included.size < 20)
    }

    @Test fun theSizeBudgetCountsUtf8BytesNotCharacters() {
        // 3-byte characters: 40 000 chars of '€' are 120 000 bytes in ONE event field.
        val wide = (1..3).map { ev(uuid(it)).copy(employeeUid = "€".repeat(30_000)) }
        val b = AttendanceRequestBuilder.build(wide)
        val bytes = JSONObject(b.payload).toString().toByteArray(Charsets.UTF_8).size
        assertTrue("serialized UTF-8 size $bytes", bytes <= AttendanceRequestBuilder.MAX_REQUEST_BYTES)
        assertTrue("characters alone would have undercounted", b.included.size < 3)
        assertTrue(b.excluded.values.all { it == EventOutcome.Retryable("REQUEST_FULL") })
    }

    @Test fun retriesReuseTheOriginalUuidAndContent() {
        val e = ev(uuid(9))
        val first = AttendanceRequestBuilder.serialize(e)!!
        val second = AttendanceRequestBuilder.serialize(e.copy(attempt = 5))!!
        assertEquals(first - "attempt", second - "attempt")
    }
}

class ResponseValidationTest {
    private val a = ev(uuid(1)); private val b = ev(uuid(2)); private val c = ev(uuid(3))
    private val sent = listOf(a, b, c)
    private fun res(index: Int, id: String?, outcome: String, code: String = "X", ack: Number? = null) =
        buildMap<String, Any?> { put("index", index); put("eventId", id); put("outcome", outcome); put("code", code); if (ack != null) put("ackedAtMs", ack) }
    private fun resp(vararg r: Map<String, Any?>, version: Any? = 1) = mapOf("schemaVersion" to version, "results" to r.toList())
    private fun parse(data: Any?) = AttendanceResponseParser.parse(data, sent)
    private fun outcomes(data: Any?) = (parse(data) as TransportResponse.Outcomes).byEventId

    @Test fun matchingAcknowledgementsMapToTheirOwnEvents() {
        val o = outcomes(resp(res(0, a.id, "accepted", ack = 111L), res(1, b.id, "alreadyAccepted", ack = 222), res(2, c.id, "rejected", "TOO_OLD")))
        assertEquals(EventOutcome.Accepted(111L), o[a.id])
        assertEquals(EventOutcome.AlreadyAccepted(b.id, 222L), o[b.id])
        assertEquals(EventOutcome.Rejected("TOO_OLD"), o[c.id])
    }

    @Test fun anEntryThatNamesAnotherEventAtTheIndexIsNeverAnAcknowledgement() {
        val o = outcomes(resp(res(0, b.id, "accepted", ack = 1L), res(1, a.id, "accepted", ack = 1L)))
        assertTrue("array position alone never acknowledges", o.isEmpty())
    }

    @Test fun duplicateEntriesMakeTheEventAmbiguousSoItIsNotAcknowledged() {
        val o = outcomes(resp(res(0, a.id, "accepted", ack = 1L), res(0, a.id, "accepted", ack = 2L), res(1, b.id, "accepted", ack = 3L)))
        assertNull(o[a.id]); assertEquals(EventOutcome.Accepted(3L), o[b.id])
    }

    @Test fun unknownIdsIndexesAndMissingResultsLeaveEventsWithoutOutcome() {
        val o = outcomes(resp(res(0, a.id, "accepted", ack = 1L), res(7, "ffffffff-ffff-4fff-8fff-ffffffffffff", "accepted", ack = 1L), res(-1, null, "accepted", ack = 1L)))
        assertEquals(setOf(a.id), o.keys)
    }

    @Test fun acceptedWithoutAServerTimeIsNotValidAndNeverSynced() {
        val o = outcomes(resp(res(0, a.id, "accepted"), res(1, b.id, "alreadyAccepted", ack = 0), res(2, c.id, "accepted", ack = -5)))
        assertEquals(EventOutcome.Retryable("MALFORMED_ACK"), o[a.id]); assertEquals(EventOutcome.Retryable("MALFORMED_ACK"), o[b.id])
        assertEquals(EventOutcome.Retryable("MALFORMED_ACK"), o[c.id])
    }

    @Test fun unknownOutcomesAreIgnoredAndCodesAreSanitized() {
        val o = outcomes(resp(res(0, a.id, "celebrate"), res(1, b.id, "retryable", "bad code with spaces & data"), res(2, c.id, "rejected", "lowercase")))
        assertNull(o[a.id])
        assertEquals(EventOutcome.Retryable("UNSPECIFIED"), o[b.id])
        assertEquals(EventOutcome.Rejected("UNSPECIFIED"), o[c.id])
    }

    @Test fun unsupportedOrMalformedResponsesAreRequestLevelFailuresNotAcknowledgements() {
        assertEquals(TransportResponse.Failed("UNSUPPORTED_RESPONSE_VERSION"), parse(resp(res(0, a.id, "accepted", ack = 1L), version = 2)))
        assertEquals(TransportResponse.Failed("UNSUPPORTED_RESPONSE_VERSION"), parse(mapOf("results" to emptyList<Any>())))
        assertEquals(TransportResponse.Failed("PROTOCOL_ERROR"), parse(mapOf("schemaVersion" to 1)))
        assertEquals(TransportResponse.Failed("PROTOCOL_ERROR"), parse("nope"))
        assertEquals(TransportResponse.Failed("PROTOCOL_ERROR"), parse(null))
    }

    @Test fun sessionMismatchRejectionsAreNotTerminalVerdictsOnTheEvent() {
        val o = outcomes(resp(res(0, a.id, "rejected", "EMPLOYEE_MISMATCH"), res(1, b.id, "rejected", "ENVIRONMENT_MISMATCH"), res(2, c.id, "authRequired")))
        assertEquals(EventOutcome.AuthorizationDenied, o[a.id]); assertEquals(EventOutcome.AuthorizationDenied, o[b.id])
        assertEquals(EventOutcome.AuthRequired, o[c.id])
    }

    @Test fun noMalformedResponseCanEverCreateATerminalOrSyncedOutcome() {
        // Fuzz: random garbage around valid-looking entries. Only a WELL-FORMED entry naming the event's own uuid may
        // produce an outcome; malformed material must produce none (the engine retries) and never Rejected/Accepted.
        val rnd = java.util.Random(7)
        val junk = listOf<Any?>(null, "x", -1, 0, 99, 1.5, true, emptyList<Any>(), emptyMap<String, Any>(), a.id.reversed(), b.id)
        repeat(500) {
            fun pick() = junk[rnd.nextInt(junk.size)]
            val entry = mapOf("index" to pick(), "eventId" to pick(), "outcome" to pick(), "code" to pick(), "ackedAtMs" to pick())
            val data = mapOf("schemaVersion" to 1, "results" to listOf(entry, pick(), entry))
            val r = parse(data)
            if (r is TransportResponse.Outcomes) {
                for ((id, o) in r.byEventId) {
                    assertTrue("unexpected outcome $o for ${id.take(8)} from $entry", o is EventOutcome.Retryable || o == EventOutcome.AuthRequired || o == EventOutcome.AuthorizationDenied || (o is EventOutcome.Rejected && entry["outcome"] == "rejected" && entry["eventId"] == id))
                    if (o is EventOutcome.Accepted) fail("accepted from junk $entry")
                    if (o is EventOutcome.AlreadyAccepted) fail("alreadyAccepted from junk $entry")
                }
            }
        }
    }

    @Test fun theNewEligibilityCodesAreCarriedThroughAsRetryableOrRejectedOutcomes() {
        val o = outcomes(resp(
            res(0, a.id, "rejected", "EMPLOYEE_INELIGIBLE_AT_DETECTION"),
            res(1, b.id, "retryable", "ELIGIBILITY_HISTORY_UNAVAILABLE"),
            res(2, c.id, "retryable", "ELIGIBILITY_HISTORY_INCONSISTENT"),
        ))
        assertEquals(EventOutcome.Rejected("EMPLOYEE_INELIGIBLE_AT_DETECTION"), o[a.id])
        assertEquals(EventOutcome.Retryable("ELIGIBILITY_HISTORY_UNAVAILABLE"), o[b.id])
        assertEquals(EventOutcome.Retryable("ELIGIBILITY_HISTORY_INCONSISTENT"), o[c.id])
    }

    @Test fun flaggedAcceptanceIsStillAnAcceptance() {
        val o = outcomes(resp(res(0, a.id, "accepted", "ACCEPTED_FLAGGED", ack = 5L)))
        assertEquals(EventOutcome.Accepted(5L), o[a.id])
    }
}

class RecordingGateway(var result: CallResult = CallResult.Ok(null)) : FunctionsGateway {
    val calls = mutableListOf<Triple<NativeFirebaseConfig, String, Map<String, Any?>>>()
    var onCall: () -> Unit = {}
    /** A fake server: answers from the ACTUAL request (index + id per sent event), like the real endpoint. */
    var responder: ((Map<String, Any?>) -> CallResult)? = null
    override fun callIngest(config: NativeFirebaseConfig, expectedUid: String, payload: Map<String, Any?>): CallResult {
        calls += Triple(config, expectedUid, payload); onCall(); return responder?.invoke(payload) ?: result
    }
}

class TransportBehaviourTest {
    private val f = Fixture()
    private val configs = NativeFirebaseConfigStore(f.db)
    private val gateway = RecordingGateway()
    private fun transport(debuggable: Boolean = true, prod: Boolean = false) = CallableAttendanceTransport(gateway, configs, debuggable, prod)
    private fun session(who: SyncIdentity = ALICE) = SessionState.Authorized(who.employeeUid, who.projectId, who.environment, { "t" })
    private val e1 = ev(uuid(1))
    private fun okResponse(vararg e: DeliveryEvent) = CallResult.Ok(mapOf("schemaVersion" to 1, "results" to e.mapIndexed { i, x ->
        mapOf("index" to i, "eventId" to x.id, "outcome" to "accepted", "code" to "ACCEPTED", "ackedAtMs" to 99L)
    }))

    @Test fun noConfigMeansUnavailableAndNothingIsSent() {
        assertFalse(transport().isAvailable())
        assertEquals(TransportResponse.Unavailable, transport().send(ALICE, session(), listOf(e1)))
        assertTrue(gateway.calls.isEmpty())
    }

    @Test fun emulatorConfigIsAvailableOnlyInDebuggableBuilds() {
        configs.save(EMU)
        assertTrue(transport(debuggable = true).isAvailable())
        assertFalse("a release build never uses emulator config", transport(debuggable = false).isAvailable())
        assertEquals(TransportResponse.Unavailable, transport(debuggable = false).send(ALICE, session(), listOf(e1)))
        assertTrue(gateway.calls.isEmpty())
    }

    @Test fun productionIsDisabledUnlessExplicitlyActivated() {
        assertFalse("the shipped default", TransportActivation.PRODUCTION_UPLOADS_ENABLED)
        configs.save(PROD)
        val prodId = SyncIdentity("uid-alice", PROD.projectId, "production")
        assertFalse(transport(debuggable = false).isAvailable())
        assertEquals(TransportResponse.Unavailable, transport(debuggable = false).send(prodId, session(prodId), listOf(ev(uuid(1), who = prodId))))
        assertTrue("no live call without activation", gateway.calls.isEmpty())
        assertTrue("only a deliberate gate turns it on", transport(debuggable = false, prod = true).isAvailable())
    }

    @Test fun theCallUsesTheConfiguredAppEndpointAndTheOriginalPayload() {
        configs.save(EMU); gateway.result = okResponse(e1)
        val r = transport().send(ALICE, session(), listOf(e1)) as TransportResponse.Outcomes
        assertEquals(EventOutcome.Accepted(99L), r.byEventId[e1.id])
        val (config, uid, payload) = gateway.calls.single()
        assertEquals("emulator", config.appName); assertEquals(15001, config.functionsPort); assertEquals("127.0.0.1", config.emulatorHost)
        assertEquals("asia-south1", NativeFirebaseConfig.FUNCTIONS_REGION)
        assertEquals("uid-alice", uid)
        assertEquals(1, payload["schemaVersion"])
        assertEquals(e1.id, ((payload["events"] as List<*>).single() as Map<*, *>)["id"])
    }

    @Test fun projectEnvironmentOrOwnerMismatchesFailClosedWithoutACall() {
        configs.save(EMU)
        assertEquals(TransportResponse.Failed("CONFIG_MISMATCH"), transport().send(ALICE.copy(projectId = "demo-other"), session(ALICE.copy(projectId = "demo-other")), listOf(e1)))
        assertEquals(TransportResponse.Failed("CONFIG_MISMATCH"), transport().send(ALICE, session(BOB), listOf(e1)))
        assertEquals(TransportResponse.Failed("FOREIGN_EVENT"), transport().send(ALICE, session(), listOf(e1, ev(uuid(2), who = BOB))))
        assertTrue(gateway.calls.isEmpty())
    }

    @Test fun anEventMetadataValueCanNeverSelectTheEndpoint() {
        configs.save(EMU); gateway.result = okResponse(e1)
        val tricky = e1.copy(projectId = "geo-attendance-cfff0", environment = "production")
        assertEquals(TransportResponse.Failed("FOREIGN_EVENT"), transport().send(ALICE, session(), listOf(tricky)))
        assertTrue(gateway.calls.isEmpty())
    }

    @Test fun serializationExclusionsAreAppliedToTheirOwnEventsOnly() {
        configs.save(EMU)
        val bad = ev(uuid(2), lat = Double.NaN, lng = 1.0)
        gateway.result = okResponse(e1)
        val r = transport().send(ALICE, session(), listOf(bad, e1)) as TransportResponse.Outcomes
        assertEquals(EventOutcome.Rejected("NOT_SERIALIZABLE"), r.byEventId[bad.id]); assertEquals(EventOutcome.Accepted(99L), r.byEventId[e1.id])
        assertEquals(1, ((gateway.calls.single().third["events"]) as List<*>).size)
    }

    @Test fun requestLevelFailuresMapToQueueSemantics() {
        val sent = listOf(e1)
        fun m(f: CallFailure) = CallableAttendanceTransport.mapFailure(f, sent)
        assertEquals(TransportResponse.Outcomes(mapOf(e1.id to EventOutcome.AuthRequired)), m(CallFailure.UNAUTHENTICATED))
        assertEquals(TransportResponse.Outcomes(mapOf(e1.id to EventOutcome.AuthorizationDenied)), m(CallFailure.PERMISSION_DENIED))
        assertEquals(TransportResponse.Failed("RATE_LIMITED", 5 * 60 * 1000L), m(CallFailure.RESOURCE_EXHAUSTED))
        for (f in listOf(CallFailure.UNAVAILABLE, CallFailure.NETWORK, CallFailure.DEADLINE_EXCEEDED, CallFailure.INTERNAL, CallFailure.CANCELLED, CallFailure.OTHER, CallFailure.SESSION_CHANGED, CallFailure.INVALID_ARGUMENT, CallFailure.OUT_OF_RANGE)) {
            assertTrue("$f must be retryable and never an acknowledgement", m(f) is TransportResponse.Failed)
        }
    }

    @Test fun aTimeoutIsNeverProofThatTheServerDidNotAccept() {
        configs.save(EMU); gateway.result = CallResult.Failed(CallFailure.DEADLINE_EXCEEDED)
        assertEquals(TransportResponse.Failed("TIMEOUT"), transport().send(ALICE, session(), listOf(e1)))
    }

    @Test fun theDebugLostAckSeamDropsTheAnswerOnlyInDebuggableBuilds() {
        configs.save(EMU); gateway.result = okResponse(e1)
        DebugFaults.dropNextAcks = 1
        try {
            assertEquals(TransportResponse.Failed("ACK_LOST_SIMULATED"), transport().send(ALICE, session(), listOf(e1)))
            assertEquals("the call WAS made (server committed)", 1, gateway.calls.size)
            assertTrue(transport().send(ALICE, session(), listOf(e1)) is TransportResponse.Outcomes)
            DebugFaults.dropNextAcks = 1
            configs.clear(); configs.save(PROD.copy())
        } finally { DebugFaults.reset() }
    }
}

class EngineWithRealTransportTest {
    private val f = Fixture()
    private var now = 9_000_000L
    private val configs = NativeFirebaseConfigStore(f.db)
    private val gateway = RecordingGateway()
    private var current = true
    private val sessions = object : SyncSessionProvider {
        override fun resolve(identity: SyncIdentity): SessionState = SessionState.Authorized(
            identity.employeeUid, identity.projectId, identity.environment, { "t" }, isCurrent = { current },
        )
    }
    private fun engine() = SyncEngine(f.queue, f.identities, CallableAttendanceTransport(gateway, configs, true), sessions, clock = { now })
    private fun sentIds(p: Map<String, Any?>) = (p["events"] as List<*>).map { (it as Map<*, *>)["id"] as String }
    /** The fake server answers every sent event with [outcome] (a per-id override map is allowed). */
    private fun answer(outcome: String = "accepted", code: String = "ACCEPTED", per: Map<String, Pair<String, String>> = emptyMap()) {
        gateway.responder = { p ->
            CallResult.Ok(mapOf("schemaVersion" to 1, "results" to sentIds(p).mapIndexed { i, id ->
                val (o, c) = per[id] ?: (outcome to code)
                buildMap<String, Any?> {
                    put("index", i); put("eventId", id); put("outcome", o); put("code", c)
                    if (o == "accepted" || o == "alreadyAccepted") put("ackedAtMs", 4242L)
                }
            }))
        }
    }

    init { configs.save(EMU); f.identities.set(ALICE); f.add(employeeEvent("00000000-0000-4000-8000-000000000001"), employeeEvent("00000000-0000-4000-8000-000000000002", at = 2)) }

    private val ids = listOf("00000000-0000-4000-8000-000000000001", "00000000-0000-4000-8000-000000000002")

    @Test fun validAcknowledgementsMarkEventsSyncedWithTheServerTime() {
        answer()
        val r = engine().runOnce()
        assertEquals(SyncRunKind.DRAINED, r.kind)
        ids.forEach { assertEquals(DeliveryState.SYNCED, f.state(it)); assertEquals("4242", f.column(it, "delivered_at")) }
        assertEquals(2, r.synced)
    }

    @Test fun partialBatchAcceptanceOnlySyncsAcknowledgedEvents() {
        answer(per = mapOf(ids[1] to ("retryable" to "BACKEND_UNAVAILABLE")))
        val r = engine().runOnce()
        assertEquals(SyncRunKind.RETRY_LATER, r.kind)
        assertEquals(DeliveryState.SYNCED, f.state(ids[0])); assertEquals(DeliveryState.RETRY_WAIT, f.state(ids[1]))
    }

    @Test fun lostAcknowledgementRecoversThroughAlreadyAcceptedWithTheOriginalServerTime() {
        DebugFaults.dropNextAcks = 1
        try {
            answer()
            assertEquals(SyncRunKind.RETRY_LATER, engine().runOnce().kind)
            ids.forEach { assertEquals(DeliveryState.RETRY_WAIT, f.state(it)) }
            now += 6 * 60 * 60 * 1000L
            answer("alreadyAccepted", "ALREADY_ACCEPTED")
            val sentBefore = gateway.calls.size
            assertEquals(SyncRunKind.DRAINED, engine().runOnce().kind)
            ids.forEach { assertEquals(DeliveryState.SYNCED, f.state(it)); assertEquals("4242", f.column(it, "delivered_at")) }
            val retried = (gateway.calls.last().third["events"] as List<*>).map { (it as Map<*, *>)["id"] }
            assertEquals("the retry reuses the original uuids", ids.toSet(), retried.toSet())
            assertEquals(sentBefore + 1, gateway.calls.size)
        } finally { DebugFaults.reset() }
    }

    @Test fun backendOutagePreservesEventsAndRecoveryDeliversThem() {
        gateway.responder = null; gateway.result = CallResult.Failed(CallFailure.UNAVAILABLE)
        assertEquals(SyncRunKind.RETRY_LATER, engine().runOnce().kind)
        ids.forEach { assertEquals(DeliveryState.RETRY_WAIT, f.state(it)); assertEquals(1, f.attempts(it)) }
        assertEquals(0, f.queue.status(ALICE).synced)
        now += 6 * 60 * 60 * 1000L
        answer()
        assertEquals(SyncRunKind.DRAINED, engine().runOnce().kind)
        ids.forEach { assertEquals(DeliveryState.SYNCED, f.state(it)) }
    }

    @Test fun rateLimitingBacksOffForAtLeastTheServerWindow() {
        gateway.responder = null; gateway.result = CallResult.Failed(CallFailure.RESOURCE_EXHAUSTED)
        val r = engine().runOnce()
        assertEquals(SyncRunKind.RETRY_LATER, r.kind)
        assertTrue(r.retryAtMs!! - now >= 5 * 60 * 1000L)
    }

    @Test fun authFailuresBlockAndPreserveEventsAndAuthorizationResumesDelivery() {
        gateway.responder = null; gateway.result = CallResult.Failed(CallFailure.PERMISSION_DENIED)
        assertEquals(SyncRunKind.BLOCKED_AUTH, engine().runOnce().kind)
        ids.forEach { assertEquals(DeliveryState.BLOCKED_AUTH, f.state(it)) }
        answer()
        assertEquals(SyncRunKind.DRAINED, engine().runOnce().kind) // a valid session unblocks and delivers
        ids.forEach { assertEquals(DeliveryState.SYNCED, f.state(it)) }
    }

    @Test fun permanentRejectionIsPreservedAndNotRetried() {
        answer("rejected", "TOO_OLD")
        engine().runOnce()
        ids.forEach { assertEquals(DeliveryState.REJECTED, f.state(it)) }
        val calls = gateway.calls.size
        engine().runOnce()
        assertEquals("a rejected event is not sent again", calls, gateway.calls.size)
    }

    @Test fun anEligibilityVerdictIsPreservedOrRetriedAndNeverSynced() {
        answer(per = mapOf(
            ids[0] to ("rejected" to "EMPLOYEE_INELIGIBLE_AT_DETECTION"),
            ids[1] to ("retryable" to "ELIGIBILITY_HISTORY_UNAVAILABLE"),
        ))
        val r = engine().runOnce()
        assertEquals(SyncRunKind.RETRY_LATER, r.kind)
        assertEquals("kept locally as a terminal server verdict", DeliveryState.REJECTED, f.state(ids[0]))
        assertEquals(DeliveryState.RETRY_WAIT, f.state(ids[1]))
        assertEquals(0, f.queue.status(ALICE).synced)
    }

    @Test fun anEmployeeMismatchAnswerBlocksInsteadOfRejectingTheEvent() {
        answer("rejected", "EMPLOYEE_MISMATCH")
        assertEquals(SyncRunKind.BLOCKED_AUTH, engine().runOnce().kind)
        ids.forEach { assertEquals(DeliveryState.BLOCKED_AUTH, f.state(it)) }
    }

    @Test fun logoutAfterTheClaimButBeforeDispatchSendsNothingAndKeepsEvents() {
        // The identity changes between the claim and the dispatch.
        val engineWithHook = SyncEngine(f.queue, f.identities, object : AttendanceTransport {
            override fun isAvailable() = true
            override fun send(identity: SyncIdentity, session: SessionState.Authorized, events: List<DeliveryEvent>): TransportResponse {
                gateway.calls += Triple(EMU, "x", emptyMap()); return TransportResponse.Failed("SHOULD_NOT_BE_CALLED")
            }
        }, sessions, clock = { now })
        current = false // the session is no longer current when the engine rechecks right before dispatch
        assertEquals(SyncRunKind.INTERRUPTED, engineWithHook.runOnce().kind)
        assertTrue(gateway.calls.isEmpty())
        ids.forEach { assertEquals(DeliveryState.PENDING, f.state(it)) }
    }

    @Test fun logoutDuringAnInFlightRequestStillAppliesTheAckOnlyToTheClaimedEvents() {
        answer()
        gateway.onCall = { f.identities.clear(); f.identities.set(BOB) }
        val r = engine().runOnce()
        ids.forEach { assertEquals("the owner's events are acknowledged", DeliveryState.SYNCED, f.state(it)) }
        assertEquals(0, f.queue.status(BOB).synced)
        assertTrue(r.kind == SyncRunKind.DRAINED || r.kind == SyncRunKind.INTERRUPTED)
    }

    @Test fun anotherEmployeesEventsAreNeverSentUnderThisSession() {
        f.add(employeeEvent("00000000-0000-4000-8000-0000000000b1", who = BOB))
        answer()
        engine().runOnce()
        val sentIds = gateway.calls.flatMap { (it.third["events"] as List<*>).map { e -> (e as Map<*, *>)["id"] } }
        assertFalse(sentIds.contains("00000000-0000-4000-8000-0000000000b1"))
        assertEquals(DeliveryState.PENDING, f.state("00000000-0000-4000-8000-0000000000b1"))
    }

    @Test fun labAndLegacyEventsNeverEnterTheRequest() {
        f.add(labEvent("lab-1"), legacyEvent("legacy-1"))
        answer()
        engine().runOnce()
        val sentIds = gateway.calls.flatMap { (it.third["events"] as List<*>).map { e -> (e as Map<*, *>)["id"] } }
        assertEquals(ids.toSet(), sentIds.toSet())
        assertEquals(DeliveryState.NOT_SYNCABLE, f.state("lab-1")); assertEquals(DeliveryState.NOT_SYNCABLE, f.state("legacy-1"))
    }
}
