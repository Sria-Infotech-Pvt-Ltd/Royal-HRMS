package com.sriainfotech.geoattendance.geofence

/**
 * Versioned, non-destructive schema.
 *
 *  v1 (Task 2): `events` (lab events, no ownership) and `kv`.
 *  v3 (Task 7.2): delivery-queue metadata (claim/lease, retry schedule, failure code), a queue index and
 *      delivery-state transition guards. Ownership/detection immutability is untouched.
 *  v2 (Task 7.1): per-event immutable ownership metadata, a delivery state for
 *      the future sync (not implemented yet), a `registrations` table (one row per
 *      native registration generation) and DB-level guards.
 *
 * A fresh install runs v1 then the same v1->v2 migration, so fresh and migrated
 * databases are identical.
 */
object GeofenceSchema {
    const val VERSION = 3

    val V1_CREATE = listOf(
        "CREATE TABLE events(seq INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT NOT NULL UNIQUE, " +
            "type TEXT NOT NULL, detected_at INTEGER NOT NULL, geofence_id TEXT NOT NULL, " +
            "lat REAL, lng REAL, accuracy REAL, source TEXT NOT NULL, classification TEXT NOT NULL)",
        "CREATE TABLE kv(k TEXT PRIMARY KEY, v TEXT)",
    )

    /** Columns that never change after insert. Only the delivery_* columns are mutable. */
    private val IMMUTABLE = listOf(
        "id", "type", "detected_at", "geofence_id", "lat", "lng", "accuracy", "source", "classification",
        "employee_uid", "office_id", "office_config_version", "project_id", "environment",
        "registration_generation", "monitoring_mode",
    )

    val MIGRATE_1_TO_2: List<String> = buildList {
        // Existing rows keep their id/timestamps and become explicitly LEGACY + NOT_SYNCABLE:
        // they have no reliable owner and are never assigned to any employee.
        add("ALTER TABLE events ADD COLUMN employee_uid TEXT")
        add("ALTER TABLE events ADD COLUMN office_id TEXT")
        add("ALTER TABLE events ADD COLUMN office_config_version INTEGER")
        add("ALTER TABLE events ADD COLUMN project_id TEXT")
        add("ALTER TABLE events ADD COLUMN environment TEXT NOT NULL DEFAULT 'legacy'")
        add("ALTER TABLE events ADD COLUMN registration_generation INTEGER")
        add("ALTER TABLE events ADD COLUMN monitoring_mode TEXT NOT NULL DEFAULT 'LEGACY'")
        add("ALTER TABLE events ADD COLUMN delivery_state TEXT NOT NULL DEFAULT 'NOT_SYNCABLE'")
        add("ALTER TABLE events ADD COLUMN delivery_attempts INTEGER NOT NULL DEFAULT 0")
        add("ALTER TABLE events ADD COLUMN delivered_at INTEGER")
        add("CREATE INDEX events_delivery ON events(delivery_state, detected_at)")
        add("CREATE INDEX events_owner ON events(employee_uid, detected_at)")
        add(
            "CREATE TABLE registrations(generation INTEGER PRIMARY KEY, mode TEXT NOT NULL, " +
                "employee_uid TEXT, project_id TEXT, environment TEXT NOT NULL, office_id TEXT, " +
                "office_config_version INTEGER, latitude REAL NOT NULL, longitude REAL NOT NULL, " +
                "radius_meters REAL NOT NULL, timezone TEXT, created_at INTEGER NOT NULL, ended_at INTEGER)",
        )
        // A monitoring configuration persisted by v1 becomes a LEGACY registration (no owner).
        add(
            "INSERT INTO registrations(generation, mode, employee_uid, project_id, environment, office_id, " +
                "office_config_version, latitude, longitude, radius_meters, timezone, created_at, ended_at) " +
                "SELECT COALESCE((SELECT CAST(v AS INTEGER) FROM kv WHERE k='generation'), 0), 'LEGACY', NULL, NULL, " +
                "'legacy', NULL, NULL, CAST((SELECT v FROM kv WHERE k='office_lat') AS REAL), " +
                "CAST((SELECT v FROM kv WHERE k='office_lng') AS REAL), " +
                "CAST((SELECT v FROM kv WHERE k='office_radius') AS REAL), NULL, " +
                "CAST(strftime('%s','now') AS INTEGER) * 1000, NULL " +
                "WHERE EXISTS(SELECT 1 FROM kv WHERE k='office_lat') AND EXISTS(SELECT 1 FROM kv WHERE k='office_lng') " +
                "AND EXISTS(SELECT 1 FROM kv WHERE k='office_radius')",
        )
        val changed = IMMUTABLE.joinToString(" OR ") { "NEW.$it IS NOT OLD.$it" }
        add(
            "CREATE TRIGGER events_immutable BEFORE UPDATE ON events WHEN $changed " +
                "BEGIN SELECT RAISE(ABORT, 'attendance event metadata is immutable'); END",
        )
        add(
            "CREATE TRIGGER events_employee_complete BEFORE INSERT ON events " +
                "WHEN NEW.monitoring_mode = 'EMPLOYEE' AND (NEW.employee_uid IS NULL OR NEW.office_id IS NULL " +
                "OR NEW.office_config_version IS NULL OR NEW.project_id IS NULL OR NEW.registration_generation IS NULL " +
                "OR NEW.delivery_state != 'PENDING') " +
                "BEGIN SELECT RAISE(ABORT, 'employee events need complete ownership metadata'); END",
        )
        add(
            "CREATE TRIGGER events_unowned_stay_unowned BEFORE INSERT ON events " +
                "WHEN NEW.monitoring_mode != 'EMPLOYEE' AND (NEW.employee_uid IS NOT NULL OR NEW.delivery_state != 'NOT_SYNCABLE') " +
                "BEGIN SELECT RAISE(ABORT, 'lab and legacy events cannot carry an employee or be synced'); END",
        )
        add(
            "CREATE TRIGGER events_employee_keep BEFORE DELETE ON events " +
                "WHEN OLD.monitoring_mode = 'EMPLOYEE' AND OLD.delivery_state != 'SYNCED' " +
                "BEGIN SELECT RAISE(ABORT, 'undelivered employee events cannot be deleted'); END",
        )
    }

