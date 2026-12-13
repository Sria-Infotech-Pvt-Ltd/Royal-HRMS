package com.sriainfotech.geoattendance.geofence

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test

/** Event ownership and atomicity against a REAL SQLite database. */
class OwnershipProcessorTest {
    private val db = JdbcSqlDb().also { GeofenceSchema.migrate(it, from = 0) }
    private val store = SqlGeofenceStore(db)

    private fun begin(
        generation: Int,
        uid: String? = "uid-A",
        mode: String = MonitoringMode.EMPLOYEE,
        version: Int = 4,
        env: String = "emulator",
    ) {
        store.transaction {
            store.setGeneration(generation)
            store.saveRegistration(
                RegistrationRecord(
                    generation, mode, uid, if (mode == MonitoringMode.EMPLOYEE) "geo-proj" else null, env,
                    if (mode == MonitoringMode.EMPLOYEE) "main" else null,
                    if (mode == MonitoringMode.EMPLOYEE) version else null, 18.5, 73.8, 150.0, "Asia/Kolkata", 1L,
                ),
            )
            store.setPresence(Presence.UNKNOWN)
            store.setMonitoringEnabled(true)
        }
    }

    private fun obs(
        s: Presence, k: ObservationKind = ObservationKind.BOUNDARY, t: Long = 10, gen: Int? = null,
        src: String = Source.GEOFENCE_TRANSITION,
    ) = Observation(s, k, src, 18.5, 73.8, 6.0, t, gen)

    private val processor = GeofenceProcessor(store)

    @Test fun employeeEventsAreStampedFromTheRegistrationAtDetectionTime() {
        begin(7, version = 4)
        processor.process(obs(Presence.OUTSIDE, ObservationKind.INITIAL))
        val e = processor.process(obs(Presence.INSIDE, gen = 7))!!
        assertEquals("uid-A", e.employeeUid)
        assertEquals("main", e.officeId)
        assertEquals(4, e.officeConfigVersion)
        assertEquals("geo-proj", e.projectId)
        assertEquals("emulator", e.environment)
        assertEquals(7, e.registrationGeneration)
        assertEquals(MonitoringMode.EMPLOYEE, e.monitoringMode)
        assertEquals(DeliveryState.PENDING, e.deliveryState)
        assertEquals(e, store.events(EventScope.EMPLOYEE).single())
    }

    @Test fun officeVersionAndGenerationAreIndependentValues() {
        begin(7, version = 2)
        processor.process(obs(Presence.OUTSIDE, ObservationKind.INITIAL))
        val e = processor.process(obs(Presence.INSIDE))!!
        assertEquals(2, e.officeConfigVersion)
        assertEquals(7, e.registrationGeneration)
    }

    @Test fun accountSwitchingNeverMixesOwnership() {
        begin(1, uid = "uid-A")
        processor.process(obs(Presence.OUTSIDE, ObservationKind.INITIAL))
        processor.process(obs(Presence.INSIDE, t = 11))
        // B signs in: a new registration generation; presence does not carry over.
        begin(2, uid = "uid-B")
        assertEquals(Presence.UNKNOWN, store.presence())
        processor.process(obs(Presence.INSIDE, ObservationKind.INITIAL, t = 20))
        processor.process(obs(Presence.OUTSIDE, t = 21))
        val byUid = store.events(EventScope.EMPLOYEE).groupBy { it.employeeUid }
        assertEquals(1, byUid["uid-A"]!!.size)
        assertEquals(2, byUid["uid-B"]!!.size)
        assertTrue(byUid["uid-A"]!!.all { it.registrationGeneration == 1 })
        assertTrue(byUid["uid-B"]!!.all { it.registrationGeneration == 2 })
        // A's earlier event keeps A even though B is now the active registration.
        assertEquals("uid-A", store.events(EventScope.EMPLOYEE).single { it.detectedAtMs == 11L }.employeeUid)
    }

    @Test fun delayedCallbacksOfAnObsoleteGenerationAreRejected() {
        begin(1, uid = "uid-A")
        begin(2, uid = "uid-B")
        assertNull(processor.process(obs(Presence.INSIDE, ObservationKind.INITIAL, gen = 1)))
        assertEquals(Presence.UNKNOWN, store.presence())
        assertTrue(store.events(EventScope.EMPLOYEE).isEmpty())
        assertNotNull(processor.process(obs(Presence.INSIDE, ObservationKind.INITIAL, gen = 2)))
    }

    @Test fun duplicateTransitionsAreIgnored() {
        begin(1)
        processor.process(obs(Presence.OUTSIDE, ObservationKind.INITIAL))
        assertNotNull(processor.process(obs(Presence.INSIDE, t = 11)))
        assertNull(processor.process(obs(Presence.INSIDE, t = 12)))
        assertNotNull(processor.process(obs(Presence.OUTSIDE, t = 13)))
        assertNull(processor.process(obs(Presence.OUTSIDE, t = 14)))
        assertEquals(listOf("CHECK_OUT", "CHECK_IN"), store.events(EventScope.EMPLOYEE).map { it.type })
    }

