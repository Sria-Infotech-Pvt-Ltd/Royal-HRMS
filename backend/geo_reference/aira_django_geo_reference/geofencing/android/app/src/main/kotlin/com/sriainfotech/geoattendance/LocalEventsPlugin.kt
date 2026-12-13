package com.sriainfotech.geoattendance

import android.os.Handler
import android.os.Looper
import com.sriainfotech.geoattendance.geofence.LocalEventBus
import io.flutter.plugin.common.BinaryMessenger
import io.flutter.plugin.common.EventChannel

/**
 * Pushes "a local employee event was recorded" to Flutter while Dart listens. The bus subscription exists only while a
 * Dart listener exists; when the engine is not running nothing is pushed (Dart reads the durable snapshot on launch/resume).
 */
object LocalEventsPlugin {
    const val CHANNEL = "geo_attendance/local_events"

    fun register(messenger: BinaryMessenger) {
        val main = Handler(Looper.getMainLooper())
        var remove: (() -> Unit)? = null
        EventChannel(messenger, CHANNEL).setStreamHandler(object : EventChannel.StreamHandler {
            override fun onListen(arguments: Any?, events: EventChannel.EventSink) {
                remove?.invoke()
                remove = LocalEventBus.add { e ->
                    val payload = LocalEventBus.payload(e)
                    main.post { runCatching { events.success(payload) } }
                }
            }

            override fun onCancel(arguments: Any?) {
                remove?.invoke()
                remove = null
            }
        })
    }
}
