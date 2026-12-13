package com.sriainfotech.geoattendance.device

import com.sriainfotech.geoattendance.geofence.DeliveryEvent

/**
 * Signed upload batches, v2 (docs/architecture/device_binding.md section 7.3).
 *
 * signed text = `geo-attendance-ingest-v2\n<uid>\n<fingerprint>\n<sha256hex(canonicalEvents)>`
 * canonicalEvents = events sorted by id ascending, each
 * `id|employeeUid|projectId|environment|officeId|officeConfigVersion|registrationGeneration|type|detectedAtMs|source|
 * classification|monitoringMode|latitude|longitude|accuracyMeters` joined by `\n`:
 * strings verbatim, integers base 10, monitoringMode always `EMPLOYEE` (what the request carries), and each of
 * latitude/longitude/accuracyMeters as the 16 lowercase hex digits of its IEEE-754 binary64 bits (`-` when absent).
 * Bits (not decimal text) because decimal shortest-repr differs between Kotlin and JavaScript. `attempt` is excluded:
 * it changes on every retry of the same immutable event.
 */
object IngestProof {
    const val PREFIX = "geo-attendance-ingest-v2"
    const val VERSION = 2
    const val MONITORING_MODE = "EMPLOYEE"

    fun doubleBitsHex(v: Double): String = "%016x".format(java.lang.Double.doubleToLongBits(v))
    private fun opt(v: Double?): String = if (v == null) "-" else doubleBitsHex(v)

    fun canonicalLine(it: DeliveryEvent): String = listOf(
        it.id, it.employeeUid, it.projectId, it.environment, it.officeId, it.officeConfigVersion.toString(),
        it.registrationGeneration.toString(), it.type, it.detectedAtMs.toString(), it.source, it.classification,
        MONITORING_MODE, opt(it.latitude), opt(it.longitude), opt(it.accuracyMeters),
    ).joinToString("|")

    fun canonicalEvents(events: List<DeliveryEvent>): String = events.sortedBy { it.id }.joinToString("\n") { canonicalLine(it) }

    fun signedText(uid: String, fingerprint: String, events: List<DeliveryEvent>): ByteArray {
        val hash = java.security.MessageDigest.getInstance("SHA-256")
            .digest(canonicalEvents(events).toByteArray(Charsets.UTF_8)).joinToString("") { "%02x".format(it) }
        return listOf(PREFIX, uid, fingerprint, hash).joinToString("\n").toByteArray(Charsets.UTF_8)
    }
}

/** Adds `deviceProof` to an ingest request. Computed per attempt from the batch contents; never creates a key. */
interface DeviceProofSigner {
    /** `{v:2, fingerprint, signature}`, or null when the phone has no usable key (the server decides). Never throws. */
    fun proof(uid: String, events: List<DeliveryEvent>): Map<String, Any?>?
}

class KeystoreDeviceProofSigner(private val identity: DeviceIdentity) : DeviceProofSigner {
    override fun proof(uid: String, events: List<DeliveryEvent>): Map<String, Any?>? = try {
        val fp = identity.existingFingerprint()
        if (fp == null) null else {
            identity.signWithExistingKey(IngestProof.signedText(uid, fp, events))?.let { (f, sig) ->
                mapOf("v" to IngestProof.VERSION, "fingerprint" to f, "signature" to sig)
            }
        }
    } catch (e: Exception) {
        null
    }
}

/** Reads the `dev` developer claim of a Firebase ID token (a JWT) without verifying it (the SDK/server do that). */
object TokenClaims {
    fun devClaim(token: String?): String? = try {
        val parts = token?.split('.')
        if (parts == null || parts.size < 2) null else {
            val std = parts[1].replace('-', '+').replace('_', '/')
            val json = String(DevicePayloads.unb64(std.padEnd((std.length + 3) / 4 * 4, '=')), Charsets.UTF_8)
            val v = org.json.JSONObject(json).opt("dev")
            (v as? String)?.takeIf { it.isNotEmpty() }
        }
    } catch (e: Exception) {
        null
    }
}
