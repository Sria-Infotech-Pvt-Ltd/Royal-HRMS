package com.sriainfotech.geoattendance.device

import com.sriainfotech.geoattendance.geofence.*
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.security.KeyFactory
import java.security.KeyPair
import java.security.KeyPairGenerator
import java.security.PublicKey
import java.security.Signature
import java.security.spec.ECGenParameterSpec
import java.security.spec.X509EncodedKeySpec

private class JvmBackend(var pair: KeyPair? = null, var broken: Boolean = false) : DeviceKeyBackend {
    override fun publicKey(): PublicKey? { if (broken) throw KeyUnusableException("x"); return pair?.public }
    override fun generate(): PublicKey {
        pair = KeyPairGenerator.getInstance("EC").apply { initialize(ECGenParameterSpec("secp256r1")) }.generateKeyPair()
        return pair!!.public
    }
    override fun isHardwareBacked() = false
    override fun sign(data: ByteArray): ByteArray {
        if (broken) throw KeyUnusableException("x")
        return Signature.getInstance("SHA256withECDSA").run { initSign(pair!!.private); update(data); sign() }
    }
    override fun delete() { pair = null }
}

private fun dev(id: String, type: String, at: Long) = DeliveryEvent(
    id, "uidA", "main", 4, "demo-geo-attendance", "emulator", 7, type, at, "GEOFENCE_TRANSITION", "BOUNDARY_TRANSITION", 18.5, 73.8, 5.0, 0,
)

class DeviceProofTest {
    // FIXED v2 VECTOR (identical to functions/test/device_crypto.test.ts and docs/architecture/device_binding.md section 7.3).
    private fun vec(id: String, type: String, at: Long, lat: Double?, lon: Double?, acc: Double?) = DeliveryEvent(
        id, "uidVec1", "main", 2, "demo-geo-attendance", "emulator", 3, type, at, "GEOFENCE_TRANSITION", "BOUNDARY_TRANSITION", lat, lon, acc, 3,
    )
    private val vIn = vec("a1f1c3d4-0000-4000-8000-000000000001", "CHECK_IN", 1766000000000, 17.462511, 78.3817, 13.241999626159668)
    private val vOut = vec("b2f1c3d4-0000-4000-8000-000000000002", "CHECK_OUT", 1766000600000, null, null, null)
    private val vectorCanonical =
        "a1f1c3d4-0000-4000-8000-000000000001|uidVec1|demo-geo-attendance|emulator|main|2|3|CHECK_IN|1766000000000|GEOFENCE_TRANSITION|BOUNDARY_TRANSITION|EMPLOYEE|403176671ef30a4e|4053986dc5d63886|402a7be760000000\n" +
        "b2f1c3d4-0000-4000-8000-000000000002|uidVec1|demo-geo-attendance|emulator|main|2|3|CHECK_OUT|1766000600000|GEOFENCE_TRANSITION|BOUNDARY_TRANSITION|EMPLOYEE|-|-|-"
    private val vectorMessage = "geo-attendance-ingest-v2\nuidVec1\nc90784778b3038ef189dcdcdd32bca74657f70c3545b2a1c93261ca340b01d9a\nef837eceb7ba5a06b7bd4d56e0bf4c78ee63ab58a69dfb81e206685a611ab879"
    private val events = listOf(dev("b2e1", "CHECK_OUT", 1700000060000), dev("a1f0", "CHECK_IN", 1700000000000))

    @Test fun canonicalisationMatchesTheSharedV2Vector() {
        assertEquals(vectorCanonical, IngestProof.canonicalEvents(listOf(vOut, vIn)))
        assertEquals(vectorCanonical, IngestProof.canonicalEvents(listOf(vIn, vOut)))
        val fp = "c90784778b3038ef189dcdcdd32bca74657f70c3545b2a1c93261ca340b01d9a"
        assertEquals(vectorMessage, String(IngestProof.signedText("uidVec1", fp, listOf(vOut, vIn)), Charsets.UTF_8))
    }

    @Test fun doublesAreRenderedAsIeeeBitsLikeTheServer() {
        assertEquals("403176671ef30a4e", IngestProof.doubleBitsHex(17.462511))
        assertEquals("402a7be760000000", IngestProof.doubleBitsHex(13.241999626159668))
        assertEquals("402a7be760000000", IngestProof.doubleBitsHex(13.242f.toDouble()))
        assertEquals("0000000000000000", IngestProof.doubleBitsHex(0.0))
        assertEquals("8000000000000000", IngestProof.doubleBitsHex(-0.0))
        assertEquals("3fb999999999999a", IngestProof.doubleBitsHex(0.1))
        assertEquals("c056800000000000", IngestProof.doubleBitsHex(-90.0))
        assertEquals("0000000000000001", IngestProof.doubleBitsHex(java.lang.Double.MIN_VALUE))
    }

