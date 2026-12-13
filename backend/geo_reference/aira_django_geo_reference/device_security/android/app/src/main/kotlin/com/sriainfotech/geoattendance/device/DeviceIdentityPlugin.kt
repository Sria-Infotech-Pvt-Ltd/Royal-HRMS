package com.sriainfotech.geoattendance.device

import android.content.Context
import android.content.pm.PackageManager
import android.os.Build
import com.sriainfotech.geoattendance.geofence.ConfigCheck
import com.sriainfotech.geoattendance.geofence.DebugBoundaryGate
import com.sriainfotech.geoattendance.geofence.SyncComponents
import io.flutter.plugin.common.BinaryMessenger
import io.flutter.plugin.common.MethodChannel

/** Channel `geo_attendance/device_identity`: the Keystore-backed device key (see docs/architecture/device_binding.md). */
object DeviceIdentityPlugin {
    const val CHANNEL = "geo_attendance/device_identity"

    /** The one process-wide identity (channel and background worker share it). */
    val shared: DeviceIdentity by lazy { DeviceIdentity(AndroidKeystoreBackend()) }
    private val identity: DeviceIdentity get() = shared

    fun register(messenger: BinaryMessenger, context: Context) {
        MethodChannel(messenger, CHANNEL).setMethodCallHandler { call, result ->
            // Keystore operations can be slow (StrongBox): never on the UI thread.
            Thread {
                try {
                    val reply: Any? = when (call.method) {
                        "getPublicKey" -> identity.keyInfo().let {
                            mapOf(
                                "publicKey" to it.publicKey, "fingerprint" to it.fingerprint, "attested" to it.attested,
                                "keyCreated" to it.created, "keyRegenerated" to it.regenerated,
                            )
                        }
                        "sign" -> {
                            val payload = call.argument<String>("payload")
                            if (payload.isNullOrEmpty()) throw IllegalArgumentException("payload")
                            mapOf("signature" to identity.sign(payload.toByteArray(Charsets.UTF_8)))
                        }
                        "getMetadata" -> metadata(context)
                        "deleteKey" -> {
                            val debuggable = SyncComponents.debuggable(context)
                            val cfg = (SyncComponents.firebaseConfigs(context).load(debuggable) as? ConfigCheck.Valid)?.config
                            val refusal = DebugBoundaryGate.check(debuggable, cfg)
                            if (refusal != null) {
                                post { result.error("NOT_ALLOWED", refusal, null) }
                                return@Thread
                            }
                            identity.deleteKey()
                            mapOf("ok" to true)
                        }
                        else -> {
                            post { result.notImplemented() }
                            return@Thread
                        }
                    }
                    post { result.success(reply) }
                } catch (e: DeviceKeyChangedException) {
                    post { result.error("key_changed", "The device key was regenerated", null) }
                } catch (e: IllegalArgumentException) {
                    post { result.error("invalid_argument", e.message, null) }
                } catch (e: Exception) {
                    post { result.error("device_identity_unavailable", e.javaClass.simpleName, null) }
                }
            }.start()
        }
    }

    private fun post(block: () -> Unit) = android.os.Handler(android.os.Looper.getMainLooper()).post(block)

    /** Manufacturer, model, Android release and app version. Nothing that identifies the person or the hardware. */
    internal fun metadata(context: Context): Map<String, String> {
        val pm = context.packageManager
        val info = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            pm.getPackageInfo(context.packageName, PackageManager.PackageInfoFlags.of(0))
        } else {
            @Suppress("DEPRECATION") pm.getPackageInfo(context.packageName, 0)
        }
        val code = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) info.longVersionCode
        else @Suppress("DEPRECATION") info.versionCode.toLong()
        return mapOf(
            "manufacturer" to (Build.MANUFACTURER ?: ""),
            "model" to (Build.MODEL ?: ""),
            "androidVersion" to (Build.VERSION.RELEASE ?: ""),
            "appVersion" to "${info.versionName ?: ""}+$code",
        )
    }
}
