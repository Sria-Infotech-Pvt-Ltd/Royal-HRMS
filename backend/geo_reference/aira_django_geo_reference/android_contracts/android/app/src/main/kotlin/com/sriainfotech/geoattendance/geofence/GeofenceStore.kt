package com.sriainfotech.geoattendance.geofence

import android.content.Context
import android.database.sqlite.SQLiteDatabase
import android.database.sqlite.SQLiteOpenHelper

data class OfficeConfig(val latitude: Double, val longitude: Double, val radiusMeters: Double)

/**
 * One native registration generation: who is monitored, for which office version,
 * in which Firebase project/environment. Events are stamped from this record at
 * detection time, never from "whoever is logged in now".
 */
data class RegistrationRecord(
    val generation: Int,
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
    val createdAtMs: Long,
    val endedAtMs: Long? = null,
)

/** Immutable once inserted (enforced by a database trigger); only delivery_* may change later. */
data class GeofenceEventRecord(
    val id: String,
    val type: String,
    val detectedAtMs: Long,
    val geofenceId: String,
    val latitude: Double?,
    val longitude: Double?,
    val accuracyMeters: Double?,
    val source: String,
    val classification: String,
    val employeeUid: String? = null,
    val officeId: String? = null,
    val officeConfigVersion: Int? = null,
    val projectId: String? = null,
    val environment: String = "legacy",
    val registrationGeneration: Int? = null,
    val monitoringMode: String = MonitoringMode.LEGACY,
    val deliveryState: String = DeliveryState.NOT_SYNCABLE,
    val deliveryAttempts: Int = 0,
)

enum class EventScope {
    /** Real employee attendance events. */
    EMPLOYEE,

    /** Debug-lab and legacy events: never attendance, never synced. */
    UNOWNED,
}

/** Durable storage. All reads/writes inside [transaction] are atomic. */
interface GeofenceStore {
    fun <T> transaction(block: () -> T): T
    fun presence(): Presence
    fun setPresence(p: Presence)
    fun insertEvent(e: GeofenceEventRecord)
    fun events(scope: EventScope): List<GeofenceEventRecord>

    /** Deletes lab and legacy events only; employee events are never removed by the lab. */
    fun clearUnownedEvents()
    fun registration(generation: Int): RegistrationRecord?
    fun saveRegistration(r: RegistrationRecord)
    fun endRegistration(generation: Int, atMs: Long)
    fun office(): OfficeConfig?
    fun setOffice(c: OfficeConfig)
    fun monitoringEnabled(): Boolean
    fun setMonitoringEnabled(v: Boolean)
    fun registered(): Boolean
    fun setRegistered(v: Boolean)
    fun lastError(): String?
    fun setLastError(msg: String?)
    fun generation(): Int
    fun setGeneration(g: Int)
}

/** The whole store logic over [SqlDb] (real SQLite on Android and in JVM tests). */
class SqlGeofenceStore(private val db: SqlDb) : GeofenceStore {
    override fun <T> transaction(block: () -> T): T = db.inTransaction(block)

    private fun get(key: String): String? =
        db.query("SELECT v FROM kv WHERE k=?", listOf(key)) { it.string(0) }.firstOrNull()

    private fun put(key: String, value: String?) {
        if (value == null) db.execute("DELETE FROM kv WHERE k=?", listOf(key))
        else db.execute("INSERT OR REPLACE INTO kv(k, v) VALUES(?, ?)", listOf(key, value))
    }

    override fun presence(): Presence =
        get("presence")?.let { runCatching { Presence.valueOf(it) }.getOrNull() } ?: Presence.UNKNOWN

    override fun setPresence(p: Presence) = put("presence", p.name)

