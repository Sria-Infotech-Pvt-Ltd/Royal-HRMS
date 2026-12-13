package com.sriainfotech.geoattendance.geofence

import android.content.Context
import com.google.firebase.FirebaseApp
import com.google.firebase.FirebaseOptions
import com.google.firebase.auth.FirebaseAuth
import com.google.firebase.auth.FirebaseAuthException
import com.google.firebase.auth.FirebaseAuthInvalidUserException
import com.google.firebase.FirebaseNetworkException
import com.google.android.gms.tasks.Tasks
import java.util.concurrent.TimeUnit
import java.util.concurrent.TimeoutException

/** A Firebase app as seen by the provider (no SDK types, so the logic is unit-testable). */
data class AppHandle(val name: String, val projectId: String, val applicationId: String, val apiKey: String)

/** Creates / finds Firebase apps. Never replaces or deletes an existing app (Flutter may be using it). */
interface FirebaseAppFactory {
    fun existing(name: String): AppHandle?

    /** Creates a NEW named app from a validated emulator config. Throws if it already exists. */
    fun create(config: NativeFirebaseConfig): AppHandle
}

sealed class TokenResult {
    data class Ok(val token: String) : TokenResult()
    data class Failed(val reason: SessionFailure) : TokenResult()
}

/** The signed-in user of ONE Firebase app, via the SDK's own persisted session. */
interface AuthSession {
    fun currentUid(): String?
    fun idToken(forceRefresh: Boolean): TokenResult
}

interface AuthGateway {
    /** Points the app's Auth at the emulator (when configured) BEFORE any operation, then returns its session. */
    fun open(app: AppHandle, config: NativeFirebaseConfig): AuthSession
}

/**
 * Idempotent, synchronized native Firebase initialization.
 *
 * - Production: the native default app from google-services.json (the one FlutterFire also uses); only verified.
 * - Emulator: the named app "emulator" with the SAME name and options as the Dart side, so the SDK's persisted
 *   session (keyed by app name + application id) is shared and restored after process death. If Flutter created the
 *   app first it is reused; if native creates it first FlutterFire adopts it (initializeCore lists existing apps).
 * Never the default app in emulator mode; never replaces an existing app; fails closed on any mismatch.
 */
class NativeFirebase(private val factory: FirebaseAppFactory, private val gateway: AuthGateway) {
    private val lock = Any()

    fun open(config: NativeFirebaseConfig): Pair<AppHandle, AuthSession>? = synchronized(lock) {
        val app = try {
            ensureApp(config) ?: return null
        } catch (e: Exception) {
            return null
        }
        val session = try {
            gateway.open(app, config)
        } catch (e: Exception) {
            return null
        }
        app to session
    }

    private fun ensureApp(config: NativeFirebaseConfig): AppHandle? {
        var app = factory.existing(config.appName)
        if (app == null) {
            if (!config.isEmulator) return null // production relies on the app Firebase created from google-services.json
            app = try {
                factory.create(config)
            } catch (e: IllegalStateException) {
                // Lost a race with FlutterFire: adopt the app it just created, but still verify it below.
                factory.existing(config.appName)
            } ?: return null
        }
        if (app.projectId != config.projectId) return null
        if (config.isEmulator && (app.applicationId != config.applicationId || app.apiKey != config.apiKey)) return null
        return app
    }
}

/** Real SDK adapters. Kept thin: all decisions are made in [NativeFirebase] / [NativeSessionProvider]. */
class SdkAppFactory(private val context: Context) : FirebaseAppFactory {
    private fun handle(app: FirebaseApp) = AppHandle(
        app.name, app.options.projectId ?: "", app.options.applicationId, app.options.apiKey,
    )

    override fun existing(name: String): AppHandle? =
        FirebaseApp.getApps(context).firstOrNull { it.name == name }?.let(::handle)
            ?: if (name == NativeFirebaseConfig.DEFAULT_APP) runCatching { FirebaseApp.initializeApp(context) }.getOrNull()?.let(::handle) else null

    override fun create(config: NativeFirebaseConfig): AppHandle {
        val options = FirebaseOptions.Builder()
            .setApiKey(config.apiKey!!).setApplicationId(config.applicationId!!).setProjectId(config.projectId).build()
        return handle(FirebaseApp.initializeApp(context, options, config.appName))
    }
}

class SdkAuthGateway(private val context: Context, private val timeoutMs: Long = 20_000) : AuthGateway {
    override fun open(app: AppHandle, config: NativeFirebaseConfig): AuthSession {
        val firebaseApp = FirebaseApp.getApps(context).first { it.name == app.name }
        val auth = FirebaseAuth.getInstance(firebaseApp)
        // useEmulator only records the per-app endpoint (idempotent); it must precede every network operation.
        if (config.isEmulator) auth.useEmulator(config.emulatorHost!!, config.authPort!!)
        return object : AuthSession {
            override fun currentUid(): String? = auth.currentUser?.uid
            override fun idToken(forceRefresh: Boolean): TokenResult {
                val user = auth.currentUser ?: return TokenResult.Failed(SessionFailure.NO_USER)
                return try {
                    val r = Tasks.await(user.getIdToken(forceRefresh), timeoutMs, TimeUnit.MILLISECONDS)
                    r.token?.let { TokenResult.Ok(it) } ?: TokenResult.Failed(SessionFailure.TOKEN_REFRESH_FAILED)
                } catch (e: java.util.concurrent.ExecutionException) {
                    TokenResult.Failed(mapFailure(e.cause))
                } catch (e: TimeoutException) {
                    TokenResult.Failed(SessionFailure.NETWORK_UNAVAILABLE)
                } catch (e: InterruptedException) {
                    Thread.currentThread().interrupt(); TokenResult.Failed(SessionFailure.SESSION_INVALIDATED)
                }
            }
        }
    }

    private fun mapFailure(t: Throwable?): SessionFailure = when (t) {
        is FirebaseNetworkException -> SessionFailure.NETWORK_UNAVAILABLE
        is FirebaseAuthInvalidUserException -> when (t.errorCode) {
            "ERROR_USER_DISABLED" -> SessionFailure.ACCOUNT_DISABLED
            "ERROR_USER_NOT_FOUND" -> SessionFailure.NO_USER
            "ERROR_USER_TOKEN_EXPIRED", "ERROR_INVALID_USER_TOKEN" -> SessionFailure.AUTH_EXPIRED
            else -> SessionFailure.AUTH_EXPIRED
        }
        is FirebaseAuthException -> SessionFailure.TOKEN_REFRESH_FAILED
        else -> SessionFailure.TOKEN_REFRESH_FAILED
    }
}
