package com.sriainfotech.geoattendance.geofence

object MonitoringMode {
    /** A real, authenticated employee's monitoring. The only mode whose events are attendance records. */
    const val EMPLOYEE = "EMPLOYEE"

    /** The debug Geofence Lab (debuggable builds only). Never attendance. */
    const val LAB = "LAB"

    /** Monitoring persisted before ownership existed (schema v1). Never attendance. */
    const val LEGACY = "LEGACY"
}

object DeliveryState {
    /** Employee event waiting for delivery. */
    const val PENDING = "PENDING"

    /** Temporarily claimed by one sync worker (lease). */
    const val IN_FLIGHT = "IN_FLIGHT"

    /** A recoverable failure; eligible again at `delivery_next_attempt_at`. */
    const val RETRY_WAIT = "RETRY_WAIT"

    /** No matching authorized session (or the server denied authorization). The event is kept. */
    const val BLOCKED_AUTH = "BLOCKED_AUTH"

    /** Permanently rejected by the server; kept for review, never retried or deleted automatically. */
    const val REJECTED = "REJECTED"

    /** Lab and legacy events: never delivered. */
    const val NOT_SYNCABLE = "NOT_SYNCABLE"

    /** Trusted server acknowledgement received. */
    const val SYNCED = "SYNCED"
}

/**
 * Everything the native layer needs to attribute events. Built from the
 * MethodChannel arguments and validated at the native boundary.
 *
 * [officeConfigVersion] (the Firestore office document version) and the native
 * registration generation are different things and are stored separately.
 */
data class MonitoringConfig(
    val mode: String,
    val employeeUid: String?,
    val projectId: String?,
    val environment: String,
    val officeId: String?,
    val officeConfigVersion: Int?,
    val latitude: Double,
    val longitude: Double,
    val radiusMeters: Double,
    val timezone: String?,
) {
    fun office() = OfficeConfig(latitude, longitude, radiusMeters)

    /** Same registration identity: nothing that would change event ownership or geometry. */
    fun sameRegistrationAs(r: RegistrationRecord) =
        mode == r.mode && employeeUid == r.employeeUid && projectId == r.projectId &&
            environment == r.environment && officeId == r.officeId &&
            officeConfigVersion == r.officeConfigVersion &&
            latitude == r.latitude && longitude == r.longitude && radiusMeters == r.radiusMeters &&
            timezone == r.timezone
}

sealed class ConfigResult {
    data class Ok(val config: MonitoringConfig) : ConfigResult()
    data class Invalid(val message: String) : ConfigResult()
}

object MonitoringConfigValidator {
    private val SAFE_ID = Regex("^[A-Za-z0-9_-]{1,64}$")
    private val EMPLOYEE_ENVIRONMENTS = setOf("production", "emulator")

    private fun finite(d: Double?) = d != null && !d.isNaN() && !d.isInfinite()

    /** Lab configuration: no owner, environment is always `lab`. */
    fun lab(latitude: Double?, longitude: Double?, radiusMeters: Double?): ConfigResult =
        geometry(latitude, longitude, radiusMeters)?.let { ConfigResult.Invalid(it) }
            ?: ConfigResult.Ok(
                MonitoringConfig(MonitoringMode.LAB, null, null, "lab", null, null, latitude!!, longitude!!, radiusMeters!!, null),
            )

    fun employee(
        employeeUid: String?,
        projectId: String?,
        environment: String?,
        officeId: String?,
        officeConfigVersion: Int?,
        latitude: Double?,
        longitude: Double?,
        radiusMeters: Double?,
        timezone: String?,
    ): ConfigResult {
        fun bad(m: String) = ConfigResult.Invalid("INVALID_CONFIG: $m")
        if (employeeUid.isNullOrBlank() || employeeUid.length > 128 || employeeUid.contains('/')) return bad("employeeUid")
        if (projectId.isNullOrBlank() || projectId.length > 64) return bad("projectId")
        if (environment !in EMPLOYEE_ENVIRONMENTS) return bad("environment")
        if (officeId == null || !SAFE_ID.matches(officeId)) return bad("officeId")
        if (officeConfigVersion == null || officeConfigVersion < 1) return bad("officeConfigVersion")
        if (timezone.isNullOrBlank() || timezone.length > 64) return bad("timezone")
        geometry(latitude, longitude, radiusMeters)?.let { return bad(it) }
        return ConfigResult.Ok(
            MonitoringConfig(
                MonitoringMode.EMPLOYEE, employeeUid, projectId, environment!!, officeId, officeConfigVersion,
                latitude!!, longitude!!, radiusMeters!!, timezone,
            ),
        )
    }

    private fun geometry(lat: Double?, lng: Double?, radius: Double?): String? = when {
        !finite(lat) || lat!! < -90 || lat > 90 -> "latitude"
        !finite(lng) || lng!! < -180 || lng > 180 -> "longitude"
        !finite(radius) || radius!! < 50 || radius > 5000 -> "radiusMeters"
        else -> null
    }
}
