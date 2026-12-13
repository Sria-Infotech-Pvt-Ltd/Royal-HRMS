package com.sriainfotech.geoattendance.geofence

import org.junit.Assert.*
import org.junit.Test
import java.io.File

class RegistrationDecisionTest {
    private val now = 10_000_000_000L
    private fun inputs(
        enabled: Boolean = true, active: Boolean = true, same: Boolean = true, registered: Boolean = true, dirty: String? = null,
        boot: Boolean = false, last: Long? = now - 1000, presence: Presence = Presence.INSIDE,
    ) = RegistrationInputs(enabled, active, same, registered, dirty, boot, last, now, presence)

    private fun d(i: RegistrationInputs) = RegistrationDecision.decide(i)

    @Test fun validRegistrationIsKeptWithoutRemoveOrAddOrInitialCheck() {
        for (p in listOf(Presence.INSIDE, Presence.OUTSIDE)) {
            val plan = d(inputs(presence = p))
            assertEquals(RegistrationAction.KEEP, plan.action)
            assertFalse(plan.recoverInitial)
        }
    }

    @Test fun keptRegistrationWithUnknownPresenceOnlyRecoversTheInitialCheck() {
        val plan = d(inputs(presence = Presence.UNKNOWN))
        assertEquals(RegistrationAction.KEEP, plan.action)
        assertTrue(plan.recoverInitial)
    }

    @Test fun configChangeOrNoRegistrationIsANewGenerationWithInitialCheck() {
        for (i in listOf(inputs(same = false), inputs(active = false), inputs(enabled = false))) {
            val plan = d(i)
            assertEquals(RegistrationAction.NEW_GENERATION, plan.action)
            assertTrue(plan.recoverInitial)
        }
        assertEquals(RegistrationReason.CONFIG_CHANGED, d(inputs(same = false)).reason)
    }

    @Test fun reregistrationKeepsPresenceAndNeverRunsAnInitialCheckWhenPresenceIsKnown() {
        val cases = mapOf(
            RegistrationReason.BOOT_OR_PACKAGE_REPLACED to inputs(boot = true),
            RegistrationReason.NOT_REGISTERED to inputs(registered = false),
            RegistrationReason.DIRTY_MARKER to inputs(dirty = "GEOFENCE_ERROR_1000"),
            RegistrationReason.STALE to inputs(last = now - RegistrationDecision.REVALIDATE_AFTER_MS),
        )
        for ((reason, i) in cases) {
            val plan = d(i)
            assertEquals(reason, plan.reason)
            assertEquals(RegistrationAction.REREGISTER, plan.action)
            assertFalse("no duplicate initial presence for $reason", plan.recoverInitial)
        }
        assertTrue(d(inputs(boot = true, presence = Presence.UNKNOWN)).recoverInitial)
    }

    @Test fun missingTimestampCountsAsStaleButRecentRegistrationDoesNot() {
        assertEquals(RegistrationReason.STALE, d(inputs(last = null)).reason)
        assertEquals(RegistrationAction.KEEP, d(inputs(last = now - RegistrationDecision.REVALIDATE_AFTER_MS + 1)).action)
    }

    @Test fun healthMarkerSurvivesARegistrationThatStartedBeforeIt() {
        val db = JdbcSqlDb(); GeofenceSchema.migrate(db, 0)
        var t = 100L
        val h = RegistrationHealth(db) { t }
        h.markDirty("LOCATION_OFF"); assertEquals("LOCATION_OFF", h.dirtyReason())
        t = 200; h.registrationSucceeded(startedAtMs = 150) // started after marker -> clears
        assertNull(h.dirtyReason()); assertEquals(200L, h.lastRegisteredAtMs())
        t = 300; h.markDirty("LOCATION_OFF")
        t = 400; h.registrationSucceeded(startedAtMs = 250) // marker came during the add -> stays
        assertEquals("LOCATION_OFF", h.dirtyReason())
    }

    @Test fun debugBoundaryGateRefusesReleaseAndProductionConfigs() {
        fun cfg(env: String) = NativeFirebaseConfig(env, "a", "p", "app", "key", "10.0.2.2", 9099, 8080, 5001)
        assertNotNull(DebugBoundaryGate.check(false, cfg("emulator")))
        assertNotNull(DebugBoundaryGate.check(true, cfg("production")))
        assertNotNull(DebugBoundaryGate.check(true, null))
        assertNotNull(DebugBoundaryGate.check(false, null))
        assertNull(DebugBoundaryGate.check(true, cfg("emulator")))
    }

    @Test fun latencyLogMergesWritersInAnyOrderAndStaysValidWithoutNotification() {
        val f = File.createTempFile("lat", ".json").also { it.deleteOnExit() }
        val log = DetectionLatencyLog(f)
        // notification layer runs before record(): stamp first
        log.markNotificationShown("e1", 5_000)
        log.record("e1", 1_000, 500, 1_200, "GEOFENCE_TRANSITION")
        log.record("e2", 2_000, 1_900, 2_050, "GEOFENCE_TRANSITION") // never notifies
        log.markAcked("e1", 9_000)
        log.markAcked("unknown-old-event", 9_500) // must not create a stub
        val arr = org.json.JSONArray(log.json())
        assertEquals(2, arr.length())
        val e1 = arr.getJSONObject(0)
        assertEquals(700L, e1.getLong("callbackToRecordedMs"))
        assertEquals(4_000L, e1.getLong("detectedToNotificationMs"))
        assertEquals(8_000L, e1.getLong("detectedToAckedMs"))
        assertEquals(1_000L, e1.getLong("detectedAtMs"))
        val e2 = arr.getJSONObject(1)
        assertFalse(e2.has("notificationShownAtMs")); assertFalse(e2.has("detectedToNotificationMs"))
        assertEquals(150L, e2.getLong("callbackToRecordedMs"))
    }
}
