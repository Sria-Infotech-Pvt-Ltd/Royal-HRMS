package com.sriainfotech.geoattendance.geofence

/**
 * The real [SyncSessionProvider]: resolves, WITHOUT a Flutter engine, the Firebase user the SDK persisted for the
 * intended app and proves it is exactly the identity the device syncs for.
 *
 * Order: config -> project/environment -> intended named app -> signed-in uid -> SDK token (refreshed by the SDK only
 * when needed) -> server-confirmed employee profile -> epoch/user re-check. Any failure is typed; events are never touched.
 * Nothing is cached between runs: authorization is re-confirmed each time a delivery pass resolves a session.
 */
class NativeSessionProvider(
    private val configs: NativeFirebaseConfigStore,
    private val identities: SyncIdentityStore,
    private val firebase: NativeFirebase,
    private val profiles: EmployeeProfileReader,
    private val debuggable: Boolean,
    private val localDeviceFingerprint: () -> String? = { null },
) : SyncSessionProvider {

    override fun resolve(identity: SyncIdentity): SessionState {
        val epoch = identities.epoch()
        fun invalidated() = identities.epoch() != epoch || identities.current() != identity

        val config = when (val c = configs.load(debuggable)) {
            is ConfigCheck.Valid -> c.config
            is ConfigCheck.Invalid -> return SessionState.Failed(
                if (c.field == "missing") SessionFailure.CONFIG_MISSING else SessionFailure.CONFIG_INVALID,
            )
        }
        if (config.environment != identity.environment) return SessionState.Failed(SessionFailure.ENVIRONMENT_MISMATCH)
        if (config.projectId != identity.projectId) return SessionState.Failed(SessionFailure.PROJECT_MISMATCH)

        val (_, auth) = firebase.open(config) ?: return SessionState.Failed(SessionFailure.INIT_FAILED)
        val uid = auth.currentUid() ?: return SessionState.Failed(SessionFailure.NO_USER)
        if (uid != identity.employeeUid) return SessionState.Failed(SessionFailure.UID_MISMATCH)

        val token = when (val t = auth.idToken(forceRefresh = false)) {
            is TokenResult.Ok -> t.token
            is TokenResult.Failed -> return SessionState.Failed(t.reason)
        }
        if (invalidated()) return SessionState.Failed(SessionFailure.SESSION_INVALIDATED)

        // A device-scoped token (custom-token session) is only valid on the phone whose key it names. No `dev` claim:
        // not decided here (unenforced employees; the server rejects enforced ones).
        val dev = com.sriainfotech.geoattendance.device.TokenClaims.devClaim(token)
        if (dev != null && dev != localDeviceFingerprint()) return SessionState.Failed(SessionFailure.DEVICE_MISMATCH)

        when (val p = profiles.read(config, uid, token)) {
            ProfileResult.ActiveEmployee -> Unit
            is ProfileResult.Denied -> return SessionState.Failed(p.reason)
            is ProfileResult.Unavailable -> return SessionState.Failed(p.reason)
        }
        // Logout / switch / sign-out while the blocking steps ran: this result is stale and must not be used.
        if (invalidated() || auth.currentUid() != uid) return SessionState.Failed(SessionFailure.SESSION_INVALIDATED)

        return SessionState.Authorized(
            uid, config.projectId, config.environment,
            tokenProvider = {
                // Re-read the SDK token at use time; null if the user changed or the SDK cannot supply one.
                if (invalidated() || auth.currentUid() != uid) null
                else (auth.idToken(forceRefresh = false) as? TokenResult.Ok)?.token
            },
            isCurrent = { !invalidated() && auth.currentUid() == uid },
        )
    }
}
