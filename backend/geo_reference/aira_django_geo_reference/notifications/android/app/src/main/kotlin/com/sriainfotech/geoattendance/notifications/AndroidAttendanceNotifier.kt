package com.sriainfotech.geoattendance.notifications

import android.Manifest
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.provider.Settings
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import com.sriainfotech.geoattendance.R
import com.sriainfotech.geoattendance.geofence.DetectionLatencyLog
import com.sriainfotech.geoattendance.geofence.GeofenceProcessor
import com.sriainfotech.geoattendance.geofence.SqliteGeofenceStore

/** Thin Android adapter: channel, permission checks, posting, settings. Everything else is JVM-tested. */
class AndroidAttendanceNotifier(context: Context) : AttendanceNotifier {
    private val context = context.applicationContext

    override fun canPost(): Boolean {
        if (Build.VERSION.SDK_INT >= 33 &&
            ContextCompat.checkSelfPermission(this.context, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
        ) return false
        return channelAndAppEnabled().let { it.first && it.second }
    }

    /** (appEnabled, channelEnabled) */
    fun channelAndAppEnabled(): Pair<Boolean, Boolean> {
        val app = NotificationManagerCompat.from(context).areNotificationsEnabled()
        val channel = if (Build.VERSION.SDK_INT >= 26) {
            val ch = (context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager).getNotificationChannel(CHANNEL_ID)
            ch == null || ch.importance != NotificationManager.IMPORTANCE_NONE
        } else true
        return app to channel
    }

    override fun post(notificationId: Int, text: NotificationText) {
        ensureChannel(context)
        val launch = context.packageManager.getLaunchIntentForPackage(context.packageName) ?: return
        launch.flags = Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP
        val tap = PendingIntent.getActivity(context, 0, launch, PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        val public = NotificationCompat.Builder(context, CHANNEL_ID)
            .setSmallIcon(R.drawable.ic_stat_attendance).setColor(BRAND).setContentTitle("Geo Attendance")
            .setContentText("Attendance updated").build()
        val n = NotificationCompat.Builder(context, CHANNEL_ID)
            .setSmallIcon(R.drawable.ic_stat_attendance).setColor(BRAND)
            .setContentTitle(text.title).setContentText(text.body)
            .setStyle(NotificationCompat.BigTextStyle().bigText(text.body))
            .setCategory(NotificationCompat.CATEGORY_STATUS)
            .setPriority(NotificationCompat.PRIORITY_HIGH)
            .setDefaults(NotificationCompat.DEFAULT_ALL)
            .setVisibility(NotificationCompat.VISIBILITY_PRIVATE).setPublicVersion(public)
            .setAutoCancel(true).setContentIntent(tap).build()
        @Suppress("MissingPermission") // canPost() verified the permission
        NotificationManagerCompat.from(context).notify(notificationId, n)
    }

    fun settingsIntent(): Intent = Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS)
        .putExtra(Settings.EXTRA_APP_PACKAGE, context.packageName)
        .putExtra(Settings.EXTRA_CHANNEL_ID, CHANNEL_ID)
        .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)

    companion object {
        const val CHANNEL_ID = "attendance_events"
        private const val BRAND = 0xFF1B5E45.toInt()

        /** Idempotent. */
        fun ensureChannel(context: Context) {
            if (Build.VERSION.SDK_INT < 26) return
            val ch = NotificationChannel(CHANNEL_ID, "Attendance updates", NotificationManager.IMPORTANCE_HIGH).apply {
                description = "Check-in, check-out and monitoring updates"
                enableVibration(true)
                lockscreenVisibility = android.app.Notification.VISIBILITY_PRIVATE
            }
            (context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager).createNotificationChannel(ch)
        }

        /** Installs the post-commit hook (process start; also covers receiver/boot-started processes). */
        fun install(context: Context) {
            val app = context.applicationContext
            runCatching { ensureChannel(app) }
            val service = AttendanceNotificationService(
                SqliteGeofenceStore.get(app),
                NotificationLedger(SqliteGeofenceStore.database(app)),
                AndroidAttendanceNotifier(app),
                onShown = { id, at ->
                    DetectionLatencyLog(java.io.File(app.filesDir, DetectionLatencyLog.FILE)).markNotificationShown(id, at)
                },
            )
            GeofenceProcessor.recordedHook = { service.onRecorded(it) }
        }

        /** Remember the office display name sent by Dart with the monitoring config (validated, bounded). */
        fun rememberOfficeName(context: Context, officeId: String?, name: String?) = runCatching {
            val id = officeId?.takeIf { Regex("^[A-Za-z0-9_-]{1,64}$").matches(it) } ?: return@runCatching
            val clean = name?.filter { !it.isISOControl() }?.trim()?.take(80)?.takeIf { it.isNotEmpty() } ?: return@runCatching
            NotificationLedger(SqliteGeofenceStore.database(context.applicationContext)).rememberOfficeName(id, clean)
        }
    }
}
