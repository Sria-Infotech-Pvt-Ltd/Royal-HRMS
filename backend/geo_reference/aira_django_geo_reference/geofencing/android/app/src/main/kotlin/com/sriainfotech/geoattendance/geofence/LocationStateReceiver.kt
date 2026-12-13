package com.sriainfotech.geoattendance.geofence

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.location.LocationManager
import androidx.core.content.ContextCompat

/**
 * Notices location being switched off/on while the app PROCESS is alive. (LocationManager.PROVIDERS_CHANGED_ACTION and
 * MODE_CHANGED_ACTION are implicit broadcasts: since Android 8 they cannot be declared in the manifest, so this receiver
 * is registered dynamically from Application.onCreate. A process that is dead while location is toggled is NOT woken.)
 *
 * Off  -> persist a "registration may be dropped" marker (no network, no GPS).
 * On   -> if monitoring is enabled and the marker is set, re-register once now (a single addGeofences call).
 */
class LocationStateReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val app = context.applicationContext
        runCatching {
            val manager = GeofenceManager(app)
            if (!manager.store().monitoringEnabled()) return
            if (!manager.locationEnabled()) {
                manager.markRegistrationSuspect("LOCATION_OFF")
            } else {
                manager.restore(reconcile = false)
            }
        }
    }

    companion object {
        fun register(context: Context) {
            val filter = IntentFilter().apply {
                addAction(LocationManager.PROVIDERS_CHANGED_ACTION)
                addAction("android.location.MODE_CHANGED")
            }
            ContextCompat.registerReceiver(context.applicationContext, LocationStateReceiver(), filter, ContextCompat.RECEIVER_NOT_EXPORTED)
        }
    }
}
