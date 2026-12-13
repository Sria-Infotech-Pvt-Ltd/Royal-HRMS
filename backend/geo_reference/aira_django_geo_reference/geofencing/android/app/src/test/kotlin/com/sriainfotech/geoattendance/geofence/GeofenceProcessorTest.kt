package com.sriainfotech.geoattendance.geofence

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Test

private class MemStore : GeofenceStore {
    var p = Presence.UNKNOWN
    val ev = mutableListOf<GeofenceEventRecord>()
    var enabled = true
    override fun <T> transaction(block: () -> T): T = block()
    override fun presence() = p
    override fun setPresence(p: Presence) { this.p = p }
    override fun insertEvent(e: GeofenceEventRecord) { ev.add(0, e) }
    override fun events(scope: EventScope) = ev.toList()
    override fun clearUnownedEvents() = ev.clear()
    override fun registration(generation: Int): RegistrationRecord? = null
    override fun saveRegistration(r: RegistrationRecord) = Unit
    override fun endRegistration(generation: Int, atMs: Long) = Unit
    override fun office(): OfficeConfig? = null
    override fun setOffice(c: OfficeConfig) = Unit
    override fun monitoringEnabled() = enabled
    override fun setMonitoringEnabled(v: Boolean) { enabled = v }
    override fun registered() = true
    override fun setRegistered(v: Boolean) = Unit
    override fun lastError(): String? = null
    override fun setLastError(msg: String?) = Unit
    override fun generation() = 0
    override fun setGeneration(g: Int) = Unit
}

class GeofenceProcessorTest {
    private fun obs(s: Presence, k: ObservationKind = ObservationKind.BOUNDARY, t: Long = 1) =
        Observation(s, k, Source.GEOFENCE_TRANSITION, nowMs = t)

    @Test fun sixTransitionsAreRecordedIndependently() {
        val s = MemStore()
        val p = GeofenceProcessor(s)
        p.process(obs(Presence.OUTSIDE, ObservationKind.INITIAL))
        listOf(
            Presence.INSIDE, Presence.OUTSIDE, Presence.INSIDE,
            Presence.OUTSIDE, Presence.INSIDE, Presence.OUTSIDE,
        ).forEachIndexed { i, st -> assertNotNull(p.process(obs(st, t = 10L + i))) }
        assertEquals(6, s.ev.size)
        assertEquals(6, s.ev.map { it.id }.toSet().size)
        assertEquals(EventType.CHECK_OUT, s.ev.first().type)
    }

    @Test fun repeatedCallbacksDoNotDuplicate() {
        val s = MemStore().apply { p = Presence.OUTSIDE }
        val p = GeofenceProcessor(s)
        assertNotNull(p.process(obs(Presence.INSIDE)))
        assertNull(p.process(obs(Presence.INSIDE)))
        assertEquals(1, s.ev.size)
    }

    @Test fun concurrentDuplicateCallbacksProduceOneEvent() {
        val s = MemStore().apply { p = Presence.OUTSIDE }
        val p = GeofenceProcessor(s)
        val threads = List(8) { Thread { p.process(obs(Presence.INSIDE)) } }
        threads.forEach { it.start() }
        threads.forEach { it.join() }
        assertEquals(1, s.ev.size)
    }

    @Test fun callbacksIgnoredWhenMonitoringStopped() {
        val s = MemStore().apply { p = Presence.OUTSIDE; enabled = false }
        assertNull(GeofenceProcessor(s).process(obs(Presence.INSIDE)))
        assertEquals(0, s.ev.size)
    }

    @Test fun injectedEventsAreNeverClassifiedAsRealTransitions() {
        val s = MemStore().apply { p = Presence.OUTSIDE }
        val e = GeofenceProcessor(s).process(
            Observation(Presence.INSIDE, ObservationKind.BOUNDARY, Source.INJECTED_TEST),
        )!!
        assertEquals(Source.INJECTED_TEST, e.source)
        assertEquals(Classification.INJECTED_TEST, e.classification)
    }

