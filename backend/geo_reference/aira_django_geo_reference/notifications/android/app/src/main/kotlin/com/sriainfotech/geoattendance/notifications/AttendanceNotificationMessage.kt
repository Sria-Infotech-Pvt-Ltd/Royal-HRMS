package com.sriainfotech.geoattendance.notifications

import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.TimeZone

data class NotificationText(val title: String, val body: String)

/** Pure text builder (JVM-testable). Never claims server acceptance and never calls an initial presence a check-in. */
object AttendanceNotificationMessage {
    const val DEFAULT_TIMEZONE = "Asia/Kolkata"
    private const val NEUTRAL_OFFICE = "the office"

    fun zone(id: String?): TimeZone {
        val wanted = id?.takeIf { it.isNotBlank() && TimeZone.getAvailableIDs().contains(it) } ?: DEFAULT_TIMEZONE
        return TimeZone.getTimeZone(wanted)
    }

    fun formatTime(ms: Long, tz: TimeZone): String =
        SimpleDateFormat("h:mm a", Locale.US).apply { timeZone = tz }.format(Date(ms))

    /** Office-local calendar day, e.g. 2026-12-04. */
    fun localDay(ms: Long, tz: TimeZone): String =
        SimpleDateFormat("yyyy-MM-dd", Locale.US).apply { timeZone = tz }.format(Date(ms))

    /** Null for classifications that must not notify (reconciliation, lab) or unknown types. */
    fun build(type: String, classification: String, officeName: String?, detectedAtMs: Long, tz: TimeZone): NotificationText? {
        val office = officeName?.takeIf { it.isNotBlank() } ?: NEUTRAL_OFFICE
        val time = formatTime(detectedAtMs, tz)
        return when {
            classification == "INITIAL_PRESENCE" ->
                NotificationText("Attendance monitoring started", "Your presence inside $office has been recorded at $time.")
            classification != "BOUNDARY_TRANSITION" -> null
            type == "CHECK_IN" ->
                NotificationText("Successfully checked in", "You have entered $office. Checked in at $time.")
            type == "CHECK_OUT" ->
                NotificationText("Successfully checked out", "You have left $office. Checked out at $time.")
            else -> null
        }
    }
}
