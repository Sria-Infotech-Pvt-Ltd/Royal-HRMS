package com.sriainfotech.geoattendance.notifications

import android.app.Application
import com.sriainfotech.geoattendance.geofence.LocationStateReceiver

class GeoAttendanceApplication : Application() {
    override fun onCreate() {
        super.onCreate()
        runCatching { AndroidAttendanceNotifier.install(this) }
        runCatching { LocationStateReceiver.register(this) }
    }
}
