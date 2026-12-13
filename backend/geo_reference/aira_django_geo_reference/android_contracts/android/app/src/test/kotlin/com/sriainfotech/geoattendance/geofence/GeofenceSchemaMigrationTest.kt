package com.sriainfotech.geoattendance.geofence

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test

class GeofenceSchemaMigrationTest {
    private fun legacyDb(): JdbcSqlDb {
        val db = JdbcSqlDb.v1()
        db.execute(
            "INSERT INTO events(id,type,detected_at,geofence_id,lat,lng,accuracy,source,classification) VALUES(?,?,?,?,?,?,?,?,?)",
            listOf("legacy-1", "CHECK_IN", 1_700_000_000_000L, "test-office", 18.5, 73.8, 12.5, "GEOFENCE_TRANSITION", "BOUNDARY_TRANSITION"),
        )
        db.execute(
            "INSERT INTO events(id,type,detected_at,geofence_id,lat,lng,accuracy,source,classification) VALUES(?,?,?,?,?,?,?,?,?)",
            listOf("legacy-2", "CHECK_OUT", 1_700_000_100_000L, "test-office", null, null, null, "INJECTED_TEST", "INJECTED_TEST"),
        )
        listOf(
            "generation" to "3", "office_lat" to "18.52", "office_lng" to "73.85", "office_radius" to "150.0",
            "monitoring_enabled" to "1", "registered" to "1", "presence" to "INSIDE",
        ).forEach { (k, v) -> db.execute("INSERT INTO kv(k,v) VALUES(?,?)", listOf(k, v)) }
        return db
    }

    private fun failsWith(fragment: String, block: () -> Unit) {
        try {
            block(); fail("expected the database to reject this")
        } catch (e: Exception) {
            assertTrue("unexpected message: ${e.message}", e.message!!.contains(fragment))
        }
    }

    private fun employeeEvent(id: String = "e1", delivery: String = DeliveryState.PENDING) = GeofenceEventRecord(
        id, "CHECK_IN", 1_800_000_000_000L, "test-office", 18.5, 73.8, 5.0, "GEOFENCE_TRANSITION",
        "BOUNDARY_TRANSITION", "uid-A", "main", 4, "geo-proj", "emulator", 7, MonitoringMode.EMPLOYEE, delivery,
    )

    @Test fun migrationPreservesEveryExistingEventAndMarksThemLegacy() {
        val db = legacyDb()
        GeofenceSchema.migrate(db, from = 1)
        val store = SqlGeofenceStore(db)
        val events = store.events(EventScope.UNOWNED).sortedBy { it.id }
        assertEquals(listOf("legacy-1", "legacy-2"), events.map { it.id })
        val a = events[0]
        assertEquals(1_700_000_000_000L, a.detectedAtMs)
        assertEquals(18.5, a.latitude!!, 0.0)
        assertEquals(12.5, a.accuracyMeters!!, 0.0)
        assertEquals("BOUNDARY_TRANSITION", a.classification)
        // Ownership of historical events is unknown and stays unknown.
        events.forEach {
            assertNull(it.employeeUid); assertNull(it.officeId); assertNull(it.officeConfigVersion)
            assertNull(it.projectId); assertNull(it.registrationGeneration)
            assertEquals("legacy", it.environment)
            assertEquals(MonitoringMode.LEGACY, it.monitoringMode)
            assertEquals(DeliveryState.NOT_SYNCABLE, it.deliveryState)
        }
        assertTrue(store.events(EventScope.EMPLOYEE).isEmpty())
        assertEquals(2, db.count("events"))
    }

    @Test fun migrationKeepsTheKeyValueStateAndTurnsTheSavedOfficeIntoALegacyRegistration() {
        val db = legacyDb()
        GeofenceSchema.migrate(db, from = 1)
        val store = SqlGeofenceStore(db)
        assertEquals(3, store.generation())
        assertTrue(store.monitoringEnabled())
        assertEquals(Presence.INSIDE, store.presence())
        val reg = store.registration(3)!!
        assertEquals(MonitoringMode.LEGACY, reg.mode)
        assertNull(reg.employeeUid)
        assertEquals(18.52, reg.latitude, 0.0)
        assertEquals(150.0, reg.radiusMeters, 0.0)
        assertNull(reg.endedAtMs)
    }

    @Test fun anEmptyV1DatabaseMigratesWithoutARegistration() {
        val db = JdbcSqlDb.v1()
        GeofenceSchema.migrate(db, from = 1)
        assertEquals(0, db.count("registrations"))
    }

    @Test fun freshInstallAndMigratedDatabaseHaveTheSameSchema() {
        val fresh = JdbcSqlDb().also { GeofenceSchema.migrate(it, from = 0) }
        val migrated = legacyDb().also { GeofenceSchema.migrate(it, from = 1) }
        for (t in listOf("events", "kv", "registrations")) assertEquals(t, fresh.columns(t), migrated.columns(t))
    }

