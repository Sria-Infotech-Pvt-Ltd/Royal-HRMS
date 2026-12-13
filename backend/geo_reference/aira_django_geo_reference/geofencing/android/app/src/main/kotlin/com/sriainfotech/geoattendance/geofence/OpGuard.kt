package com.sriainfotech.geoattendance.geofence

import java.util.concurrent.atomic.AtomicInteger

/**
 * Orders asynchronous start/stop/restore operations. A callback whose operation was
 * superseded must not touch state; it may only clean up when the *latest* operation is a Stop
 * (otherwise it could delete a newer, valid registration).
 */
class OpGuard {
    private val seq = AtomicInteger()
    @Volatile private var stopAt = -1

    fun begin(): Int = seq.incrementAndGet()

    fun beginStop(): Int = seq.incrementAndGet().also { stopAt = it }

    fun isCurrent(op: Int): Boolean = seq.get() == op

    fun shouldRemoveWhenSuperseded(): Boolean = stopAt == seq.get()
}
