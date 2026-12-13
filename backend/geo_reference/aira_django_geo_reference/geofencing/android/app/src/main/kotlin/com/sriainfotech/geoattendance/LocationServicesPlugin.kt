package com.sriainfotech.geoattendance

import android.app.Activity
import android.content.Context
import android.content.Intent
import android.location.LocationManager
import android.provider.Settings
import com.google.android.gms.common.api.ResolvableApiException
import com.google.android.gms.location.LocationRequest
import com.google.android.gms.location.LocationServices
import com.google.android.gms.location.LocationSettingsRequest
import com.google.android.gms.location.Priority
import io.flutter.embedding.engine.plugins.FlutterPlugin
import io.flutter.embedding.engine.plugins.activity.ActivityAware
import io.flutter.embedding.engine.plugins.activity.ActivityPluginBinding
import io.flutter.plugin.common.MethodCall
import io.flutter.plugin.common.MethodChannel
import io.flutter.plugin.common.PluginRegistry

/** Collects callers of one in-flight resolution dialog: a second call joins the pending one (never a second dialog). */
class ResolutionCoordinator<T> {
    private val waiters = mutableListOf<(T) -> Unit>()

    /** Returns true when the caller is the first (and must start the dialog). */
    @Synchronized fun join(cb: (T) -> Unit): Boolean { waiters.add(cb); return waiters.size == 1 }

    fun complete(value: T) {
        val all = synchronized(this) { waiters.toList().also { waiters.clear() } }
        all.forEach { it(value) }
    }
}

/** Native "Turn on location" gateway: MethodChannel `geo_attendance/location_services`. */
class LocationServicesPlugin : FlutterPlugin, ActivityAware, MethodChannel.MethodCallHandler, PluginRegistry.ActivityResultListener {
    private var context: Context? = null
    private var activity: Activity? = null
    private var channel: MethodChannel? = null
    private val pending = ResolutionCoordinator<String>()

    override fun onAttachedToEngine(b: FlutterPlugin.FlutterPluginBinding) {
        context = b.applicationContext
        channel = MethodChannel(b.binaryMessenger, CHANNEL).also { it.setMethodCallHandler(this) }
    }

    override fun onDetachedFromEngine(b: FlutterPlugin.FlutterPluginBinding) {
        channel?.setMethodCallHandler(null); channel = null; context = null
        pending.complete("unavailable")
    }

    override fun onAttachedToActivity(b: ActivityPluginBinding) { activity = b.activity; b.addActivityResultListener(this) }
    override fun onDetachedFromActivityForConfigChanges() { activity = null }
    override fun onReattachedToActivityForConfigChanges(b: ActivityPluginBinding) { activity = b.activity; b.addActivityResultListener(this) }
    override fun onDetachedFromActivity() { activity = null }

    override fun onMethodCall(call: MethodCall, result: MethodChannel.Result) {
        when (call.method) {
            "isEnabled" -> result.success(isEnabled())
            "requestEnable" -> requestEnable(result)
            "openSettings" -> {
                val c = activity ?: context
                if (c == null) { result.success(false); return }
                val i = Intent(Settings.ACTION_LOCATION_SOURCE_SETTINGS).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                result.success(runCatching { c.startActivity(i) }.isSuccess)
            }
            else -> result.notImplemented()
        }
    }

    private fun isEnabled(): Boolean {
        val lm = context?.getSystemService(Context.LOCATION_SERVICE) as? LocationManager ?: return false
        return runCatching {
            lm.isProviderEnabled(LocationManager.GPS_PROVIDER) || lm.isProviderEnabled(LocationManager.NETWORK_PROVIDER)
        }.getOrDefault(false)
    }

    private fun requestEnable(result: MethodChannel.Result) {
        val act = activity
        if (act == null) { result.success("unavailable"); return }
        val first = pending.join { result.success(it) }
        if (!first) return // a dialog is already showing: share its outcome
        val request = LocationRequest.Builder(Priority.PRIORITY_HIGH_ACCURACY, 10_000L).build()
        val settings = LocationSettingsRequest.Builder().addLocationRequest(request).setAlwaysShow(true).build()
        runCatching { LocationServices.getSettingsClient(act).checkLocationSettings(settings) }
            .onFailure { pending.complete("unavailable"); return }
            .getOrThrow()
            .addOnSuccessListener { pending.complete("enabled") } // already satisfied
            .addOnFailureListener { e ->
                if (e is ResolvableApiException) {
                    val ok = runCatching { e.startResolutionForResult(act, REQUEST_CODE) }.isSuccess
                    if (!ok) pending.complete("unavailable")
                } else {
                    pending.complete("unavailable")
                }
            }
    }

    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?): Boolean {
        if (requestCode != REQUEST_CODE) return false
        pending.complete(if (resultCode == Activity.RESULT_OK) "enabled" else "declined")
        return true
    }

    companion object {
        const val CHANNEL = "geo_attendance/location_services"
        const val REQUEST_CODE = 0x6C0C
    }
}