    @Test fun everySecurityRelevantFieldChangesTheSignedTextButAttemptDoesNot() {
        fun text(e: DeliveryEvent) = String(IngestProof.signedText("uidVec1", "fp", listOf(e)), Charsets.UTF_8)
        val base = text(vIn)
        val changed = listOf(
            vIn.copy(latitude = 17.462512), vIn.copy(longitude = 78.3818), vIn.copy(accuracyMeters = 1.0), vIn.copy(accuracyMeters = null),
            vIn.copy(latitude = null, longitude = null), vIn.copy(classification = "OUTSIDE_AT_STARTUP"), vIn.copy(source = "STARTUP_RECONCILIATION"),
            vIn.copy(detectedAtMs = vIn.detectedAtMs + 1), vIn.copy(type = "CHECK_OUT"), vIn.copy(projectId = "p"), vIn.copy(environment = "production"),
            vIn.copy(officeId = "x"), vIn.copy(officeConfigVersion = 3), vIn.copy(registrationGeneration = 4), vIn.copy(employeeUid = "u2"), vIn.copy(id = "z"),
        )
        for (c in changed) assertFalse(c.toString(), base == text(c))
        assertEquals("attempt is a retry counter", base, text(vIn.copy(attempt = 99)))
    }

    @Test fun theCanonicalFormMatchesTheRequestTheTransportBuilds() {
        // what is signed is what is sent: same values, monitoringMode EMPLOYEE, doubles identical to the wire values
        val m = AttendanceRequestBuilder.serialize(vIn)!!
        assertEquals("EMPLOYEE", m["monitoringMode"]); assertEquals(IngestProof.MONITORING_MODE, m["monitoringMode"])
        assertEquals(vIn.latitude, m["latitude"]); assertEquals(vIn.accuracyMeters, m["accuracyMeters"])
        assertFalse(AttendanceRequestBuilder.serialize(vOut)!!.containsKey("latitude"))
    }

    @Test fun signatureVerifiesAgainstTheKeyAndIsBoundToTheBatchContent() {
        val backend = JvmBackend()
        val identity = DeviceIdentity(backend)
        val info = identity.keyInfo()
        val proof = KeystoreDeviceProofSigner(identity).proof("uidA", events)!!
        assertEquals(2, proof["v"]); assertEquals(info.fingerprint, proof["fingerprint"])
        val pub = KeyFactory.getInstance("EC").generatePublic(X509EncodedKeySpec(DevicePayloads.unb64(info.publicKey)))
        fun ok(text: ByteArray) = Signature.getInstance("SHA256withECDSA").run {
            initVerify(pub); update(text); verify(DevicePayloads.unb64(proof["signature"] as String))
        }
        assertTrue(ok(IngestProof.signedText("uidA", info.fingerprint, events)))
        assertFalse("another batch", ok(IngestProof.signedText("uidA", info.fingerprint, events.take(1))))
        assertFalse("another uid", ok(IngestProof.signedText("uidB", info.fingerprint, events)))
    }

    @Test fun noKeyMeansNoProofAndNothingIsCreatedOrThrown() {
        val backend = JvmBackend()
        assertNull(KeystoreDeviceProofSigner(DeviceIdentity(backend)).proof("uidA", events))
        assertNull("the worker never creates a key", backend.pair)
        assertNull(KeystoreDeviceProofSigner(DeviceIdentity(JvmBackend(broken = true))).proof("uidA", events))
    }

    @Test fun theTokenDevClaimIsParsed() {
        fun jwt(json: String) = "h." + DevicePayloads.b64(json.toByteArray()).trimEnd('=').replace('+', '-').replace('/', '_') + ".s"
        assertEquals("abc123", TokenClaims.devClaim(jwt("""{"sub":"u","dev":"abc123","dv":2}""")))
        assertNull(TokenClaims.devClaim(jwt("""{"sub":"u"}""")))
        assertNull(TokenClaims.devClaim(jwt("""{"dev":""}""")))
        assertNull(TokenClaims.devClaim("t"))
        assertNull(TokenClaims.devClaim(null))
    }

    @Test fun theTransportAddsTheProofPerAttemptAndOmitsItWithoutAKey() {
        val f = Fixture()
        val configs = NativeFirebaseConfigStore(f.db); configs.save(EMU)
        val gateway = RecordingGateway()
        val session = SessionState.Authorized("uid-alice", ALICE.projectId, ALICE.environment, { "t" })
        val ev = listOf(employeeEvent("a1f0").let {
            DeliveryEvent(it.id, "uid-alice", "main", 4, it.projectId!!, it.environment!!, 7, "CHECK_IN", 1000, "GEOFENCE_TRANSITION", "BOUNDARY_TRANSITION", null, null, null, 0)
        })
        val signer = KeystoreDeviceProofSigner(DeviceIdentity(JvmBackend().also { it.generate() }))
        CallableAttendanceTransport(gateway, configs, true, false, signer).send(ALICE, session, ev)
        val proof = gateway.calls.last().third["deviceProof"] as Map<*, *>
        assertNotNull(proof["signature"]); assertEquals(2, proof["v"])
        CallableAttendanceTransport(gateway, configs, true, false, KeystoreDeviceProofSigner(DeviceIdentity(JvmBackend()))).send(ALICE, session, ev)
        assertFalse(gateway.calls.last().third.containsKey("deviceProof"))
        assertEquals(2, gateway.calls.size)
    }
}
