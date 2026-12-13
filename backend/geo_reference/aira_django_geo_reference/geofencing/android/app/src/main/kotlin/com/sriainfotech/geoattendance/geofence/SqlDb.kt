package com.sriainfotech.geoattendance.geofence

/** A row of a query result (column indexes follow the SELECT list). */
interface SqlRow {
    fun string(i: Int): String?
    fun long(i: Int): Long?
    fun double(i: Int): Double?
}

/**
 * Minimal SQL surface used by the store. The Android implementation wraps
 * SQLiteDatabase; JVM unit tests use a real SQLite engine (sqlite-jdbc), so the
 * schema, migration, triggers and transactions are exercised for real.
 */
interface SqlDb {
    fun execute(sql: String, args: List<Any?> = emptyList())

    /** Like [execute] but returns the number of rows changed (used for atomic claims). */
    fun update(sql: String, args: List<Any?> = emptyList()): Int
    fun <T> query(sql: String, args: List<Any?> = emptyList(), map: (SqlRow) -> T): List<T>

    /** Nested calls join the outer transaction; any exception rolls everything back. */
    fun <T> inTransaction(block: () -> T): T
}
