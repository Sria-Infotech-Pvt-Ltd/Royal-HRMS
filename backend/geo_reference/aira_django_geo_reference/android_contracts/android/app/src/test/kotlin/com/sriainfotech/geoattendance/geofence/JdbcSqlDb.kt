package com.sriainfotech.geoattendance.geofence

import java.sql.Connection
import java.sql.DriverManager
import java.sql.ResultSet

/** Real SQLite (sqlite-jdbc) behind the same [SqlDb] the Android store uses. */
class JdbcSqlDb(private val conn: Connection = DriverManager.getConnection("jdbc:sqlite::memory:")) : SqlDb {
    private var depth = 0

    init {
        conn.autoCommit = true
    }

    private class Row(private val rs: ResultSet) : SqlRow {
        override fun string(i: Int): String? = rs.getString(i + 1)
        override fun long(i: Int): Long? = rs.getLong(i + 1).takeIf { !rs.wasNull() }
        override fun double(i: Int): Double? = rs.getDouble(i + 1).takeIf { !rs.wasNull() }
    }

    override fun execute(sql: String, args: List<Any?>) {
        conn.prepareStatement(sql).use { st ->
            args.forEachIndexed { i, a -> st.setObject(i + 1, a) }
            st.executeUpdate()
        }
    }

    override fun update(sql: String, args: List<Any?>): Int =
        conn.prepareStatement(sql).use { st ->
            args.forEachIndexed { i, a -> st.setObject(i + 1, a) }
            st.executeUpdate()
        }

    override fun <T> query(sql: String, args: List<Any?>, map: (SqlRow) -> T): List<T> =
        conn.prepareStatement(sql).use { st ->
            args.forEachIndexed { i, a -> st.setObject(i + 1, a) }
            st.executeQuery().use { rs -> buildList { while (rs.next()) add(map(Row(rs))) } }
        }

    @Synchronized
    override fun <T> inTransaction(block: () -> T): T {
        if (depth == 0) conn.autoCommit = false
        depth++
        try {
            val r = block()
            depth--
            if (depth == 0) { conn.commit(); conn.autoCommit = true }
            return r
        } catch (t: Throwable) {
            depth--
            if (depth == 0) { conn.rollback(); conn.autoCommit = true }
            throw t
        }
    }

    fun columns(table: String): List<String> =
        query("SELECT name FROM pragma_table_info('$table') ORDER BY cid") { it.string(0)!! }

    fun count(table: String): Long = query("SELECT COUNT(*) FROM $table") { it.long(0)!! }.single()

    /** Builds a database exactly as schema v1 (Task 2) left it. */
    companion object {
        fun v1(): JdbcSqlDb = JdbcSqlDb().also { db -> GeofenceSchema.V1_CREATE.forEach { db.execute(it) } }
    }
}
