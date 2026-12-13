package com.sriainfotech.geoattendance.geofence

import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class LocalEventBusTest {
    private val db = JdbcSqlDb().also { GeofenceSchema.migrate(it, from = 0) }
    private val store = SqlGeofenceStore(db)
    private val removers = mutableListOf<() -> Unit>()

    @After fun cleanup() { removers.forEach { it() }; GeofenceProcessor.recordedHook = null }

    private fun begin(mode: String = MonitoringMode.EMPLOYEE) = store.transaction {
        store.setGeneration(1)
        store.saveRegistration(
            RegistrationRecord(
                1, mode, if (mode == MonitoringMode.EMPLOYEE) "uid-A" else null,
                if (mode == MonitoringMode.EMPLOYEE) "geo-proj" else null, "emulator",
                if (mode == MonitoringMode.EMPLOYEE) "main" else null, if (mode == MonitoringMode.EMPLOYEE) 1 else null,
                18.5, 73.8, 150.0, "Asia/Kolkata", 1L,
            ),
        )
        store.setPresence(Presence.UNKNOWN)
        store.setMonitoringEnabled(true)
    }

    private fun obs(s: Presence, k: ObservationKind = ObservationKind.BOUNDARY, t: Long = 10) =
        Observation(s, k, Source.GEOFENCE_TRANSITION, 18.5, 73.8, 6.0, t, null)

    @Test fun listenersReceiveAfterCommitWithScopeFieldsAndNotificationHookStillRuns() {
        begin()
        val got = mutableListOf<GeofenceEventRecord>()
        var committedWhenPushed = false
        var hookCalls = 0
        GeofenceProcessor.recordedHook = { hookCalls++ }
        removers += LocalEventBus.add { e ->
            committedWhenPushed = store.events(EventScope.EMPLOYEE).any { it.id == e.id }
            got += e
        }
        GeofenceProcessor(store).process(obs(Presence.OUTSIDE, ObservationKind.INITIAL))
        val e = GeofenceProcessor(store).process(obs(Presence.INSIDE))!!
        assertEquals(store.events(EventScope.EMPLOYEE).size, got.size)
        assertTrue(got.isNotEmpty())
        assertTrue(committedWhenPushed)
        assertEquals(got.size, hookCalls)
        val p = LocalEventBus.payload(e)
        assertEquals("uid-A", p["employeeUid"]); assertEquals("geo-proj", p["projectId"]); assertEquals("emulator", p["environment"])
        assertEquals(e.id, p["id"]); assertEquals(e.type, p["type"]); assertEquals(e.classification, p["classification"])
        assertEquals(10L, p["detectedAtMs"])
        assertEquals(setOf("id", "type", "classification", "detectedAtMs", "employeeUid", "projectId", "environment"), p.keys)
    }

    @Test fun throwingListenerDoesNotBreakOthersOrRecording() {
        begin()
        val got = mutableListOf<String>()
        removers += LocalEventBus.add { throw IllegalStateException("boom") }
        removers += LocalEventBus.add { got += it.id }
        val e = GeofenceProcessor(store).process(obs(Presence.INSIDE, ObservationKind.INITIAL))!!
        assertEquals(listOf(e.id), got)
        assertEquals(1, store.events(EventScope.EMPLOYEE).size)
    }

    @Test fun ignoredObservationsAndLabEventsAreNotPublished() {
        val got = mutableListOf<String>()
        removers += LocalEventBus.add { got += it.id }
        begin(MonitoringMode.LAB)
        GeofenceProcessor(store).process(obs(Presence.INSIDE, ObservationKind.INITIAL))
        assertTrue(got.isEmpty())
        store.transaction { store.setMonitoringEnabled(false) }
        assertEquals(null, GeofenceProcessor(store).process(obs(Presence.OUTSIDE)))
        assertTrue(got.isEmpty())
    }

    @Test fun removedListenerStopsReceiving() {
        begin()
        val got = mutableListOf<String>()
        val remove = LocalEventBus.add { got += it.id }
        remove(); remove()
        GeofenceProcessor(store).process(obs(Presence.INSIDE, ObservationKind.INITIAL))
        assertFalse(got.isNotEmpty())
    }
}
