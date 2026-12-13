package com.sriainfotech.geoattendance.geofence

/** What to do with the Play Services registration of an already-configured geofence. */
enum class RegistrationAction {
    /** A valid, enabled registration of the same configuration exists: do NOT touch it (no remove, no add). */
    KEEP,

    /** Same generation and configuration, but the system registration may be gone: add it again (presence kept). */
    REREGISTER,

    /** No usable registration or a changed configuration: new generation, presence reset, initial check. */
    NEW_GENERATION,
}

enum class RegistrationReason {
    NO_ACTIVE_REGISTRATION, CONFIG_CHANGED, BOOT_OR_PACKAGE_REPLACED, NOT_REGISTERED, DIRTY_MARKER, STALE, VALID,
}

data class RegistrationInputs(
    val enabled: Boolean,
    val hasActiveRegistration: Boolean,
    val configEqual: Boolean,
    /** The persisted flag. NOT proof that Play Services still holds the geofence. */
    val registered: Boolean,
    /** Persisted "registration may be invalid" marker (failure, precondition failure, location off, GEOFENCE_NOT_AVAILABLE). */
    val dirtyReason: String?,
    /** BOOT_COMPLETED / MY_PACKAGE_REPLACED: Android cleared (or may have cleared) every geofence. */
    val boot: Boolean,
    val lastRegisteredAtMs: Long?,
    val nowMs: Long,
    val presence: Presence,
)

data class RegistrationPlan(
    val action: RegistrationAction,
    val reason: RegistrationReason,
    /** One-shot initial location check (initial presence). Only for a new generation or presence still UNKNOWN. */
    val recoverInitial: Boolean,
)

/**
 * Pure, Android-free decision. Re-adding a geofence with INITIAL_TRIGGER 0 never makes Play Services emit a synthetic
 * ENTER, but it resets the service's own inside/outside state, so a crossing during that window can be missed. A re-add
 * therefore happens ONLY when the registration may really be missing.
 */
object RegistrationDecision {
    /** Conservative bound for silent drops that no signal reveals (e.g. Play Services data cleared while not running). */
    const val REVALIDATE_AFTER_MS = 24 * 60 * 60 * 1000L

    fun decide(i: RegistrationInputs): RegistrationPlan {
        if (!i.enabled || !i.hasActiveRegistration) {
            return RegistrationPlan(RegistrationAction.NEW_GENERATION, RegistrationReason.NO_ACTIVE_REGISTRATION, true)
        }
        if (!i.configEqual) {
            return RegistrationPlan(RegistrationAction.NEW_GENERATION, RegistrationReason.CONFIG_CHANGED, true)
        }
        val recover = i.presence == Presence.UNKNOWN
        val reason = when {
            i.boot -> RegistrationReason.BOOT_OR_PACKAGE_REPLACED
            !i.registered -> RegistrationReason.NOT_REGISTERED
            i.dirtyReason != null -> RegistrationReason.DIRTY_MARKER
            i.lastRegisteredAtMs == null || i.nowMs - i.lastRegisteredAtMs >= REVALIDATE_AFTER_MS -> RegistrationReason.STALE
            else -> RegistrationReason.VALID
        }
        val action = if (reason == RegistrationReason.VALID) RegistrationAction.KEEP else RegistrationAction.REREGISTER
        return RegistrationPlan(action, reason, recover)
    }
}

/**
 * Persisted registration health in the existing kv table (no schema change). The dirty marker records that the system
 * registration may be invalid; it is cleared only by a registration that STARTED after the marker was set.
 */
class RegistrationHealth(private val db: SqlDb, private val clock: () -> Long = System::currentTimeMillis) {
    private fun get(k: String) = db.query("SELECT v FROM kv WHERE k=?", listOf(k)) { it.string(0) }.firstOrNull()
    private fun put(k: String, v: String?) {
        if (v == null) db.execute("DELETE FROM kv WHERE k=?", listOf(k))
        else db.execute("INSERT OR REPLACE INTO kv(k, v) VALUES(?, ?)", listOf(k, v))
    }

    fun markDirty(reason: String) = db.inTransaction {
        put("reg_dirty_reason", reason.take(120)); put("reg_dirty_at", clock().toString())
    }

    fun dirtyReason(): String? = get("reg_dirty_reason")
    fun lastRegisteredAtMs(): Long? = get("reg_last_ok_at")?.toLongOrNull()

    /** A registration attempt that began at [startedAtMs] succeeded. A marker set after it began stays set. */
    fun registrationSucceeded(startedAtMs: Long) = db.inTransaction {
        val dirtyAt = get("reg_dirty_at")?.toLongOrNull()
        if (dirtyAt == null || dirtyAt <= startedAtMs) { put("reg_dirty_reason", null); put("reg_dirty_at", null) }
        put("reg_last_ok_at", clock().toString())
    }