    @Test fun missingCoordinatesStayNull() {
        val s = MemStore().apply { p = Presence.OUTSIDE }
        val e = GeofenceProcessor(s).process(obs(Presence.INSIDE))!!
        assertNull(e.latitude)
        assertNull(e.accuracyMeters)
    }

    // ---- unknown-presence transitions (owner decision) ----

    @Test fun genuineEnterFromUnknownIsBoundaryCheckIn() {
        val s = MemStore()
        val e = GeofenceProcessor(s).process(obs(Presence.INSIDE))!!
        assertEquals(EventType.CHECK_IN, e.type)
        assertEquals(Source.GEOFENCE_TRANSITION, e.source)
        assertEquals(Classification.BOUNDARY_TRANSITION, e.classification)
        assertEquals(Presence.INSIDE, s.p)
    }

    @Test fun uncertainEnterFromUnknownIsObservedInitialPresence() {
        // GeofenceManager submits an UNCERTAIN ENTER as an INITIAL observation with the INITIAL_LOCATION_CHECK source.
        val s = MemStore()
        val e = GeofenceProcessor(s).process(Observation(Presence.INSIDE, ObservationKind.INITIAL, Source.INITIAL_LOCATION_CHECK, nowMs = 1))!!
        assertEquals(Classification.INITIAL_PRESENCE, e.classification)
        assertEquals(Source.INITIAL_LOCATION_CHECK, e.source)
        assertEquals(Presence.INSIDE, s.p)
    }

    @Test fun exitFromUnknownIsRecordedCheckOutAndPresenceOutside() {
        val s = MemStore()
        val p = GeofenceProcessor(s)
        val e = p.process(obs(Presence.OUTSIDE))!!
        assertEquals(EventType.CHECK_OUT, e.type)
        assertEquals(Classification.BOUNDARY_TRANSITION, e.classification)
        assertEquals(Presence.OUTSIDE, s.p)
        assertNull(p.process(obs(Presence.OUTSIDE, t = 2))) // no duplicate
        assertEquals(1, s.ev.size)
    }

    @Test fun sameStateSuppressionAndNoDuplicatesFromUnknown() {
        val s = MemStore()
        val p = GeofenceProcessor(s)
        assertNotNull(p.process(obs(Presence.INSIDE)))
        assertNull(p.process(obs(Presence.INSIDE, t = 2)))
        assertEquals(1, s.ev.size)
    }

    @Test fun staleGenerationCallbackIsStillDropped() {
        val s = MemStore() // generation() == 0
        val p = GeofenceProcessor(s)
        assertNull(p.process(Observation(Presence.INSIDE, ObservationKind.BOUNDARY, Source.GEOFENCE_TRANSITION, nowMs = 1, generation = 5)))
        assertEquals(0, s.ev.size)
        assertEquals(Presence.UNKNOWN, s.p)
    }

    // ---- reconciliation of a carried-over presence ----

    private val carryCfg = MonitoringConfig(MonitoringMode.EMPLOYEE, "emp1", "proj", "production", "off1", 1, 18.5, 73.8, 100.0, "Asia/Kolkata")
    private val t0 = 1_796_000_000_000L
    private fun carried(state: Presence) = PresenceCarryOver.decide(
        PresenceMemo(state, t0, "emp1", "proj", "production", "off1", 18.5, 73.8, 100.0, "Asia/Kolkata"), carryCfg, t0 + 60_000,
    )

    @Test fun reconcileSameStateRecordsNothing() {
        val s = MemStore().apply { p = carried(Presence.INSIDE)!! }
        val r = GeofenceProcessor(s).process(Observation(Presence.INSIDE, ObservationKind.RECONCILE, Source.BOOT_RECONCILIATION, nowMs = 1))
        assertNull(r); assertEquals(Presence.INSIDE, s.p)
    }