    override fun insertEvent(e: GeofenceEventRecord) = db.execute(
        "INSERT INTO events(id, type, detected_at, geofence_id, lat, lng, accuracy, source, classification, " +
            "employee_uid, office_id, office_config_version, project_id, environment, registration_generation, " +
            "monitoring_mode, delivery_state, delivery_attempts) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        listOf(
            e.id, e.type, e.detectedAtMs, e.geofenceId, e.latitude, e.longitude, e.accuracyMeters, e.source,
            e.classification, e.employeeUid, e.officeId, e.officeConfigVersion, e.projectId, e.environment,
            e.registrationGeneration, e.monitoringMode, e.deliveryState, e.deliveryAttempts,
        ),
    )

    override fun events(scope: EventScope): List<GeofenceEventRecord> = db.query(
        "SELECT id, type, detected_at, geofence_id, lat, lng, accuracy, source, classification, employee_uid, " +
            "office_id, office_config_version, project_id, environment, registration_generation, monitoring_mode, " +
            "delivery_state, delivery_attempts FROM events WHERE monitoring_mode " +
            (if (scope == EventScope.EMPLOYEE) "= 'EMPLOYEE'" else "!= 'EMPLOYEE'") +
            " ORDER BY detected_at DESC, seq DESC",
    ) { r ->
        GeofenceEventRecord(
            id = r.string(0)!!, type = r.string(1)!!, detectedAtMs = r.long(2)!!, geofenceId = r.string(3)!!,
            latitude = r.double(4), longitude = r.double(5), accuracyMeters = r.double(6),
            source = r.string(7)!!, classification = r.string(8)!!, employeeUid = r.string(9),
            officeId = r.string(10), officeConfigVersion = r.long(11)?.toInt(), projectId = r.string(12),
            environment = r.string(13)!!, registrationGeneration = r.long(14)?.toInt(),
            monitoringMode = r.string(15)!!, deliveryState = r.string(16)!!, deliveryAttempts = r.long(17)!!.toInt(),
        )
    }

    override fun clearUnownedEvents() = db.execute("DELETE FROM events WHERE monitoring_mode != 'EMPLOYEE'")

    override fun registration(generation: Int): RegistrationRecord? = db.query(
        "SELECT generation, mode, employee_uid, project_id, environment, office_id, office_config_version, " +
            "latitude, longitude, radius_meters, timezone, created_at, ended_at FROM registrations WHERE generation=?",
        listOf(generation),
    ) { r ->
        RegistrationRecord(
            generation = r.long(0)!!.toInt(), mode = r.string(1)!!, employeeUid = r.string(2),
            projectId = r.string(3), environment = r.string(4)!!, officeId = r.string(5),
            officeConfigVersion = r.long(6)?.toInt(), latitude = r.double(7)!!, longitude = r.double(8)!!,
            radiusMeters = r.double(9)!!, timezone = r.string(10), createdAtMs = r.long(11)!!, endedAtMs = r.long(12),
        )
    }.firstOrNull()

    override fun saveRegistration(r: RegistrationRecord) = db.execute(
        "INSERT OR REPLACE INTO registrations(generation, mode, employee_uid, project_id, environment, office_id, " +
            "office_config_version, latitude, longitude, radius_meters, timezone, created_at, ended_at) " +
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
        listOf(
            r.generation, r.mode, r.employeeUid, r.projectId, r.environment, r.officeId, r.officeConfigVersion,
            r.latitude, r.longitude, r.radiusMeters, r.timezone, r.createdAtMs, r.endedAtMs,
        ),
    )

    override fun endRegistration(generation: Int, atMs: Long) = db.execute(
        "UPDATE registrations SET ended_at=? WHERE generation=? AND ended_at IS NULL",
        listOf(atMs, generation),
    )

    override fun office(): OfficeConfig? {
        val lat = get("office_lat")?.toDoubleOrNull() ?: return null
        val lng = get("office_lng")?.toDoubleOrNull() ?: return null
        val r = get("office_radius")?.toDoubleOrNull() ?: return null
        return OfficeConfig(lat, lng, r)
    }

    override fun setOffice(c: OfficeConfig) {
        put("office_lat", c.latitude.toString())
        put("office_lng", c.longitude.toString())
        put("office_radius", c.radiusMeters.toString())
    }

    override fun monitoringEnabled() = get("monitoring_enabled") == "1"
    override fun setMonitoringEnabled(v: Boolean) = put("monitoring_enabled", if (v) "1" else "0")
    override fun registered() = get("registered") == "1"
    override fun setRegistered(v: Boolean) = put("registered", if (v) "1" else "0")
    override fun lastError() = get("last_error")
    override fun setLastError(msg: String?) = put("last_error", msg)
    override fun generation() = get("generation")?.toIntOrNull() ?: 0
    override fun setGeneration(g: Int) = put("generation", g.toString())
}

private class AndroidSqlRow(private val c: android.database.Cursor) : SqlRow {
    override fun string(i: Int) = if (c.isNull(i)) null else c.getString(i)
    override fun long(i: Int) = if (c.isNull(i)) null else c.getLong(i)
    override fun double(i: Int) = if (c.isNull(i)) null else c.getDouble(i)
}

private class AndroidSqlDb(private val dbProvider: () -> SQLiteDatabase) : SqlDb {
    override fun execute(sql: String, args: List<Any?>) = dbProvider().execSQL(sql, args.toTypedArray())

    override fun update(sql: String, args: List<Any?>): Int {
        val st = dbProvider().compileStatement(sql)
        try {
            args.forEachIndexed { i, a ->
                when (a) {
                    null -> st.bindNull(i + 1)
                    is Int -> st.bindLong(i + 1, a.toLong())
                    is Long -> st.bindLong(i + 1, a)
                    is Double -> st.bindDouble(i + 1, a)
                    else -> st.bindString(i + 1, a.toString())
                }
            }
            return st.executeUpdateDelete()
        } finally {
            st.close()
        }
    }

    override fun <T> query(sql: String, args: List<Any?>, map: (SqlRow) -> T): List<T> =
        dbProvider().rawQuery(sql, args.map { it?.toString() }.toTypedArray()).use { c ->
            buildList { while (c.moveToNext()) add(map(AndroidSqlRow(c))) }
        }

    override fun <T> inTransaction(block: () -> T): T {
        val db = dbProvider()
        db.beginTransaction()
        try {
            val r = block()
            db.setTransactionSuccessful()
            return r
        } finally {
            db.endTransaction()
        }
    }
}

/** Android entry point: owns the database file and runs the versioned migrations. */
class SqliteGeofenceStore private constructor(context: Context) :
    SQLiteOpenHelper(context.applicationContext, "geofence_lab.db", null, GeofenceSchema.VERSION) {

    val sql: SqlDb = AndroidSqlDb { writableDatabase }
    val store: GeofenceStore = SqlGeofenceStore(sql)

    // The helper passes its own handle while opening; use it, not writableDatabase (re-entrancy).
    override fun onCreate(db: SQLiteDatabase) = GeofenceSchema.migrate(AndroidSqlDb { db }, 0)

    override fun onUpgrade(db: SQLiteDatabase, oldVersion: Int, newVersion: Int) =
        GeofenceSchema.migrate(AndroidSqlDb { db }, oldVersion)

    companion object {
        @Volatile private var instance: SqliteGeofenceStore? = null

        private fun helper(context: Context): SqliteGeofenceStore =
            instance ?: synchronized(this) {
                instance ?: SqliteGeofenceStore(context).also { instance = it }
            }

        fun get(context: Context): GeofenceStore = helper(context).store

        /** The same database as a SQL surface (the delivery queue shares it; no second database). */
        fun database(context: Context): SqlDb = helper(context).sql
    }
}
