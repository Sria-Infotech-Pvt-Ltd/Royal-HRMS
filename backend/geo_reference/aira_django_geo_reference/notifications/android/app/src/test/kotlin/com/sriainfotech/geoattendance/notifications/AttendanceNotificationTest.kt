package com.sriainfotech.geoattendance.notifications

import com.sriainfotech.geoattendance.geofence.*
import org.junit.Assert.*
import org.junit.Test
import java.util.TimeZone

class AttendanceNotificationTest {
    private val kolkata = TimeZone.getTimeZone("Asia/Kolkata")
    // 2026-12-04 04:30:00 UTC = 10:00 AM IST
    private val t0 = 1796358600000L

    @Test fun messagesForThreeKinds() {
        val ci = AttendanceNotificationMessage.build("CHECK_IN", "BOUNDARY_TRANSITION", "HQ", t0, kolkata)!!
        assertEquals("Successfully checked in", ci.title)
        assertEquals("You have entered HQ. Checked in at 10:00 AM.", ci.body)
        val co = AttendanceNotificationMessage.build("CHECK_OUT", "BOUNDARY_TRANSITION", "HQ", t0 + 9 * 3600_000L + 5 * 60_000, kolkata)!!
        assertEquals("Successfully checked out", co.title)
        assertEquals("You have left HQ. Checked out at 7:05 PM.", co.body)
        val ip = AttendanceNotificationMessage.build("CHECK_IN", "INITIAL_PRESENCE", null, t0, kolkata)!!
        assertEquals("Attendance monitoring started", ip.title)
        assertEquals("Your presence inside the office has been recorded at 10:00 AM.", ip.body)
        assertFalse((ip.title + ip.body).contains("checked in", ignoreCase = true))
        assertNull(AttendanceNotificationMessage.build("CHECK_IN", "RECONCILIATION", "HQ", t0, kolkata))
    }

    @Test fun invalidTimezoneFallsBackToKolkata() {
        assertEquals("Asia/Kolkata", AttendanceNotificationMessage.zone("Not/AZone").id)
        assertEquals("Asia/Kolkata", AttendanceNotificationMessage.zone(null).id)
    }

    private class FakeNotifier(var can: Boolean = true) : AttendanceNotifier {
        val posted = mutableListOf<Pair<Int, NotificationText>>()
        override fun canPost() = can
        override fun post(notificationId: Int, text: NotificationText) { posted += notificationId to text }
    }

    private fun setup(now: Long = t0 + 1000, can: Boolean = true): Triple<AttendanceNotificationService, FakeNotifier, GeofenceStore> {
        val db = JdbcSqlDb()
        GeofenceSchema.migrate(db, 0)
        val store = SqlGeofenceStore(db)
        store.saveRegistration(RegistrationRecord(1, MonitoringMode.EMPLOYEE, "u1", "p", "production", "main", 1, 1.0, 1.0, 100.0, "Asia/Kolkata", 0))
        val ledger = NotificationLedger(db)
        ledger.rememberOfficeName("main", "HQ")
        val n = FakeNotifier(can)
        return Triple(AttendanceNotificationService(store, ledger, n) { now }, n, store)
    }

    private fun ev(id: String, type: String = "CHECK_IN", cls: String = "BOUNDARY_TRANSITION", at: Long = t0, mode: String = MonitoringMode.EMPLOYEE) =
        GeofenceEventRecord(
            id, type, at, "g", null, null, null, "GEOFENCE_TRANSITION", cls,
            employeeUid = if (mode == MonitoringMode.EMPLOYEE) "u1" else null, officeId = "main", officeConfigVersion = 1,
            projectId = "p", environment = "production", registrationGeneration = 1, monitoringMode = mode,
            deliveryState = DeliveryState.PENDING,
        )

    @Test fun sameEventTwiceNotifiesOnce() {
        val (s, n, _) = setup()
        s.onRecorded(ev("e1")); s.onRecorded(ev("e1"))
        assertEquals(1, n.posted.size)
        assertEquals("e1".hashCode(), n.posted[0].first)
    }

    @Test fun dedupSurvivesNewServiceInstance() {
        val db = JdbcSqlDb(); GeofenceSchema.migrate(db, 0)
        val store = SqlGeofenceStore(db)
        store.saveRegistration(RegistrationRecord(1, MonitoringMode.EMPLOYEE, "u1", "p", "production", "main", 1, 1.0, 1.0, 100.0, null, 0))
        val n = FakeNotifier()
        AttendanceNotificationService(store, NotificationLedger(db), n) { t0 }.onRecorded(ev("e1"))
        AttendanceNotificationService(store, NotificationLedger(db), n) { t0 }.onRecorded(ev("e1"))
        assertEquals(1, n.posted.size)
        assertTrue(n.posted[0].second.body.contains("the office")) // name unknown -> neutral
    }

