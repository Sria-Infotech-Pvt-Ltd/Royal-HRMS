package com.sriainfotech.geoattendance.geofence

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class OpGuardTest {
    @Test fun olderStartSupersededByNewerStartMustNotRemove() {
        val g = OpGuard()
        val a = g.begin()
        g.begin() // newer start owns the registration
        assertFalse(g.isCurrent(a))
        assertFalse(g.shouldRemoveWhenSuperseded())
    }

    @Test fun startSupersededByTrailingStopRemoves() {
        val g = OpGuard()
        val a = g.begin()
        g.beginStop()
        assertFalse(g.isCurrent(a))
        assertTrue(g.shouldRemoveWhenSuperseded())
    }

    @Test fun stopThenNewStartMustNotRemoveNewRegistration() {
        val g = OpGuard()
        val old = g.begin()
        g.beginStop()
        g.begin()
        assertFalse(g.isCurrent(old))
        assertFalse(g.shouldRemoveWhenSuperseded())
    }

    @Test fun latestOperationIsCurrent() {
        val g = OpGuard()
        g.begin()
        assertTrue(g.isCurrent(g.begin()))
    }
}
