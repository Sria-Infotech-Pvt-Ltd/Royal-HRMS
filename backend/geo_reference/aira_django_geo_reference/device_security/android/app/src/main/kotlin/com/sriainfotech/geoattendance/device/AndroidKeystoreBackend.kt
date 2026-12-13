package com.sriainfotech.geoattendance.device

import android.os.Build
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyInfo
import android.security.keystore.KeyPermanentlyInvalidatedException
import android.security.keystore.KeyProperties
import android.security.keystore.StrongBoxUnavailableException
import java.security.KeyFactory
import java.security.KeyPairGenerator
import java.security.KeyStore
import java.security.PrivateKey
import java.security.PublicKey
import java.security.Signature
import java.security.UnrecoverableKeyException
import java.security.spec.ECGenParameterSpec

/** Android Keystore EC P-256 key `geo_attendance_device_key_v1`: StrongBox when available, else TEE/software. */
class AndroidKeystoreBackend(private val alias: String = ALIAS) : DeviceKeyBackend {
    private fun store(): KeyStore = KeyStore.getInstance(PROVIDER).apply { load(null) }

    override fun publicKey(): PublicKey? = try {
        val ks = store()
        if (!ks.containsAlias(alias)) null else ks.getCertificate(alias)?.publicKey
            ?: throw KeyUnusableException("no certificate for alias")
    } catch (e: KeyPermanentlyInvalidatedException) {
        throw KeyUnusableException("invalidated", e)
    } catch (e: UnrecoverableKeyException) {
        throw KeyUnusableException("unrecoverable", e)
    }

    override fun generate(): PublicKey {
        runCatching { store().deleteEntry(alias) }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
            try {
                return generate(strongBox = true)
            } catch (e: StrongBoxUnavailableException) {
                // No StrongBox on this phone: fall back to the TEE / software-backed keystore.
            }
        }
        return generate(strongBox = false)
    }

    private fun generate(strongBox: Boolean): PublicKey {
        val spec = KeyGenParameterSpec.Builder(alias, KeyProperties.PURPOSE_SIGN)
            .setAlgorithmParameterSpec(ECGenParameterSpec("secp256r1"))
            .setDigests(KeyProperties.DIGEST_SHA256)
            .setUserAuthenticationRequired(false)
            .apply { if (strongBox && Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) setIsStrongBoxBacked(true) }
            .build()
        val gen = KeyPairGenerator.getInstance(KeyProperties.KEY_ALGORITHM_EC, PROVIDER)
        gen.initialize(spec)
        return gen.generateKeyPair().public
    }

    private fun privateKey(): PrivateKey = try {
        store().getKey(alias, null) as? PrivateKey ?: throw KeyUnusableException("missing private key")
    } catch (e: KeyPermanentlyInvalidatedException) {
        throw KeyUnusableException("invalidated", e)
    } catch (e: UnrecoverableKeyException) {
        throw KeyUnusableException("unrecoverable", e)
    }

    override fun isHardwareBacked(): Boolean = try {
        val key = privateKey()
        val info = KeyFactory.getInstance(key.algorithm, PROVIDER).getKeySpec(key, KeyInfo::class.java)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) info.securityLevel != KeyProperties.SECURITY_LEVEL_SOFTWARE
        else @Suppress("DEPRECATION") info.isInsideSecureHardware
    } catch (e: Exception) {
        false
    }

    override fun sign(data: ByteArray): ByteArray = try {
        val s = Signature.getInstance("SHA256withECDSA")
        s.initSign(privateKey())
        s.update(data)
        s.sign()
    } catch (e: KeyPermanentlyInvalidatedException) {
        throw KeyUnusableException("invalidated", e)
    } catch (e: UnrecoverableKeyException) {
        throw KeyUnusableException("unrecoverable", e)
    }

    override fun delete() {
        runCatching { store().deleteEntry(alias) }
    }

    companion object {
        const val PROVIDER = "AndroidKeyStore"
        const val ALIAS = "geo_attendance_device_key_v1"
    }
}
