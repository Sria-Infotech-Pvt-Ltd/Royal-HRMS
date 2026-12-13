package com.sriainfotech.geoattendance.geofence

import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.net.InetAddress
import java.net.ServerSocket

/** A minimal HTTP/1.1 fake (the JDK HttpServer is not on the Android unit-test classpath). */
class TinyHttp(private val handler: (path: String, auth: String?) -> Triple<Int, Map<String, String>, ByteArray>) {
    private val socket = ServerSocket(0, 10, InetAddress.getByName("127.0.0.1"))
    val port get() = socket.localPort
    val seen = java.util.concurrent.CopyOnWriteArrayList<Pair<String, String?>>()
    private val thread = Thread {
        while (!socket.isClosed) {
            try {
                val c = socket.accept()
                c.soTimeout = 3000
                val reader = c.getInputStream().bufferedReader()
                val line = reader.readLine() ?: continue
                var auth: String? = null
                while (true) { val h = reader.readLine() ?: break; if (h.isEmpty()) break; if (h.startsWith("Authorization:", true)) auth = h.substringAfter(":").trim() }
                val path = line.split(" ")[1]
                seen += path to auth
                val (status, headers, body) = handler(path, auth)
                val out = c.getOutputStream()
                val head = buildString {
                    append("HTTP/1.1 $status X\r\nContent-Length: ${body.size}\r\nConnection: close\r\n")
                    headers.forEach { (k, v) -> append("$k: $v\r\n") }
                    append("\r\n")
                }
                out.write(head.toByteArray()); out.write(body); out.flush(); c.close()
            } catch (e: Exception) { /* closed */ }
        }
    }.also { it.isDaemon = true; it.start() }
    fun stop() = socket.close()
}

private fun ok(body: String) = Triple(200, emptyMap<String, String>(), body.toByteArray())
private fun status(code: Int) = Triple(code, emptyMap<String, String>(), ByteArray(0))

class RestReaderSecurityTest {
    private val reader = RestEmployeeProfileReader(timeoutMs = 2000)
    private val servers = mutableListOf<TinyHttp>()
    private fun serve(h: (String, String?) -> Triple<Int, Map<String, String>, ByteArray>) = TinyHttp(h).also { servers += it }
    @After fun stop() { servers.forEach { it.stop() } }

    @Test fun productionUsesHttpsOnTheFirestoreHostOnly() {
        val url = reader.url(PROD, "uid-1")!!
        assertEquals("https", url.protocol); assertEquals("firestore.googleapis.com", url.host)
        assertEquals("/v1/projects/geo-attendance-cfff0/databases/(default)/documents/users/uid-1", url.path)
    }

    @Test fun emulatorRoutingIsExplicitAndLocalToTheConfiguredHostAndPort() {
        val url = reader.url(EMU, "uid-1")!!
        assertEquals("http", url.protocol); assertEquals("127.0.0.1", url.host); assertEquals(18080, url.port)
        assertTrue(url.path.contains("/projects/demo-geo-attendance/"))
    }

    @Test fun anUnsafeUidCannotChangeThePathOrQuery() {
        for (bad in listOf("a/b", "../x", "a?b=1", "a#b", "a\\b", "", "x".repeat(129), "a\nb")) {
            assertNull("'$bad'", reader.url(EMU, bad))
        }
        val encoded = reader.url(EMU, "a b%c")!!
        assertTrue(encoded.path.endsWith("/users/a%20b%25c"))
        assertNull(encoded.query)
    }

    @Test fun redirectsAreNeverFollowedSoTheAuthorizationHeaderCannotLeak() {
        val other = serve { _, _ -> status(200) }
        val srv = serve { _, _ -> Triple(302, mapOf("Location" to "http://127.0.0.1:${other.port}/steal"), ByteArray(0)) }
        val r = reader.read(EMU.copy(emulatorHost = "127.0.0.1", firestorePort = srv.port), "uid-1", "secret-value")
        assertEquals(ProfileResult.Unavailable(SessionFailure.AUTHORIZATION_UNAVAILABLE), r)
        assertTrue("the redirect target was never contacted", other.seen.isEmpty())
    }

    @Test fun oversizedResponsesAndServerErrorsAreSanitizedFailures() {
        val big = serve { _, _ -> Triple(200, emptyMap(), ByteArray(200_000) { 'a'.code.toByte() }) }
        assertEquals(ProfileResult.Unavailable(SessionFailure.NETWORK_UNAVAILABLE),
            reader.read(EMU.copy(emulatorHost = "127.0.0.1", firestorePort = big.port), "uid-1", "t"))
        val err = serve { _, _ -> status(503) }
        assertEquals(ProfileResult.Unavailable(SessionFailure.AUTHORIZATION_UNAVAILABLE),
            reader.read(EMU.copy(emulatorHost = "127.0.0.1", firestorePort = err.port), "uid-1", "t"))
    }

    @Test fun statusCodesMapToTypedResultsAndTheTokenGoesOnlyToTheConfiguredEndpoint() {
        val srv = serve { path, _ ->
            when {
                path.endsWith("/users/ok") -> ok("""{"fields":{"role":{"stringValue":"employee"},"isActive":{"booleanValue":true}}}""")
                path.endsWith("/users/forbidden") -> status(403)
                else -> status(404)
            }
        }
        val cfg = EMU.copy(emulatorHost = "127.0.0.1", firestorePort = srv.port)
        assertEquals(ProfileResult.ActiveEmployee, reader.read(cfg, "ok", "tok"))
        assertEquals(ProfileResult.Denied(SessionFailure.EMPLOYEE_INACTIVE), reader.read(cfg, "forbidden", "tok"))
        assertEquals(ProfileResult.Denied(SessionFailure.PROFILE_MISSING), reader.read(cfg, "missing", "tok"))
        assertTrue(srv.seen.all { it.second == "Bearer tok" })
    }

    @Test fun anUnreachableEndpointIsANetworkFailureNotAFallback() {
        val cfg = EMU.copy(emulatorHost = "127.0.0.1", firestorePort = 1)
        assertEquals(ProfileResult.Unavailable(SessionFailure.NETWORK_UNAVAILABLE), reader.read(cfg, "uid-1", "t"))
    }
}
