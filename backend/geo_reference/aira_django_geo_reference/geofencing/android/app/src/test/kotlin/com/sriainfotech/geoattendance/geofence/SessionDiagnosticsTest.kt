package com.sriainfotech.geoattendance.geofence

import org.junit.Assert.*
import org.junit.Test

class SessionDiagnosticsTest {
    private fun fresh(clock: () -> Long = { 1L }): Pair<JdbcSqlDb, SessionDiagnostics> {
        val db = JdbcSqlDb(); GeofenceSchema.migrate(db, 0)
        return db to SessionDiagnostics(db, clock)
    }

    @Test fun appendsAndRoundTripsThroughANewInstance() {
        var t = 100L
        val (db, d) = fresh { t++ }
        d.record("SESSION_ENDED", "session_expired", "AUTH_BLOC")
        d.record("DEVICE_REVOKED", "DEVICE_NOT_AUTHORIZED", "NATIVE_SYNC")
        val read = SessionDiagnostics(db) { 200L }.entries()
        assertEquals(
            listOf(
                DiagnosticEntry(100, "SESSION_ENDED", "session_expired", "AUTH_BLOC"),
                DiagnosticEntry(101, "DEVICE_REVOKED", "DEVICE_NOT_AUTHORIZED", "NATIVE_SYNC"),
            ),
            read,
        )
    }

    @Test fun boundedToLastTwoHundredOldestDropped() {
        var t = 0L
        val (_, d) = fresh { t++ }
        repeat(245) { d.record("MONITORING_STOPPED", "r$it", "COORDINATOR") }
        val e = d.entries()
        assertEquals(200, e.size)
        assertEquals("r45", e.first().reason)
        assertEquals("r244", e.last().reason)
    }

    @Test fun entriesOlderThanFourteenDaysAreDropped() {
        var t = 1_000L
        val (_, d) = fresh { t }
        d.record("BOOT_RECOVERY", "old", "NATIVE_BOOT")
        t += SessionDiagnostics.MAX_AGE_MS + 1
        d.record("SYNC_UPLOAD_ATTEMPTED", "new", "NATIVE_SYNC")
        assertEquals(listOf("new"), d.entries().map { it.reason })
    }

    @Test fun hostileReasonsAreReplacedNeverStored() {
        val (db, d) = fresh()
        val hostile = listOf(
            "person@example.com", "Bearer abc.def", "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.sig", "has space",
            "line\nbreak", "pipe|char", "a".repeat(65), "<script>", "pass=word",
        )
        hostile.forEach { d.record("ACCESS_DENIED", it, "AUTH_BLOC") }
        d.record("ACCESS_DENIED", "", "AUTH_BLOC")
        val e = d.entries()
        assertEquals(hostile.size + 1, e.size)
        e.take(hostile.size).forEach { assertEquals("invalid_reason", it.reason) }
        assertEquals("unspecified", e.last().reason)
        val raw = db.query("SELECT v FROM kv WHERE k=?", listOf(SessionDiagnostics.KEY)) { it.string(0) }.single()!!
        assertFalse(raw.contains("@")); assertFalse(raw.contains("eyJ")); assertFalse(raw.contains("Bearer"))
    }

    @Test fun acceptsMaxLengthAllowedCharset() {
        val ok = "A-z_09/x".repeat(8)
        assertEquals(64, ok.length)
        assertEquals(ok, SessionDiagnostics.sanitizeReason(ok))
    }

    @Test fun unknownKindOrSourceIsIgnoredAndNeverThrows() {
        val (_, d) = fresh()
        d.record("NOPE", "x", "AUTH_BLOC"); d.record("SESSION_ENDED", "x", "ELSEWHERE")
        assertTrue(d.entries().isEmpty())
        // storage failure (no kv table) must not throw
        SessionDiagnostics(JdbcSqlDb()).record("SESSION_ENDED", "x", "AUTH_BLOC")
        assertTrue(SessionDiagnostics(JdbcSqlDb()).entries().isEmpty())
    }

    @Test fun corruptedStoredLinesAreSkipped() {
        val (db, d) = fresh()
        db.execute("INSERT OR REPLACE INTO kv(k,v) VALUES(?,?)", listOf(SessionDiagnostics.KEY, "garbage\n1|SESSION_ENDED|a@b|AUTH_BLOC\n5|SESSION_RESTORED|ok|AUTH_BLOC"))
        assertEquals(1, d.entries().size)
    }
}
