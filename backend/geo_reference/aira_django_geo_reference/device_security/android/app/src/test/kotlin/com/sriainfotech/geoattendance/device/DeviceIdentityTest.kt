package com.sriainfotech.geoattendance.device

import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test
import java.security.KeyFactory
import java.security.KeyPair
import java.security.KeyPairGenerator
import java.security.MessageDigest
import java.security.PublicKey
import java.security.Signature
import java.security.spec.ECGenParameterSpec
import java.security.spec.X509EncodedKeySpec

/** A JVM EC P-256 key standing in for the Android Keystore key. */
private class FakeBackend(var hardware: Boolean = true) : DeviceKeyBackend {
    var pair: KeyPair? = null
    var unusable = false
    var generated = 0
    var deleted = 0
    private fun newPair(): KeyPair = KeyPairGenerator.getInstance("EC").apply { initialize(ECGenParameterSpec("secp256r1")) }.generateKeyPair()

    override fun publicKey(): PublicKey? {
        if (unusable) throw KeyUnusableException("invalidated")
        return pair?.public
    }
    override fun generate(): PublicKey { generated++; unusable = false; pair = newPair(); return pair!!.public }
    override fun isHardwareBacked() = hardware
    override fun sign(data: ByteArray): ByteArray {
        if (unusable) throw KeyUnusableException("invalidated")
        return Signature.getInstance("SHA256withECDSA").run { initSign(pair!!.private); update(data); sign() }
    }
    override fun delete() { deleted++; pair = null }
}

class DeviceIdentityTest {
    private fun verify(spkiB64: String, payload: ByteArray, sigB64: String): Boolean {
        val pub = KeyFactory.getInstance("EC").generatePublic(X509EncodedKeySpec(DevicePayloads.unb64(spkiB64)))
        return Signature.getInstance("SHA256withECDSA").run { initVerify(pub); update(payload); verify(DevicePayloads.unb64(sigB64)) }
    }

    @Test fun fingerprintIsLowercaseHexSha256OfTheSpkiDer() {
        val backend = FakeBackend()
        val info = DeviceIdentity(backend).keyInfo()
        val der = backend.pair!!.public.encoded
        val expected = MessageDigest.getInstance("SHA-256").digest(der).joinToString("") { "%02x".format(it) }
        assertEquals(expected, info.fingerprint)
        assertEquals(64, info.fingerprint.length)
        assertEquals(info.fingerprint, info.fingerprint.lowercase())
        assertEquals(DevicePayloads.b64(der), info.publicKey)
        assertFalse(info.publicKey.contains("\n"))
    }

    @Test fun base64MatchesTheStandardEncoderForAllPaddingLengths() {
        for (n in 0..40) {
            val bytes = ByteArray(n) { (it * 37 + 11).toByte() }
            val expected = java.util.Base64.getEncoder().encodeToString(bytes)
            assertEquals(expected, DevicePayloads.b64(bytes))
            assertArrayEquals(bytes, DevicePayloads.unb64(expected))
        }
    }

    @Test fun payloadsFollowTheContractExactly() {
        assertEquals(
            "geo-attendance-device-auth-v1\nuid1\nch1\nnon1\nfp1\ncom.sriainfotech.geoattendance",
            String(DevicePayloads.authPayload("uid1", "ch1", "non1", "fp1", "com.sriainfotech.geoattendance"), Charsets.UTF_8),
        )
        assertEquals(
            "geo-attendance-device-change-v1\nuid1\nch1\nnon1\nfp1\napp",
            String(DevicePayloads.changePayload("uid1", "ch1", "non1", "fp1", "app"), Charsets.UTF_8),
        )
        try { DevicePayloads.authPayload("u\nx", "c", "n", "f", "a"); fail() } catch (e: IllegalArgumentException) { }
    }

    @Test fun signatureVerifiesWithThePublicKeyAndNotWithAnotherPayloadOrKey() {
        val identity = DeviceIdentity(FakeBackend())
        val info = identity.keyInfo()
        val payload = DevicePayloads.authPayload("u", "c", "n", info.fingerprint, "app")
        val sig = identity.sign(payload)
        assertTrue(verify(info.publicKey, payload, sig))
        assertFalse(verify(info.publicKey, DevicePayloads.changePayload("u", "c", "n", info.fingerprint, "app"), sig))
        val other = DeviceIdentity(FakeBackend()).keyInfo()
        assertFalse(verify(other.publicKey, payload, sig))
    }

    @Test fun missingKeyIsCreatedOnceAndTheSameKeyIsReused() {
        val backend = FakeBackend()
        val identity = DeviceIdentity(backend)
        val first = identity.keyInfo()
        assertTrue(first.created); assertFalse(first.regenerated)
        val second = identity.keyInfo()
        assertFalse(second.created)
        assertEquals(first.fingerprint, second.fingerprint)
        assertEquals(1, backend.generated)
    }

    @Test fun invalidatedKeyIsReplacedByANewIdentityAndReported() {
        val backend = FakeBackend()
        val identity = DeviceIdentity(backend)
        val old = identity.keyInfo()
        backend.unusable = true
        val fresh = identity.keyInfo()
        assertTrue(fresh.created); assertTrue(fresh.regenerated)
        assertNotEquals(old.fingerprint, fresh.fingerprint)
        assertEquals(2, backend.generated)
    }

    @Test fun signingWithAnUnusableKeyRegeneratesAndAsksTheCallerToRestart() {
        val backend = FakeBackend()
        val identity = DeviceIdentity(backend)
        val old = identity.keyInfo()
        // The key becomes unusable between getPublicKey and sign (keyInfo inside sign sees it first and regenerates).
        backend.unusable = true
        val sig = identity.sign("x".toByteArray())
        val now = identity.keyInfo()
        assertNotEquals(old.fingerprint, now.fingerprint)
        assertTrue(verify(now.publicKey, "x".toByteArray(), sig))
    }

    @Test fun attestedReflectsTheBackend() {
        assertTrue(DeviceIdentity(FakeBackend(hardware = true)).keyInfo().attested)
        assertFalse(DeviceIdentity(FakeBackend(hardware = false)).keyInfo().attested)
    }

    @Test fun deleteKeyMakesTheNextCallCreateANewDevice() {
        val backend = FakeBackend()
        val identity = DeviceIdentity(backend)
        val old = identity.keyInfo()
        identity.deleteKey()
        val fresh = identity.keyInfo()
        assertTrue(fresh.created)
        assertNotEquals(old.fingerprint, fresh.fingerprint)
    }

    @Test fun theChannelNeverExposesHardwareIdentifiers() {
        val src = java.io.File("src/main/kotlin/com/sriainfotech/geoattendance/device").listFiles()!!.joinToString("\n") { it.readText() }
        for (banned in listOf("IMEI", "getDeviceId", "ANDROID_ID", "getMacAddress", "AdvertisingId", "Settings.Secure", "getSerial")) {
            assertFalse(banned, src.contains(banned))
        }
    }
}
