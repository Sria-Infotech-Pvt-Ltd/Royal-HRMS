package com.sriainfotech.geoattendance

import android.content.Context
import android.content.pm.PackageInfo
import android.content.pm.PackageManager
import android.os.Build
import io.flutter.plugin.common.BinaryMessenger
import io.flutter.plugin.common.MethodChannel

/** Reports the installed app version (versionName and versionCode) read from PackageManager. */
object AppInfoPlugin {
    const val CHANNEL = "geo_attendance/app_info"

    fun register(messenger: BinaryMessenger, context: Context) {
        MethodChannel(messenger, CHANNEL).setMethodCallHandler { call, result ->
            if (call.method != "getVersion") {
                result.notImplemented()
                return@setMethodCallHandler
            }
            try {
                val info = packageInfo(context)
                val code = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) info.longVersionCode
                else @Suppress("DEPRECATION") info.versionCode.toLong()
                result.success(mapOf(
                        "versionName" to (info.versionName ?: ""), "versionCode" to code.toString(),
                        // Build facts for the support screen (no identity).
                        "androidRelease" to (Build.VERSION.RELEASE ?: ""), "androidSdk" to Build.VERSION.SDK_INT.toString(),
                    ))
            } catch (e: Exception) {
                result.error("app_info_unavailable", e.message, null)
            }
        }
    }

    private fun packageInfo(context: Context): PackageInfo {
        val pm = context.packageManager
        return if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            pm.getPackageInfo(context.packageName, PackageManager.PackageInfoFlags.of(0))
        } else {
            @Suppress("DEPRECATION") pm.getPackageInfo(context.packageName, 0)
        }
    }
}
