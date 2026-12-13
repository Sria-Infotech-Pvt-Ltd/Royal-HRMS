package com.sriainfotech.geoattendance.geofence

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import com.google.android.gms.location.Geofence
import com.google.android.gms.location.GeofencingEvent

/** Receives native geofence transitions even when the Flutter UI/process is not running. */
class GeofenceReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val receivedAt = System.currentTimeMillis()
        val event = GeofencingEvent.fromIntent(intent) ?: return
        val manager = GeofenceManager(context)
        if (event.hasError()) {
            val store = manager.store()
            store.setLastError("Geofence error code ${event.errorCode}")
            // GEOFENCE_NOT_AVAILABLE (1000) and any other error: Play Services may have dropped the registration.
            // Persist that so the next resume/restore re-registers instead of trusting the `registered` flag.
            store.setRegistered(false)
            manager.markRegistrationSuspect("GEOFENCE_ERROR_${event.errorCode}")
            return
        }
        // Ignore delayed transitions of a previous office configuration (different generation).
        val ids = event.triggeringGeofences?.map { it.requestId }
        if (!GeofenceProcessor.isCurrent(ids, manager.store().generation())) return
        val state = when (event.geofenceTransition) {
            Geofence.GEOFENCE_TRANSITION_ENTER -> Presence.INSIDE
            Geofence.GEOFENCE_TRANSITION_EXIT -> Presence.OUTSIDE
            else -> return
        }
        manager.processBoundary(state, event.triggeringLocation, manager.store().generation(), receivedAt)
    }

    companion object {
        const val ACTION = "com.sriainfotech.geoattendance.GEOFENCE_EVENT"
    }
}