    @Test fun initialPresenceIsNotARealBoundaryCrossingAndOutsideInventsNoCheckout() {
        begin(1)
        val inside = processor.process(obs(Presence.INSIDE, ObservationKind.INITIAL))!!
        assertEquals(Classification.INITIAL_PRESENCE, inside.classification)
        begin(2)
        assertNull(processor.process(obs(Presence.OUTSIDE, ObservationKind.INITIAL)))
        assertEquals(Presence.OUTSIDE, store.presence())
        assertEquals(1, store.events(EventScope.EMPLOYEE).size)
    }

    @Test fun missingFixStaysNullNothingIsFabricated() {
        begin(1)
        processor.process(obs(Presence.OUTSIDE, ObservationKind.INITIAL))
        val e = processor.process(Observation(Presence.INSIDE, ObservationKind.BOUNDARY, Source.GEOFENCE_TRANSITION, nowMs = 5))!!
        assertNull(e.latitude); assertNull(e.longitude); assertNull(e.accuracyMeters)
    }

    @Test fun stopAndOfficeChangesNeverCreateArtificialCheckOuts() {
        begin(1)
        processor.process(obs(Presence.OUTSIDE, ObservationKind.INITIAL))
        processor.process(obs(Presence.INSIDE, t = 11))
        store.transaction { // what GeofenceManager.stop does
            store.setMonitoringEnabled(false); store.setPresence(Presence.UNKNOWN)
            store.endRegistration(1, 99)
        }
        assertNull(processor.process(obs(Presence.OUTSIDE, t = 100))) // late callback after stop
        assertEquals(listOf("CHECK_IN"), store.events(EventScope.EMPLOYEE).map { it.type })
        assertEquals(99L, store.registration(1)!!.endedAtMs)
    }

    @Test fun eventInsertionAndPresenceChangeAreAtomic() {
        begin(1)
        processor.process(obs(Presence.OUTSIDE, ObservationKind.INITIAL))
        val failing = object : GeofenceStore by store {
            override fun insertEvent(e: GeofenceEventRecord) = throw IllegalStateException("disk full")
        }
        try {
            GeofenceProcessor(failing).process(obs(Presence.INSIDE, t = 11))
            fail("insert should have failed")
        } catch (_: IllegalStateException) {
        }
        // The presence flip was rolled back with the failed insert.
        assertEquals(Presence.OUTSIDE, store.presence())
        assertTrue(store.events(EventScope.EMPLOYEE).isEmpty())
        // ...so the same transition can still be recorded afterwards.
        assertNotNull(processor.process(obs(Presence.INSIDE, t = 12)))
    }

    @Test fun concurrentDuplicateCallbacksProduceOneEvent() {
        begin(1)
        processor.process(obs(Presence.OUTSIDE, ObservationKind.INITIAL))
        val threads = List(8) { Thread { processor.process(obs(Presence.INSIDE, t = 11)) } }
        threads.forEach { it.start() }
        threads.forEach { it.join() }
        assertEquals(1, store.events(EventScope.EMPLOYEE).size)
    }

    // ------------------------------------------------------------ debug isolation

    @Test fun injectedEventsCanNeverBecomeEmployeeAttendanceOrChangeEmployeeState() {
        begin(1)
        processor.process(obs(Presence.OUTSIDE, ObservationKind.INITIAL))
        assertNull(processor.process(obs(Presence.INSIDE, src = Source.INJECTED_TEST)))
        assertEquals(Presence.OUTSIDE, store.presence())
        assertTrue(store.events(EventScope.EMPLOYEE).isEmpty())
        assertTrue(store.events(EventScope.UNOWNED).isEmpty())
    }

    @Test fun labEventsAreUnownedLabAndNeverSyncable() {
        begin(1, uid = null, mode = MonitoringMode.LAB, env = "lab")
        processor.process(obs(Presence.OUTSIDE, ObservationKind.INITIAL))
        val real = processor.process(obs(Presence.INSIDE, t = 11))!!
        val injected = processor.process(obs(Presence.OUTSIDE, t = 12, src = Source.INJECTED_TEST))!!
        for (e in listOf(real, injected)) {
            assertNull(e.employeeUid); assertEquals(MonitoringMode.LAB, e.monitoringMode)
            assertEquals(DeliveryState.NOT_SYNCABLE, e.deliveryState)
            assertEquals("lab", e.environment)
        }
        assertEquals(Classification.INJECTED_TEST, injected.classification)
        assertTrue(store.events(EventScope.EMPLOYEE).isEmpty())
    }

    @Test fun legacyRegistrationsProduceUnownedLegacyEvents() {
        begin(1, uid = null, mode = MonitoringMode.LEGACY, env = "legacy")
        processor.process(obs(Presence.OUTSIDE, ObservationKind.INITIAL))
        val e = processor.process(obs(Presence.INSIDE, t = 11))!!
        assertEquals(MonitoringMode.LEGACY, e.monitoringMode)
        assertNull(e.employeeUid)
        assertFalse(store.events(EventScope.UNOWNED).isEmpty())
    }

    @Test fun noRegistrationMeansLegacyUnownedEvents() {
        store.setGeneration(5); store.setMonitoringEnabled(true)
        processor.process(obs(Presence.OUTSIDE, ObservationKind.INITIAL))
        val e = processor.process(obs(Presence.INSIDE, t = 11))!!
        assertEquals(MonitoringMode.LEGACY, e.monitoringMode)
        assertNull(e.employeeUid)
    }
}
