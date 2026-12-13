package com.sriainfotech.geoattendance.geofence

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class SchemaV3Test {
    /** A database exactly as Task 7.1 (schema v2) left it, with queued events. */
    private fun v2Db(): JdbcSqlDb {
        val db = JdbcSqlDb()
        GeofenceSchema.V1_CREATE.forEach { db.execute(it) }
        GeofenceSchema.MIGRATE_1_TO_2.forEach { db.execute(it) }
        val s = SqlGeofenceStore(db)
        s.insertEvent(employeeEvent("pending-1", ALICE, at = 1))
        s.insertEvent(employeeEvent("pending-2", BOB, at = 2))
        s.insertEvent(labEvent("lab"))
        s.insertEvent(legacyEvent("legacy"))
        db.execute("UPDATE events SET delivery_attempts = 2 WHERE id='pending-1'")
        s.setGeneration(7); s.setMonitoringEnabled(true)
        return db
    }

    @Test fun upgradeKeepsEveryRecordAndCurrentPendingEventsStayPending() {
        val db = v2Db()
        GeofenceSchema.migrate(db, from = 2)
        val s = SqlGeofenceStore(db)
        assertEquals(4, db.count("events"))
        val states = db.query("SELECT id, delivery_state, delivery_attempts FROM events ORDER BY seq") {
            Triple(it.string(0), it.string(1), it.long(2))
        }
        assertEquals(
            listOf(Triple("pending-1", "PENDING", 2L), Triple("pending-2", "PENDING", 0L), Triple("lab", "NOT_SYNCABLE", 0L), Triple("legacy", "NOT_SYNCABLE", 0L)),
            states,
        )
        assertEquals(7, s.generation())
        assertTrue(s.monitoringEnabled())
        // New delivery columns start empty.
        for (col in listOf("delivery_claim_id", "delivery_claim_expires_at", "delivery_next_attempt_at", "delivery_last_attempt_at", "delivery_failure_code")) {
            assertEquals(col, 0L, db.query("SELECT COUNT(*) FROM events WHERE $col IS NOT NULL") { it.long(0)!! }.single())
        }
    }

    @Test fun upgradedAndFreshDatabasesAreEquivalent() {
        val upgraded = v2Db().also { GeofenceSchema.migrate(it, from = 2) }
        val fresh = JdbcSqlDb().also { GeofenceSchema.migrate(it, from = 0) }
        for (t in listOf("events", "kv", "registrations")) assertEquals(t, fresh.columns(t), upgraded.columns(t))
        fun names(db: JdbcSqlDb, type: String) = db.query("SELECT name FROM sqlite_master WHERE type=? ORDER BY name", listOf(type)) { it.string(0)!! }
        assertEquals(names(fresh, "index"), names(upgraded, "index"))
        assertEquals(names(fresh, "trigger"), names(upgraded, "trigger"))
    }

    @Test fun ownershipImmutabilityAndDeleteGuardsSurviveTheUpgrade() {
        val db = v2Db().also { GeofenceSchema.migrate(it, from = 2) }
        for (sql in listOf(
            "UPDATE events SET employee_uid='x' WHERE id='pending-1'",
            "UPDATE events SET detected_at=99 WHERE id='pending-1'",
            "DELETE FROM events WHERE id='pending-1'",
        )) {
            try { db.execute(sql); throw AssertionError("should be rejected: $sql") } catch (e: java.sql.SQLException) { }
        }
        // ... while queued events can enter the new delivery lifecycle through the queue.
        val q = DeliveryQueue(db)
        assertEquals("pending-1", q.claim(ALICE, 10, 1_000, 10_000, "c")!!.events.single().id)
    }

    @Test fun anUpgradeInsideATransactionIsAllOrNothing() {
        val db = v2Db()
        val before = db.columns("events")
        try {
            db.inTransaction {
                GeofenceSchema.MIGRATE_2_TO_3.take(3).forEach { db.execute(it) }
                throw IllegalStateException("crash mid-migration")
            }
        } catch (_: IllegalStateException) {
        }
        // SQLite DDL is transactional: nothing was half-applied.
        assertEquals(before, db.columns("events"))
        GeofenceSchema.migrate(db, from = 2)
        assertEquals(4, db.count("events"))
    }
}
