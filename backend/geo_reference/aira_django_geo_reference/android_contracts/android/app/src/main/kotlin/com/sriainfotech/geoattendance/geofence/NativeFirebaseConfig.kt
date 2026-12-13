package com.sriainfotech.geoattendance.geofence

/**
 * Non-secret description of which Firebase app the native worker must use. It carries NO credential of any kind. (The emulator API key is the public
 * placeholder the Dart side already uses; the production app is read from google-services.json.)
 */
data class NativeFirebaseConfig(
    val environment: String,
    val appName: String,
    val projectId: String,
    val applicationId: String?,
    val apiKey: String?,
    val emulatorHost: String?,
    val authPort: Int?,
    val firestorePort: Int?,
    val functionsPort: Int? = null,
) {
    val isEmulator get() = environment == ENV_EMULATOR

    companion object {
        const val ENV_PRODUCTION = "production"
        const val ENV_EMULATOR = "emulator"
        const val DEFAULT_APP = "[DEFAULT]"
        const val EMULATOR_APP = "emulator"

        /** The single Cloud Functions region of the project (matches `functions/src/employees/callables.ts`). */
        const val FUNCTIONS_REGION = "asia-south1"
    }
}

sealed class ConfigCheck {
    data class Valid(val config: NativeFirebaseConfig) : ConfigCheck()
    data class Invalid(val field: String) : ConfigCheck()
}

/** Strict validation of the config at the native boundary AND again when it is loaded from storage. */
object NativeFirebaseConfigValidator {
    private val apiKey = Regex("^AIza[\\w-]{35}$")
    private val appId = Regex("^1:\\d{1,20}:android:[0-9a-f]{1,40}$")
    private val projectId = Regex("^[a-z][a-z0-9-]{4,29}$")
    private val host = Regex("^[A-Za-z0-9]([A-Za-z0-9.-]{0,251}[A-Za-z0-9])?$")

    /** [debuggable] false (release): emulator configuration is NEVER accepted. */
    fun validate(raw: NativeFirebaseConfig, debuggable: Boolean): ConfigCheck {
        if (!projectId.matches(raw.projectId.takeIf { it.length <= 30 } ?: return ConfigCheck.Invalid("projectId"))) {
            return ConfigCheck.Invalid("projectId")
        }
        return when (raw.environment) {
            NativeFirebaseConfig.ENV_PRODUCTION -> when {
                raw.appName != NativeFirebaseConfig.DEFAULT_APP -> ConfigCheck.Invalid("appName")
                raw.projectId.startsWith("demo-") -> ConfigCheck.Invalid("projectId")
                raw.emulatorHost != null || raw.authPort != null || raw.firestorePort != null || raw.functionsPort != null -> ConfigCheck.Invalid("emulator")
                else -> ConfigCheck.Valid(raw)
            }
            NativeFirebaseConfig.ENV_EMULATOR -> when {
                !debuggable -> ConfigCheck.Invalid("environment")
                raw.appName != NativeFirebaseConfig.EMULATOR_APP -> ConfigCheck.Invalid("appName")
                !raw.projectId.startsWith("demo-") -> ConfigCheck.Invalid("projectId")
                raw.apiKey == null || !apiKey.matches(raw.apiKey) -> ConfigCheck.Invalid("apiKey")
                raw.applicationId == null || !appId.matches(raw.applicationId) -> ConfigCheck.Invalid("applicationId")
                raw.emulatorHost == null || !host.matches(raw.emulatorHost) -> ConfigCheck.Invalid("emulatorHost")
                raw.authPort == null || raw.authPort !in 1..65535 -> ConfigCheck.Invalid("authPort")
                raw.firestorePort == null || raw.firestorePort !in 1..65535 -> ConfigCheck.Invalid("firestorePort")
                raw.functionsPort == null || raw.functionsPort !in 1..65535 -> ConfigCheck.Invalid("functionsPort")
                else -> ConfigCheck.Valid(raw)
            }
            else -> ConfigCheck.Invalid("environment")
        }
    }
}

/** Persists only the validated non-secret config in the existing native kv table (not backed up). */
class NativeFirebaseConfigStore(private val db: SqlDb) {
    private fun get(k: String) = db.query("SELECT v FROM kv WHERE k = ?", listOf(k)) { it.string(0) }.firstOrNull()
    private fun put(k: String, v: String?) {
        if (v == null) db.execute("DELETE FROM kv WHERE k = ?", listOf(k))
        else db.execute("INSERT OR REPLACE INTO kv(k, v) VALUES(?, ?)", listOf(k, v))
    }

    fun save(c: NativeFirebaseConfig) = db.inTransaction {
        put("nf_env", c.environment); put("nf_app", c.appName); put("nf_project", c.projectId)
        put("nf_appid", c.applicationId); put("nf_key", c.apiKey); put("nf_host", c.emulatorHost)
        put("nf_auth_port", c.authPort?.toString()); put("nf_fs_port", c.firestorePort?.toString())
        put("nf_fn_port", c.functionsPort?.toString())
    }

    fun clear() = db.inTransaction {
        listOf("nf_env", "nf_app", "nf_project", "nf_appid", "nf_key", "nf_host", "nf_auth_port", "nf_fs_port", "nf_fn_port")
            .forEach { put(it, null) }
    }

    /** Loaded values are re-validated: a corrupted or tampered row can never select a Firebase app. */
    fun load(debuggable: Boolean): ConfigCheck {
        val env = get("nf_env") ?: return ConfigCheck.Invalid("missing")
        val raw = NativeFirebaseConfig(
            environment = env, appName = get("nf_app") ?: "", projectId = get("nf_project") ?: "",
            applicationId = get("nf_appid"), apiKey = get("nf_key"), emulatorHost = get("nf_host"),
            authPort = get("nf_auth_port")?.toIntOrNull(), firestorePort = get("nf_fs_port")?.toIntOrNull(),
            functionsPort = get("nf_fn_port")?.toIntOrNull(),
        )
        return NativeFirebaseConfigValidator.validate(raw, debuggable)
    }
}
