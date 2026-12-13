package com.sriainfotech.geoattendance.geofence

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class GeofenceGenerationTest {
    @Test fun requestIdChangesWithGeneration() {
        assertEquals("test-office-g3", GeofenceProcessor.requestId(3))
        assertFalse(GeofenceProcessor.requestId(3) == GeofenceProcessor.requestId(4))
    }

    @Test fun delayedTransitionFromPreviousConfigIsRejected() {
        val old = listOf(GeofenceProcessor.requestId(3))
        assertFalse(GeofenceProcessor.isCurrent(old, 4))
        assertTrue(GeofenceProcessor.isCurrent(old, 3))
    }

    @Test fun missingOrUnrelatedIdsAreRejected() {
        assertFalse(GeofenceProcessor.isCurrent(null, 1))
        assertFalse(GeofenceProcessor.isCurrent(listOf("something-else"), 1))
    }
}
