package com.sriainfotech.geoattendance.geofence

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class PresenceCarryOverTest {
    private val tz = "Asia/Kolkata"
    private val t0 = 1_796_000_000_000L // arbitrary instant
    private fun cfg(uid: String = "emp1", office: String = "off1", radius: Double = 100.0, version: Int = 1) =
        MonitoringConfig(MonitoringMode.EMPLOYEE, uid, "proj", "production", office, version, 18.5, 73.8, radius, tz)

    private fun memo(state: Presence = Presence.INSIDE, at: Long = t0) =
        PresenceMemo(state, at, "emp1", "proj", "production", "off1", 18.5, 73.8, 100.0, tz)

    @Test fun sameEmployeeOfficeGeometryAndDayCarriesPresence() {
        assertEquals(Presence.INSIDE, PresenceCarryOver.decide(memo(), cfg(), t0 + 60_000))
        // an office version bump with identical geometry is still the same place
        assertEquals(Presence.INSIDE, PresenceCarryOver.decide(memo(), cfg(version = 2), t0 + 60_000))
    }

    @Test fun neverCarriesAcrossEmployeeOfficeOrGeometry() {
        assertNull(PresenceCarryOver.decide(memo(), cfg(uid = "emp2"), t0 + 1000))
        assertNull(PresenceCarryOver.decide(memo(), cfg(office = "off2"), t0 + 1000))
        assertNull(PresenceCarryOver.decide(memo(), cfg(radius = 150.0), t0 + 1000))
    }

    @Test fun neverCarriesUnknownStaleOrNextDayPresence() {
        assertNull(PresenceCarryOver.decide(memo(Presence.UNKNOWN), cfg(), t0 + 1000))
        assertNull(PresenceCarryOver.decide(null, cfg(), t0 + 1000))
        assertNull(PresenceCarryOver.decide(memo(), cfg(), t0 + PresenceCarryOver.MAX_AGE_MS + 1))
        assertNull(PresenceCarryOver.decide(memo(), cfg(), t0 + 24 * 3600_000L))
        assertNull(PresenceCarryOver.decide(memo(), cfg(), t0 - 5_000)) // clock went backwards
    }

    @Test fun labModeNeverCarries() {
        val lab = MonitoringConfig(MonitoringMode.LAB, null, null, "lab", null, null, 18.5, 73.8, 100.0, null)
        assertNull(PresenceCarryOver.decide(memo(), lab, t0 + 1000))
    }

    @Test fun storeRoundTripAndUnknownNeverOverwrites() {
        val db = JdbcSqlDb()
        GeofenceSchema.migrate(db, 0)
        val s = PresenceMemoStore(db)
        assertNull(s.load())
        s.save(memo(Presence.OUTSIDE, t0))
        assertEquals(memo(Presence.OUTSIDE, t0), s.load())
        s.save(memo(Presence.UNKNOWN, t0 + 5))
        assertEquals(Presence.OUTSIDE, s.load()!!.state)
        s.save(memo(Presence.INSIDE, t0 + 9))
        assertEquals(Presence.INSIDE, s.load()!!.state)
    }

    @Test fun memoIsOnlyBuiltForEmployeeRegistrations() {
        val emp = RegistrationRecord(1, MonitoringMode.EMPLOYEE, "emp1", "proj", "production", "off1", 1, 18.5, 73.8, 100.0, tz, t0)
        assertEquals(Presence.INSIDE, PresenceMemoStore.of(emp, Presence.INSIDE, t0)!!.state)
        assertNull(PresenceMemoStore.of(emp.copy(mode = MonitoringMode.LAB, employeeUid = null), Presence.INSIDE, t0))
    }
}

class ExpeditedSyncPolicyTest {
    @Test fun onlyImmediateRunsOnApi31PlusAreExpedited() {
        assertEquals(true, SyncSchedulingPolicy.useExpedited(0, 31))
        assertEquals(true, SyncSchedulingPolicy.useExpedited(0, 34))
        assertEquals(false, SyncSchedulingPolicy.useExpedited(0, 30)) // would need a foreground-service notification
        assertEquals(false, SyncSchedulingPolicy.useExpedited(15_000, 34)) // delayed backoff retries stay ordinary
    }
}