    /**
     * v3: delivery metadata is kept in separate columns from the immutable event data
     * (`delivered_at` and `delivery_attempts` from v2 are reused for the acknowledgement time and
     * the attempt count). Nothing existing is rewritten: current PENDING events stay PENDING.
     */
    val MIGRATE_2_TO_3: List<String> = listOf(
        "ALTER TABLE events ADD COLUMN delivery_claim_id TEXT",
        "ALTER TABLE events ADD COLUMN delivery_claim_expires_at INTEGER",
        "ALTER TABLE events ADD COLUMN delivery_next_attempt_at INTEGER",
        "ALTER TABLE events ADD COLUMN delivery_last_attempt_at INTEGER",
        "ALTER TABLE events ADD COLUMN delivery_failure_code TEXT",
        // The queue scan: one employee in one project/environment, by state, oldest first.
        "CREATE INDEX events_queue ON events(employee_uid, project_id, environment, delivery_state, " +
            "delivery_next_attempt_at, detected_at, seq) WHERE monitoring_mode = 'EMPLOYEE'",
        "CREATE INDEX events_claims ON events(delivery_claim_expires_at) WHERE delivery_state = 'IN_FLIGHT'",
        "CREATE TRIGGER events_delivery_state_valid BEFORE UPDATE OF delivery_state ON events " +
            "WHEN NEW.delivery_state NOT IN ('PENDING','IN_FLIGHT','RETRY_WAIT','SYNCED','BLOCKED_AUTH','REJECTED','NOT_SYNCABLE') " +
            "BEGIN SELECT RAISE(ABORT, 'unknown delivery state'); END",
        "CREATE TRIGGER events_delivery_unowned_locked BEFORE UPDATE OF delivery_state ON events " +
            "WHEN OLD.monitoring_mode != 'EMPLOYEE' AND NEW.delivery_state != OLD.delivery_state " +
            "BEGIN SELECT RAISE(ABORT, 'lab and legacy events are never delivered'); END",
        "CREATE TRIGGER events_delivery_terminal BEFORE UPDATE OF delivery_state ON events " +
            "WHEN OLD.delivery_state IN ('SYNCED','REJECTED') AND NEW.delivery_state != OLD.delivery_state " +
            "BEGIN SELECT RAISE(ABORT, 'a synced or rejected event cannot change delivery state'); END",
        "CREATE TRIGGER events_delivery_employee_syncable BEFORE UPDATE OF delivery_state ON events " +
            "WHEN OLD.monitoring_mode = 'EMPLOYEE' AND NEW.delivery_state = 'NOT_SYNCABLE' " +
            "BEGIN SELECT RAISE(ABORT, 'an employee event is always syncable'); END",
    )

    /** Applies every step from [from] up to [VERSION] inside one transaction. */
    fun migrate(db: SqlDb, from: Int) = db.inTransaction {
        if (from < 1) V1_CREATE.forEach { db.execute(it) }
        if (from < 2) MIGRATE_1_TO_2.forEach { db.execute(it) }
        if (from < 3) MIGRATE_2_TO_3.forEach { db.execute(it) }
    }
}