    @Test fun delayedGenuineBoundaryNotifiesExactlyOnceWithTrueDetectedTime() {
        val (s, n, _) = setup(now = t0 + 20 * 60_000) // recorded/notified 20 minutes after detected_at
        s.onRecorded(ev("late")); s.onRecorded(ev("late"))
        assertEquals(1, n.posted.size)
        assertEquals("You have entered HQ. Checked in at 10:00 AM.", n.posted[0].second.body)
        assertFalse(n.posted[0].second.body.contains("just now", ignoreCase = true))
        val (s2, n2, _) = setup(now = t0 + 3 * 3600_000)
        s2.onRecorded(ev("later", type = "CHECK_OUT"))
        assertEquals(1, n2.posted.size)
    }

    @Test fun shownCallbackFiresOnlyAfterASuccessfulPost() {
        val db = JdbcSqlDb(); GeofenceSchema.migrate(db, 0)
        val store = SqlGeofenceStore(db)
        store.saveRegistration(RegistrationRecord(1, MonitoringMode.EMPLOYEE, "u1", "p", "production", "main", 1, 1.0, 1.0, 100.0, null, 0))
        val shown = mutableListOf<Pair<String, Long>>()
        val ok = FakeNotifier()
        AttendanceNotificationService(store, NotificationLedger(db), ok, { id, at -> shown += id to at }) { 777L }.onRecorded(ev("a"))
        assertEquals(listOf("a" to 777L), shown)
        AttendanceNotificationService(store, NotificationLedger(db), FakeNotifier(can = false), { id, at -> shown += id to at }) { 1L }.onRecorded(ev("b"))
        val boom = object : AttendanceNotifier {
            override fun canPost() = true
            override fun post(notificationId: Int, text: NotificationText) = throw IllegalStateException("x")
        }
        AttendanceNotificationService(store, NotificationLedger(db), boom, { id, at -> shown += id to at }) { 1L }.onRecorded(ev("c"))
        assertEquals(1, shown.size)
        // a throwing instrumentation callback never breaks notifying
        val n = FakeNotifier()
        AttendanceNotificationService(store, NotificationLedger(db), n, { _, _ -> throw IllegalStateException() }) { 1L }.onRecorded(ev("d"))
        assertEquals(1, n.posted.size)
    }

    @Test fun syncedOrReplayedEventsNeverNotifyBecauseSyncNeverCallsTheServiceAndClaimsAreOnce() {
        // Replay protection is structural: only GeofenceProcessor.process invokes the hook (first local recording).
        // An event already claimed (e.g. notified before a restart/retry) is never notified again, whatever its age.
        val (s, n, _) = setup(now = t0 + 30 * 60_000)
        s.onRecorded(ev("x"))
        s.onRecorded(ev("x"))
        assertEquals(1, n.posted.size)
        val src = java.io.File("src/main/kotlin/com/sriainfotech/geoattendance/geofence").listFiles()!!
            .filter { it.name != "GeofenceProcessor.kt" && it.name != "GeofenceManager.kt" }
        assertTrue(src.none { it.readText().contains("recordedHook") })
        val sync = listOf("SyncEngine.kt", "DeliveryQueue.kt", "SyncScheduler.kt").map { java.io.File("src/main/kotlin/com/sriainfotech/geoattendance/geofence/$it").readText() }
        assertTrue(sync.none { it.contains("onRecorded") || it.contains("AttendanceNotificationService") })
    }

    @Test fun reconciliationLabAndBlockedAreSkipped() {
        val (s2, n2, _) = setup()
        s2.onRecorded(ev("r", cls = "RECONCILIATION"))
        s2.onRecorded(ev("lab", mode = MonitoringMode.LAB))
        assertEquals(0, n2.posted.size)
        val (s3, n3, _) = setup(can = false)
        s3.onRecorded(ev("b")); s3.onRecorded(ev("b"))
        assertEquals(0, n3.posted.size)
    }

    @Test fun initialPresenceOncePerDayAndNotAfterBoundary() {
        val (s, n, _) = setup()
        s.onRecorded(ev("i1", cls = "INITIAL_PRESENCE"))
        s.onRecorded(ev("i2", cls = "INITIAL_PRESENCE"))
        assertEquals(1, n.posted.size)
        s.onRecorded(ev("b1")) // boundary still notifies
        assertEquals(2, n.posted.size)
        val (s2, n2, _) = setup()
        s2.onRecorded(ev("b1")); s2.onRecorded(ev("i3", cls = "INITIAL_PRESENCE"))
        assertEquals(1, n2.posted.size)
    }

    @Test fun failingNotifierNeverThrows() {
        val (_, _, store) = setup()
        val db = JdbcSqlDb(); GeofenceSchema.migrate(db, 0)
        val boom = object : AttendanceNotifier {
            override fun canPost() = true
            override fun post(notificationId: Int, text: NotificationText) = throw IllegalStateException("x")
        }
        AttendanceNotificationService(store, NotificationLedger(db), boom) { t0 }.onRecorded(ev("e"))
    }
}