    @Test fun employeeEventsRoundTripWithAllOwnershipFields() {
        val db = JdbcSqlDb().also { GeofenceSchema.migrate(it, from = 0) }
        val store = SqlGeofenceStore(db)
        store.insertEvent(employeeEvent())
        assertEquals(employeeEvent(), store.events(EventScope.EMPLOYEE).single())
    }

    @Test fun ownershipAndDetectionMetadataAreImmutable() {
        val db = JdbcSqlDb().also { GeofenceSchema.migrate(it, from = 0) }
        SqlGeofenceStore(db).insertEvent(employeeEvent())
        for (col in listOf("employee_uid", "office_id", "office_config_version", "project_id", "environment", "registration_generation", "monitoring_mode", "detected_at", "lat", "type", "id")) {
            val value: Any = if (col.contains("version") || col.contains("generation") || col == "detected_at" || col == "lat") 99 else "other"
            failsWith("immutable") { db.execute("UPDATE events SET $col=? WHERE id='e1'", listOf(value)) }
        }
        // Only the delivery bookkeeping may change.
        db.execute("UPDATE events SET delivery_state='SYNCED', delivery_attempts=2, delivered_at=5 WHERE id='e1'")
        assertEquals(DeliveryState.SYNCED, SqlGeofenceStore(db).events(EventScope.EMPLOYEE).single().deliveryState)
    }

    @Test fun employeeEventsMustCarryCompleteOwnershipAndBePending() {
        val db = JdbcSqlDb().also { GeofenceSchema.migrate(it, from = 0) }
        val store = SqlGeofenceStore(db)
        failsWith("complete ownership") { store.insertEvent(employeeEvent().copy(employeeUid = null)) }
        failsWith("complete ownership") { store.insertEvent(employeeEvent().copy(officeConfigVersion = null)) }
        failsWith("complete ownership") { store.insertEvent(employeeEvent().copy(projectId = null)) }
        failsWith("complete ownership") { store.insertEvent(employeeEvent().copy(registrationGeneration = null)) }
        failsWith("complete ownership") { store.insertEvent(employeeEvent().copy(deliveryState = DeliveryState.NOT_SYNCABLE)) }
        assertEquals(0, db.count("events"))
    }

    @Test fun labAndLegacyEventsCanNeverCarryAnEmployeeOrBeSynced() {
        val db = JdbcSqlDb().also { GeofenceSchema.migrate(it, from = 0) }
        val store = SqlGeofenceStore(db)
        val lab = employeeEvent("lab1").copy(monitoringMode = MonitoringMode.LAB, deliveryState = DeliveryState.NOT_SYNCABLE)
        failsWith("cannot carry an employee") { store.insertEvent(lab) }
        failsWith("cannot carry an employee") {
            store.insertEvent(lab.copy(employeeUid = null, deliveryState = DeliveryState.PENDING))
        }
        store.insertEvent(lab.copy(employeeUid = null, officeId = null, officeConfigVersion = null, projectId = null, registrationGeneration = null, environment = "lab"))
        assertEquals(1, db.count("events"))
    }

    @Test fun undeliveredEmployeeEventsSurviveLabClearAndDirectDeletes() {
        val db = JdbcSqlDb().also { GeofenceSchema.migrate(it, from = 0) }
        val store = SqlGeofenceStore(db)
        store.insertEvent(employeeEvent("keep"))
        store.insertEvent(
            employeeEvent("lab-ev").copy(
                employeeUid = null, officeId = null, officeConfigVersion = null, projectId = null,
                registrationGeneration = null, monitoringMode = MonitoringMode.LAB, deliveryState = DeliveryState.NOT_SYNCABLE, environment = "lab",
            ),
        )
        store.clearUnownedEvents()
        assertEquals(listOf("keep"), store.events(EventScope.EMPLOYEE).map { it.id })
        assertTrue(store.events(EventScope.UNOWNED).isEmpty())
        failsWith("cannot be deleted") { db.execute("DELETE FROM events WHERE id='keep'") }
        db.execute("UPDATE events SET delivery_state='SYNCED' WHERE id='keep'")
        db.execute("DELETE FROM events WHERE id='keep'") // allowed once delivered
        assertEquals(0, db.count("events"))
    }

    @Test fun eventsAreNeverReassignedWhenAnEmployeeStartsMonitoringAfterTheMigration() {
        val db = legacyDb()
        GeofenceSchema.migrate(db, from = 1)
        val store = SqlGeofenceStore(db)
        store.saveRegistration(
            RegistrationRecord(4, MonitoringMode.EMPLOYEE, "uid-A", "p", "emulator", "main", 1, 18.5, 73.8, 150.0, "Asia/Kolkata", 1L),
        )
        store.setGeneration(4)
        val legacy = store.events(EventScope.UNOWNED)
        assertEquals(2, legacy.size)
        assertFalse(legacy.any { it.employeeUid != null })
    }
}
