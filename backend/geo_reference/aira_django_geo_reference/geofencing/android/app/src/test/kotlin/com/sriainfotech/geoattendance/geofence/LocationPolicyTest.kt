package com.sriainfotech.geoattendance.geofence

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

class LocationPolicyTest {
    private val now = 1_000_000_000L
    private fun s(d: Double, acc: Double?, t: Long? = now) = FixSample(d, acc, t)

    @Test fun insideOnlyWhenWholeAccuracyCircleIsInside() {
        assertEquals(Presence.INSIDE, LocationPolicy.classify(s(100.0, 30.0), 150.0))
        assertEquals(Presence.UNKNOWN, LocationPolicy.classify(s(130.0, 30.0), 150.0)) // straddles
        assertEquals(Presence.UNKNOWN, LocationPolicy.classify(s(170.0, 30.0), 150.0)) // straddles
        assertEquals(Presence.OUTSIDE, LocationPolicy.classify(s(200.0, 30.0), 150.0))
    }

    @Test fun exactBoundaryValues() {
        assertEquals(Presence.INSIDE, LocationPolicy.classify(s(120.0, 30.0), 150.0))
        assertEquals(Presence.UNKNOWN, LocationPolicy.classify(s(180.0, 30.0), 150.0))
        assertEquals(Presence.OUTSIDE, LocationPolicy.classify(s(180.1, 30.0), 150.0))
    }

    @Test fun impreciseOrUnknownAccuracyIsUnknown() {
        assertEquals(Presence.UNKNOWN, LocationPolicy.classify(s(0.0, 101.0), 5000.0))
        assertEquals(Presence.UNKNOWN, LocationPolicy.classify(s(9000.0, null), 150.0))
    }

    @Test fun lastKnownMustBeFreshAndPrecise() {
        assertTrue(LocationPolicy.acceptLastKnown(s(0.0, 80.0, now - 119_000), now))
        assertFalse(LocationPolicy.acceptLastKnown(s(0.0, 80.0, now - 121_000), now))
        assertFalse(LocationPolicy.acceptLastKnown(s(0.0, 150.0, now - 1_000), now))
        assertFalse(LocationPolicy.acceptLastKnown(s(0.0, null, now - 1_000), now))
        assertFalse(LocationPolicy.acceptLastKnown(s(0.0, 10.0, null), now))
        assertFalse(LocationPolicy.acceptLastKnown(s(0.0, 10.0, now + 60_000), now)) // far-future timestamp
    }

    @Test fun boundaryEvidenceOnlyWhenPresentAndFresh() {
        assertTrue(LocationPolicy.boundaryEvidence(s(0.0, null, now - 5_000), now))
        assertFalse(LocationPolicy.boundaryEvidence(null, now))
        assertFalse(LocationPolicy.boundaryEvidence(s(0.0, null, now - 600_000), now))
        assertFalse(LocationPolicy.boundaryEvidence(s(0.0, null, 0L), now))
    }

    @Test fun latencyLogRecordsAndBoundsAndStampsNotification() {
        val f = File.createTempFile("lat", ".json"); f.delete()
        val log = DetectionLatencyLog(f, max = 2)
        log.record("e1", 100, 90, 120, "GEOFENCE_TRANSITION")
        log.record("e2", 200, 190, 230, "GEOFENCE_TRANSITION")
        log.record("e3", 300, 290, 340, "GEOFENCE_TRANSITION")
        log.markNotificationShown("e3", 500)
        val arr = org.json.JSONArray(log.json())
        assertEquals(2, arr.length())
        assertEquals("e2", arr.getJSONObject(0).getString("eventId"))
        assertEquals(50L, arr.getJSONObject(1).getLong("callbackToRecordedMs"))
        assertEquals(300L, arr.getJSONObject(1).getLong("detectedAtMs"))
        assertEquals(200L, arr.getJSONObject(1).getLong("detectedToNotificationMs"))
        assertTrue(arr.getJSONObject(0).isNull("notificationShownAtMs"))
        f.delete()
    }

    @Test fun resolutionCoordinatorSharesOneDialog() {
        val c = ResolutionCoordinatorProbe()
        assertTrue(c.join { c.got.add("a:$it") })
        assertFalse(c.join { c.got.add("b:$it") })
        c.complete("declined")
        assertEquals(listOf("a:declined", "b:declined"), c.got)
        assertTrue(c.join { }) // usable again after completion
    }
}

private class ResolutionCoordinatorProbe {
    val got = mutableListOf<String>()
    private val c = com.sriainfotech.geoattendance.ResolutionCoordinator<String>()
    fun join(cb: (String) -> Unit) = c.join(cb)
    fun complete(v: String) = c.complete(v)
}