    @Test fun reconcileDifferentStateRecordsNonBoundaryReconciliation() {
        val s = MemStore().apply { p = carried(Presence.INSIDE)!! }
        val e = GeofenceProcessor(s).process(Observation(Presence.OUTSIDE, ObservationKind.RECONCILE, Source.BOOT_RECONCILIATION, nowMs = 1))!!
        assertEquals(EventType.CHECK_OUT, e.type)
        assertEquals(Source.BOOT_RECONCILIATION, e.source)
        assertEquals(Classification.RECONCILIATION, e.classification)
        assertEquals(Presence.OUTSIDE, s.p)
    }

    @Test fun reconcileImpreciseFixRecordsNothing() {
        // GeofenceManager never submits an UNKNOWN classification, and the machine ignores one anyway.
        val s = MemStore().apply { p = Presence.OUTSIDE }
        assertNull(GeofenceProcessor(s).process(Observation(Presence.UNKNOWN, ObservationKind.RECONCILE, Source.BOOT_RECONCILIATION, nowMs = 1)))
        assertEquals(Presence.OUTSIDE, s.p)
    }
}

class CallbackOriginPolicyTest {
    private val now = 1_000_000_000L
    private val radius = 100.0
    private fun fix(d: Double, acc: Double? = 10.0, t: Long? = now) = FixSample(d, acc, t)
    private fun a(o: Presence, loc: FixSample? = null, regAt: Long? = null, prev: Presence = Presence.UNKNOWN) =
        CallbackOriginPolicy.assess(o, prev, loc, radius, regAt, now)

    @Test fun enterWithoutContraryEvidenceIsGenuine() {
        assertEquals(CallbackOrigin.GENUINE, a(Presence.INSIDE))
        assertEquals(CallbackOrigin.GENUINE, a(Presence.INSIDE, fix(105.0), regAt = now - 60_000))
        assertEquals(CallbackOrigin.GENUINE, a(Presence.INSIDE, regAt = now - 11_000))
    }

    @Test fun enterWithinSyntheticWindowAfterRegistrationIsUncertain() {
        assertEquals(CallbackOrigin.UNCERTAIN, a(Presence.INSIDE, regAt = now - 3_000))
        assertEquals(CallbackOrigin.UNCERTAIN, a(Presence.INSIDE, regAt = now - CallbackOriginPolicy.SYNTHETIC_WINDOW_MS))
    }

    @Test fun enterWithClearlyOutsideLocationIsUncertain() {
        assertEquals(CallbackOrigin.UNCERTAIN, a(Presence.INSIDE, fix(300.0, 20.0)))
    }

    @Test fun staleOrAccuracyLessLocationNeverContradicts() {
        assertEquals(CallbackOrigin.GENUINE, a(Presence.INSIDE, fix(300.0, 20.0, t = now - 600_000)))
        assertEquals(CallbackOrigin.GENUINE, a(Presence.INSIDE, fix(300.0, null)))
        assertEquals(CallbackOrigin.GENUINE, a(Presence.OUTSIDE, fix(10.0, null)))
    }

    @Test fun exitFromUnknownIsGenuineEvenInsideTheWindow() {
        assertEquals(CallbackOrigin.GENUINE, a(Presence.OUTSIDE))
        assertEquals(CallbackOrigin.GENUINE, a(Presence.OUTSIDE, fix(150.0, 10.0), regAt = now - 2_000))
    }

    @Test fun exitWithClearlyInsideLocationIsContradicted() {
        assertEquals(CallbackOrigin.CONTRADICTED, a(Presence.OUTSIDE, fix(20.0, 10.0)))
    }

    @Test fun knownPreviousStateIsNeverReassessed() {
        assertEquals(CallbackOrigin.GENUINE, a(Presence.INSIDE, fix(300.0, 20.0), regAt = now - 1_000, prev = Presence.OUTSIDE))
        assertEquals(CallbackOrigin.GENUINE, a(Presence.OUTSIDE, fix(20.0, 10.0), prev = Presence.INSIDE))
    }
}
