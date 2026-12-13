package com.sriainfotech.geoattendance.geofence

import org.json.JSONObject
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL

sealed class ProfileResult {
    data object ActiveEmployee : ProfileResult()
    data class Denied(val reason: SessionFailure) : ProfileResult()
    data class Unavailable(val reason: SessionFailure) : ProfileResult()
}

/** Server-confirmed read of the signed-in user's profile. Never served from a local cache. */
interface EmployeeProfileReader {
    fun read(config: NativeFirebaseConfig, uid: String, idToken: String): ProfileResult
}

object ProfileParser {
    /** 200 body of a Firestore REST document -> decision. Admins and unknown roles are never employees. */
    fun parse(body: String): ProfileResult {
        val fields = try { JSONObject(body).optJSONObject("fields") } catch (e: Exception) { null }
            ?: return ProfileResult.Denied(SessionFailure.PROFILE_MISSING)
        val role = fields.optJSONObject("role")?.optString("stringValue")
        val active = fields.optJSONObject("isActive")?.let { if (it.has("booleanValue")) it.getBoolean("booleanValue") else null }
        return when {
            role == "employee" && active == true -> ProfileResult.ActiveEmployee
            role == "employee" -> ProfileResult.Denied(SessionFailure.EMPLOYEE_INACTIVE)
            role == null || role.isEmpty() -> ProfileResult.Denied(SessionFailure.PROFILE_MISSING)
            else -> ProfileResult.Denied(SessionFailure.UNSUPPORTED_ROLE)
        }
    }
}

/**
 * Reads `users/{uid}` through the Firestore REST endpoint with the user's own ID token, so the SECURITY RULES (not this
 * code) decide whether the read is allowed. Rules cannot tell "no profile" from "inactive" for a denied read, so a 403 is
 * reported as inactive: both block delivery. The ingestion function remains the final authority either way.
 */
class RestEmployeeProfileReader(private val timeoutMs: Int = 15_000) : EmployeeProfileReader {
    /** Builds the project-specific document URL: https for production (never cleartext), http only to the validated emulator host. */
    internal fun url(config: NativeFirebaseConfig, uid: String): URL? {
        // A uid is a single path segment: anything else could redirect the request to another document.
        if (uid.isEmpty() || uid.length > 128 || uid.any { it == '/' || it == '?' || it == '#' || it == '\\' || it.isISOControl() }) return null
        val segment = java.net.URLEncoder.encode(uid, "UTF-8").replace("+", "%20")
        val path = "/v1/projects/${config.projectId}/databases/(default)/documents/users/$segment"
        return if (config.isEmulator) {
            val host = config.emulatorHost ?: return null
            val port = config.firestorePort ?: return null
            URL("http", host, port, path)
        } else {
            URL("https", "firestore.googleapis.com", -1, path)
        }
    }

    override fun read(config: NativeFirebaseConfig, uid: String, idToken: String): ProfileResult {
        val target = url(config, uid) ?: return ProfileResult.Denied(SessionFailure.CONFIG_INVALID)
        val conn = (target.openConnection() as HttpURLConnection)
        return try {
            conn.connectTimeout = timeoutMs; conn.readTimeout = timeoutMs
            // Never follow a redirect: the Authorization header must only ever reach the intended endpoint.
            conn.instanceFollowRedirects = false
            conn.setRequestProperty("Authorization", "Bearer $idToken")
            conn.useCaches = false
            when (val code = conn.responseCode) {
                200 -> ProfileParser.parse(readBounded(conn))
                404 -> ProfileResult.Denied(SessionFailure.PROFILE_MISSING)
                401, 403 -> ProfileResult.Denied(SessionFailure.EMPLOYEE_INACTIVE)
                else -> ProfileResult.Unavailable(SessionFailure.AUTHORIZATION_UNAVAILABLE) // includes 3xx, 429, 5xx
            }
        } catch (e: IOException) {
            ProfileResult.Unavailable(SessionFailure.NETWORK_UNAVAILABLE)
        } finally {
            conn.disconnect()
        }
    }

    private fun readBounded(conn: HttpURLConnection): String {
        val limit = 64 * 1024
        val out = java.io.ByteArrayOutputStream()
        conn.inputStream.use { input ->
            val buf = ByteArray(4096)
            while (true) {
                val n = input.read(buf)
                if (n < 0) break
                out.write(buf, 0, n)
                if (out.size() > limit) throw IOException("response too large")
            }
        }
        return out.toString("UTF-8")
    }
}
