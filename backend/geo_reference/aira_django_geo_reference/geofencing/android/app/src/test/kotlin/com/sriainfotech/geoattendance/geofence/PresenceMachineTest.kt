package com.sriainfotech.geoattendance.geofence

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class PresenceMachineTest {
    private fun d(p: Presence, o: Presence, k: ObservationKind = ObservationKind.BOUNDARY) =
        PresenceMachine.decide(p, o, k)

    @Test fun outsideToInsideIsCheckIn() {
        val r = d(Presence.OUTSIDE, Presence.INSIDE)
        assertEquals(EventType.CHECK_IN, r.eventType)
        assertEquals(Classification.BOUNDARY_TRANSITION, r.classification)
        assertEquals(Presence.INSIDE, r.newState)
    }

    @Test fun insideToOutsideIsCheckOut() {
        val r = d(Presence.INSIDE, Presence.OUTSIDE)
        assertEquals(EventType.CHECK_OUT, r.eventType)
        assertEquals(Presence.OUTSIDE, r.newState)
    }

    @Test fun duplicatesIgnored() {
        assertNull(d(Presence.INSIDE, Presence.INSIDE).eventType)
        assertNull(d(Presence.OUTSIDE, Presence.OUTSIDE).eventType)
    }

    @Test fun unknownToInsideBoundaryCallbackIsBoundaryCheckIn() {
        val r = d(Presence.UNKNOWN, Presence.INSIDE)
        assertEquals(EventType.CHECK_IN, r.eventType)
        assertEquals(Classification.BOUNDARY_TRANSITION, r.classification)
        assertEquals(Presence.INSIDE, r.newState)
    }

    @Test fun unknownToOutsideBoundaryCallbackIsRecordedCheckOut() {
        val r = d(Presence.UNKNOWN, Presence.OUTSIDE)
        assertEquals(EventType.CHECK_OUT, r.eventType)
        assertEquals(Classification.BOUNDARY_TRANSITION, r.classification)
        assertEquals(Presence.OUTSIDE, r.newState)
    }

    @Test fun unknownInitialCheckInsideIsInitialPresenceAndOutsideIsSilent() {
        val i = d(Presence.UNKNOWN, Presence.INSIDE, ObservationKind.INITIAL)
        assertEquals(Classification.INITIAL_PRESENCE, i.classification)
        val o = d(Presence.UNKNOWN, Presence.OUTSIDE, ObservationKind.INITIAL)
        assertNull(o.eventType)
        assertEquals(Presence.OUTSIDE, o.newState)
    }

    @Test fun reconcileFromUnknownInsideIsReconciliationOutsideIsSilent() {
        assertEquals(Classification.RECONCILIATION, d(Presence.UNKNOWN, Presence.INSIDE, ObservationKind.RECONCILE).classification)
        assertNull(d(Presence.UNKNOWN, Presence.OUTSIDE, ObservationKind.RECONCILE).eventType)
    }

    @Test fun reconcileDifferentStateBothDirectionsAndSameStateNoEvent() {
        for ((prev, obs, type) in listOf(
            Triple(Presence.OUTSIDE, Presence.INSIDE, EventType.CHECK_IN),
            Triple(Presence.INSIDE, Presence.OUTSIDE, EventType.CHECK_OUT),
        )) {
            val r = d(prev, obs, ObservationKind.RECONCILE)
            assertEquals(type, r.eventType)
            assertEquals(Classification.RECONCILIATION, r.classification)
            assertEquals(obs, r.newState)
        }
        for (p in listOf(Presence.INSIDE, Presence.OUTSIDE)) {
            val r = d(p, p, ObservationKind.RECONCILE)
            assertNull(r.eventType); assertEquals(p, r.newState)
        }
    }

    @Test fun reconcileImpreciseFixChangesNothing() {
        val r = d(Presence.INSIDE, Presence.UNKNOWN, ObservationKind.RECONCILE)
        assertNull(r.eventType); assertEquals(Presence.INSIDE, r.newState)
    }

    @Test fun unknownObservationChangesNothing() {
        val r = d(Presence.INSIDE, Presence.UNKNOWN)
        assertNull(r.eventType)
        assertEquals(Presence.INSIDE, r.newState)
    }

    @Test fun initialKindDiscardsPreviousState() {
        // Restarting monitoring while previously OUTSIDE and now inside: presence discovery.
        val r = d(Presence.OUTSIDE, Presence.INSIDE, ObservationKind.INITIAL)
        assertEquals(Classification.INITIAL_PRESENCE, r.classification)
        // Previously INSIDE and now outside must NOT produce a checkout.
        assertNull(d(Presence.INSIDE, Presence.OUTSIDE, ObservationKind.INITIAL).eventType)
    }

    @Test fun reconcileDisagreementIsLabelled() {
        val r = d(Presence.INSIDE, Presence.OUTSIDE, ObservationKind.RECONCILE)
        assertEquals(EventType.CHECK_OUT, r.eventType)
        assertEquals(Classification.RECONCILIATION, r.classification)
        assertNull(d(Presence.INSIDE, Presence.INSIDE, ObservationKind.RECONCILE).eventType)
    }
}
