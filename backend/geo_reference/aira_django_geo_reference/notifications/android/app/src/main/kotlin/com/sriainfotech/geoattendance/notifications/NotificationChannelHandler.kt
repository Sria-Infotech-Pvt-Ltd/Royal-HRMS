package com.sriainfotech.geoattendance.notifications

import android.content.Context
import io.flutter.plugin.common.MethodChannel

/** MethodChannel 'geo_attendance/notifications': getStatus, openSettings, wasPermissionRequested, markPermissionRequested. */
object NotificationChannelHandler {
    const val NAME = "geo_attendance/notifications"

    fun register(messenger: io.flutter.plugin.common.BinaryMessenger, context: Context) {
        val notifier = AndroidAttendanceNotifier(context)
        val ledger = { NotificationLedger(com.sriainfotech.geoattendance.geofence.SqliteGeofenceStore.database(context.applicationContext)) }
        MethodChannel(messenger, NAME).setMethodCallHandler { call, result ->
            when (call.method) {
                "getStatus" -> {
                    AndroidAttendanceNotifier.ensureChannel(context)
                    val (app, channel) = notifier.channelAndAppEnabled()
                    result.success(mapOf("appEnabled" to app, "channelEnabled" to channel))
                }
                "openSettings" -> try {
                    context.startActivity(notifier.settingsIntent()); result.success(null)
                } catch (e: Exception) {
                    result.error("OPEN_SETTINGS_FAILED", e.message, null)
                }
                // Persisted natively (survives sessions/restarts); never prompt again once true.
                "wasPermissionRequested" -> try {
                    result.success(ledger().permissionRequested())
                } catch (e: Exception) {
                    result.success(true) // unreadable: never cause repeated prompts
                }
                "markPermissionRequested" -> try {
                    ledger().markPermissionRequested(); result.success(null)
                } catch (e: Exception) {
                    result.error("PERSIST_FAILED", e.message, null)
                }
                else -> result.notImplemented()
            }
        }
    }
}
