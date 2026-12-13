package com.sriainfotech.geoattendance.geofence

val ALICE = SyncIdentity("uid-alice", "demo-geo-attendance", "emulator")
val BOB = SyncIdentity("uid-bob", "demo-geo-attendance", "emulator")

fun employeeEvent(
    id: String,
    who: SyncIdentity = ALICE,
    at: Long = 1_000,
    type: String = "CHECK_IN",
) = GeofenceEventRecord(
    id, type, at, "test-office", 18.5, 73.8, 5.0, "GEOFENCE_TRANSITION", "BOUNDARY_TRANSITION",
    who.employeeUid, "main", 4, who.projectId, who.environment, 7, MonitoringMode.EMPLOYEE, DeliveryState.PENDING,
)

fun labEvent(id: String, at: Long = 1_000) = GeofenceEventRecord(
    id, "CHECK_IN", at, "test-office", null, null, null, "INJECTED_TEST", "INJECTED_TEST",
    null, null, null, null, "lab", null, MonitoringMode.LAB, DeliveryState.NOT_SYNCABLE,
)

fun legacyEvent(id: String, at: Long = 1_000) = labEvent(id, at).copy(monitoringMode = MonitoringMode.LEGACY, environment = "legacy")

class Fixture {
    val db = JdbcSqlDb().also { GeofenceSchema.migrate(it, from = 0) }
    val store = SqlGeofenceStore(db)
    val queue = DeliveryQueue(db)
    val identities = SyncIdentityStore(db)

    fun add(vararg e: GeofenceEventRecord) = e.forEach { store.insertEvent(it) }

    fun state(id: String): String = db.query("SELECT delivery_state FROM events WHERE id=?", listOf(id)) { it.string(0)!! }.single()
    fun column(id: String, col: String): String? = db.query("SELECT $col FROM events WHERE id=?", listOf(id)) { it.string(0) }.single()
    fun attempts(id: String) = column(id, "delivery_attempts")!!.toInt()

    /** The immutable detection/ownership columns of every event, for "nothing was altered" checks. */
    fun immutableSnapshot(): List<List<String?>> = db.query(
        "SELECT id,type,detected_at,geofence_id,lat,lng,accuracy,source,classification,employee_uid,office_id," +
            "office_config_version,project_id,environment,registration_generation,monitoring_mode FROM events ORDER BY seq",
    ) { r -> (0..15).map { r.string(it) } }
}