    fun clearAll() = db.inTransaction { put("reg_dirty_reason", null); put("reg_dirty_at", null); put("reg_last_ok_at", null) }

    fun now() = clock()
}

/** Debug-only seam guard: the debug boundary harness runs only in a debuggable build with an EMULATOR Firebase config. */
object DebugBoundaryGate {
    fun check(debuggable: Boolean, config: NativeFirebaseConfig?): String? = when {
        !debuggable -> "NOT_ALLOWED: debug only"
        config == null -> "NOT_ALLOWED: no emulator Firebase configuration"
        !config.isEmulator -> "NOT_ALLOWED: emulator configuration required"
        else -> null
    }
}

/**
 * Last KNOWN presence of an employee registration, remembered when that registration ends or is replaced (sign-out/in,
 * permission or location-services toggles, office reload) so that re-creating the SAME registration later the same day does
 * not forget it. Without this, every restart reset presence to UNKNOWN and produced a new INITIAL_PRESENCE check-in even
 * though the employee had been inside all along (server: REPEATED_TRANSITIONS review).
 */
data class PresenceMemo(
    val state: Presence,
    val atMs: Long,
    val employeeUid: String,
    val projectId: String?,
    val environment: String,
    val officeId: String?,
    val latitude: Double,
    val longitude: Double,
    val radiusMeters: Double,
    val timezone: String?,
)

/** Pure rule: may [memo] seed the presence of a NEW generation for [requested]? Never across employee/office/geometry/day. */
object PresenceCarryOver {
    /** An unmonitored gap longer than this is never bridged (the employee could have left and returned unobserved). */
    const val MAX_AGE_MS = 12 * 60 * 60 * 1000L

    private fun dayKey(ms: Long, tz: String?): String {
        val zone = tz?.let { java.util.TimeZone.getTimeZone(it) } ?: java.util.TimeZone.getDefault()
        val c = java.util.Calendar.getInstance(zone)
        c.timeInMillis = ms
        return "${c.get(java.util.Calendar.YEAR)}-${c.get(java.util.Calendar.DAY_OF_YEAR)}"
    }

    fun decide(memo: PresenceMemo?, requested: MonitoringConfig, nowMs: Long): Presence? {
        if (memo == null || memo.state == Presence.UNKNOWN) return null
        if (requested.mode != MonitoringMode.EMPLOYEE) return null
        val age = nowMs - memo.atMs
        val same = memo.employeeUid == requested.employeeUid && memo.projectId == requested.projectId &&
            memo.environment == requested.environment && memo.officeId == requested.officeId &&
            memo.latitude == requested.latitude && memo.longitude == requested.longitude &&
            memo.radiusMeters == requested.radiusMeters && memo.timezone == requested.timezone
        if (!same || age < 0 || age > MAX_AGE_MS) return null
        if (dayKey(memo.atMs, requested.timezone) != dayKey(nowMs, requested.timezone)) return null
        return memo.state
    }
}

/** Persists the [PresenceMemo] in the existing kv table (no schema change). */
class PresenceMemoStore(private val db: SqlDb) {
    private val key = "presence_memo"
    private val sep = '\u001F'

    fun save(m: PresenceMemo) {
        if (m.state == Presence.UNKNOWN) return // never overwrite knowledge with ignorance
        val v = listOf(
            m.state.name, m.atMs, m.employeeUid, m.projectId ?: "", m.environment, m.officeId ?: "",
            m.latitude, m.longitude, m.radiusMeters, m.timezone ?: "",
        ).joinToString(sep.toString())
        db.execute("INSERT OR REPLACE INTO kv(k, v) VALUES(?, ?)", listOf(key, v))
    }

    fun load(): PresenceMemo? {
        val raw = db.query("SELECT v FROM kv WHERE k=?", listOf(key)) { it.string(0) }.firstOrNull() ?: return null
        val p = raw.split(sep)
        if (p.size != 10) return null
        return runCatching {
            PresenceMemo(
                Presence.valueOf(p[0]), p[1].toLong(), p[2], p[3].ifEmpty { null }, p[4], p[5].ifEmpty { null },
                p[6].toDouble(), p[7].toDouble(), p[8].toDouble(), p[9].ifEmpty { null },
            )
        }.getOrNull()
    }

    fun clear() = db.execute("DELETE FROM kv WHERE k=?", listOf(key))

    companion object {
        fun of(r: RegistrationRecord, state: Presence, atMs: Long): PresenceMemo? =
            if (r.mode != MonitoringMode.EMPLOYEE || r.employeeUid == null) null
            else PresenceMemo(
                state, atMs, r.employeeUid, r.projectId, r.environment, r.officeId,
                r.latitude, r.longitude, r.radiusMeters, r.timezone,
            )
    }
}
