package com.sriainfotech.geoattendance.geofence

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent

/** Re-registers geofences (which Android clears on reboot) only if monitoring was enabled. */
class BootReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action != Intent.ACTION_BOOT_COMPLETED &&
            intent.action != Intent.ACTION_MY_PACKAGE_REPLACED
        ) return
        val pending = goAsync()
        runCatching {
            SessionDiagnostics.get(context).record(
                if (intent.action == Intent.ACTION_BOOT_COMPLETED) "BOOT_RECOVERY" else "APP_UPDATE_RECOVERY", "restore_requested", "NATIVE_BOOT",
            )
        }
        // WorkManager persists its own jobs across reboots; this re-poke is deduplicated and cheap.
        runCatching { SyncScheduler(context.applicationContext).enqueue() }
        GeofenceManager(context).restore(reconcile = true) { pending.finish() }
    }
}
