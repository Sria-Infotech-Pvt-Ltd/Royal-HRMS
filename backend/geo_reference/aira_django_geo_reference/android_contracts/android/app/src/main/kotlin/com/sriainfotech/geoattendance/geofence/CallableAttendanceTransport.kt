package com.sriainfotech.geoattendance.geofence

import android.content.Context
import com.google.android.gms.tasks.Tasks
import com.google.firebase.FirebaseApp
import com.google.firebase.functions.FirebaseFunctions
import com.google.firebase.functions.FirebaseFunctionsException
import java.util.concurrent.ExecutionException
import java.util.concurrent.TimeUnit
import java.util.concurrent.TimeoutException

/**
 * Activation gate for live (production) attendance uploads. Build-specific and OFF by default: it is true only for a build
 * made with the Gradle property `productionUploads=true` (controlled synthetic cloud testing, owner-approved). Default,
 * debug, release and unit-test builds are disabled. See the production checklist in the docs.
 */
object TransportActivation {
    val PRODUCTION_UPLOADS_ENABLED: Boolean = com.sriainfotech.geoattendance.BuildConfig.PRODUCTION_UPLOADS_ENABLED
}

enum class CallFailure { UNAUTHENTICATED, PERMISSION_DENIED, INVALID_ARGUMENT, OUT_OF_RANGE, RESOURCE_EXHAUSTED, DEVICE_NOT_AUTHORIZED, UNAVAILABLE, DEADLINE_EXCEEDED, INTERNAL, CANCELLED, SESSION_CHANGED, NETWORK, OTHER }

sealed class CallResult {
    data class Ok(val data: Any?) : CallResult()
    data class Failed(val failure: CallFailure) : CallResult()
}

/** The supported Firebase Functions SDK behind a seam (so every mapping is unit-testable). */
interface FunctionsGateway {
    /**
     * Calls `ingestAttendanceEvents` of the INTENDED app/region/endpoint described by [config]. Must return SESSION_CHANGED
     * without sending when the app's signed-in user is no longer [expectedUid].
     */
    fun callIngest(config: NativeFirebaseConfig, expectedUid: String, payload: Map<String, Any?>): CallResult
}

/** Test-only fault seam (debuggable builds only): simulates a lost acknowledgement AFTER the server committed. */
object DebugFaults {
    @Volatile var dropNextAcks = 0

    /** SIMULATED backend outage: calls fail before dispatch (nothing reaches the server). Process-local, debuggable builds only. */
    @Volatile var outage = false
    fun reset() { dropNextAcks = 0; outage = false }
}

/**
 * The real attendance transport: the supported Firebase Functions SDK calls the trusted `ingestAttendanceEvents` callable.
 * The SDK attaches the signed-in user's ID token itself; no token is ever read, stored or logged here. The server stays the
 * final authority (it authenticates the caller, requires an active employee and checks every event's employee/project/env).
 */
class CallableAttendanceTransport(
    private val gateway: FunctionsGateway,
    private val configs: NativeFirebaseConfigStore,
    private val debuggable: Boolean,
    private val productionEnabled: Boolean = TransportActivation.PRODUCTION_UPLOADS_ENABLED,
    /** Device binding: signs each batch with the Keystore key (null in tests / when no key exists). */
    private val proofSigner: com.sriainfotech.geoattendance.device.DeviceProofSigner? = null,
) : AttendanceTransport {

    private fun config(): NativeFirebaseConfig? = (configs.load(debuggable) as? ConfigCheck.Valid)?.config

    /** Emulator config only in debuggable builds; production only when explicitly activated. No config, no transport. */
    override fun isAvailable(): Boolean {
        val c = config() ?: return false
        return if (c.isEmulator) debuggable else productionEnabled
    }

    override fun send(identity: SyncIdentity, session: SessionState.Authorized, events: List<DeliveryEvent>): TransportResponse {
        val config = config() ?: return TransportResponse.Unavailable
        if (!isAvailable()) return TransportResponse.Unavailable
        // The endpoint comes ONLY from the validated persisted config; it must be the identity's project/environment.
        if (config.projectId != identity.projectId || config.environment != identity.environment ||
            session.projectId != identity.projectId || session.environment != identity.environment ||
            session.employeeUid != identity.employeeUid
        ) return TransportResponse.Failed("CONFIG_MISMATCH")
        // Defense in depth: every event must belong to exactly this identity (the queue already scopes by it).
        val foreign = events.filter { it.employeeUid != identity.employeeUid || it.projectId != identity.projectId || it.environment != identity.environment }
        if (foreign.isNotEmpty()) return TransportResponse.Failed("FOREIGN_EVENT")

        val built = AttendanceRequestBuilder.build(events)
        val preset = HashMap<String, EventOutcome>(built.excluded)
        if (built.included.isEmpty()) return TransportResponse.Outcomes(preset)

        if (debuggable && DebugFaults.outage) return TransportResponse.Failed("NETWORK_UNAVAILABLE_SIMULATED")
        // Computed per attempt from this batch's contents; no key means no proof (the server decides).
        val proof = runCatching { proofSigner?.proof(identity.employeeUid, built.included) }.getOrNull()
        val payload = if (proof != null) built.payload + ("deviceProof" to proof) else built.payload
        val result = gateway.callIngest(config, identity.employeeUid, payload)
        val response = when (result) {
            is CallResult.Failed -> mapFailure(result.failure, built.included)
            is CallResult.Ok -> {
                if (debuggable && DebugFaults.dropNextAcks > 0) {
                    DebugFaults.dropNextAcks--
                    TransportResponse.Failed("ACK_LOST_SIMULATED") // the server DID commit; the answer never reaches the queue
                } else AttendanceResponseParser.parse(result.data, built.included)
            }
        }
        return if (response is TransportResponse.Outcomes && preset.isNotEmpty()) TransportResponse.Outcomes(preset + response.byEventId) else response
    }

    companion object {
        const val RATE_LIMIT_MIN_DELAY_MS = 5 * 60 * 1000L

        /** Request-level failures. A timeout/network failure is NEVER proof that the server did not accept the events. */
        fun mapFailure(f: CallFailure, sent: List<DeliveryEvent>): TransportResponse = when (f) {
            CallFailure.UNAUTHENTICATED -> all(sent, EventOutcome.AuthRequired)
            CallFailure.PERMISSION_DENIED -> all(sent, EventOutcome.AuthorizationDenied)
            CallFailure.DEVICE_NOT_AUTHORIZED -> all(sent, EventOutcome.DeviceNotAuthorized)
            CallFailure.RESOURCE_EXHAUSTED -> TransportResponse.Failed("RATE_LIMITED", RATE_LIMIT_MIN_DELAY_MS)
            CallFailure.UNAVAILABLE, CallFailure.NETWORK -> TransportResponse.Failed("NETWORK_UNAVAILABLE")
            CallFailure.DEADLINE_EXCEEDED -> TransportResponse.Failed("TIMEOUT")
            CallFailure.CANCELLED -> TransportResponse.Failed("CANCELLED")
            CallFailure.INTERNAL -> TransportResponse.Failed("SERVER_ERROR")
            CallFailure.SESSION_CHANGED -> TransportResponse.Failed("SESSION_CHANGED")
            // The request itself was malformed or too large: a client/server contract problem, not an event verdict.
            CallFailure.INVALID_ARGUMENT, CallFailure.OUT_OF_RANGE -> TransportResponse.Failed("PROTOCOL_ERROR")
            CallFailure.OTHER -> TransportResponse.Failed("UNEXPECTED_SDK_FAILURE")
        }

        private fun all(sent: List<DeliveryEvent>, o: EventOutcome) = TransportResponse.Outcomes(sent.associate { it.id to o })
    }
}

class SdkFunctionsGateway(private val context: Context, private val timeoutMs: Long = 40_000) : FunctionsGateway {
    override fun callIngest(config: NativeFirebaseConfig, expectedUid: String, payload: Map<String, Any?>): CallResult {
        val app = FirebaseApp.getApps(context).firstOrNull { it.name == config.appName } ?: return CallResult.Failed(CallFailure.OTHER)
        if (app.options.projectId != config.projectId) return CallResult.Failed(CallFailure.OTHER)
        val auth = com.google.firebase.auth.FirebaseAuth.getInstance(app)
        // Last check before dispatch: the SDK attaches whoever is signed in NOW, so it must still be the event owner.
        if (auth.currentUser?.uid != expectedUid) return CallResult.Failed(CallFailure.SESSION_CHANGED)
        return try {
            val functions = FirebaseFunctions.getInstance(app, NativeFirebaseConfig.FUNCTIONS_REGION)
            if (config.isEmulator) functions.useEmulator(config.emulatorHost!!, config.functionsPort!!)
            val callable = functions.getHttpsCallable("ingestAttendanceEvents").withTimeout(timeoutMs - 5_000, TimeUnit.MILLISECONDS)
            CallResult.Ok(Tasks.await(callable.call(payload), timeoutMs, TimeUnit.MILLISECONDS).getData())
        } catch (e: ExecutionException) {
            CallResult.Failed(map(e.cause))
        } catch (e: TimeoutException) {
            CallResult.Failed(CallFailure.DEADLINE_EXCEEDED)
        } catch (e: InterruptedException) {
            Thread.currentThread().interrupt(); CallResult.Failed(CallFailure.CANCELLED)
        } catch (e: Exception) {
            CallResult.Failed(CallFailure.OTHER)
        }
    }

    private fun isDeviceNotAuthorized(details: Any?, message: String?): Boolean =
        DeviceRevocation.isDeviceNotAuthorized(details, message)

    private fun map(t: Throwable?): CallFailure = if (t is FirebaseFunctionsException) {
        when (t.code) {
            FirebaseFunctionsException.Code.UNAUTHENTICATED -> CallFailure.UNAUTHENTICATED
            FirebaseFunctionsException.Code.PERMISSION_DENIED ->
                if (isDeviceNotAuthorized(t.details, t.message)) CallFailure.DEVICE_NOT_AUTHORIZED else CallFailure.PERMISSION_DENIED
            FirebaseFunctionsException.Code.INVALID_ARGUMENT -> CallFailure.INVALID_ARGUMENT
            FirebaseFunctionsException.Code.OUT_OF_RANGE -> CallFailure.OUT_OF_RANGE
            FirebaseFunctionsException.Code.RESOURCE_EXHAUSTED -> CallFailure.RESOURCE_EXHAUSTED
            FirebaseFunctionsException.Code.UNAVAILABLE -> CallFailure.UNAVAILABLE
            FirebaseFunctionsException.Code.DEADLINE_EXCEEDED -> CallFailure.DEADLINE_EXCEEDED
            FirebaseFunctionsException.Code.INTERNAL -> CallFailure.INTERNAL
            FirebaseFunctionsException.Code.CANCELLED -> CallFailure.CANCELLED
            else -> CallFailure.OTHER
        }
    } else if (t is java.io.IOException) CallFailure.NETWORK else CallFailure.OTHER
}

/** Recognizes the server's `permission-denied` + reason DEVICE_NOT_AUTHORIZED (details map/string, or the message). */
object DeviceRevocation {
    const val CODE = "DEVICE_NOT_AUTHORIZED"
    fun isDeviceNotAuthorized(details: Any?, message: String?): Boolean =
        (details as? Map<*, *>)?.get("reason") == CODE || details == CODE || message == CODE
}
