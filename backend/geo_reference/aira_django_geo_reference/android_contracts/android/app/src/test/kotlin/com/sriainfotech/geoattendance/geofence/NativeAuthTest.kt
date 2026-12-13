package com.sriainfotech.geoattendance.geofence

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

internal val EMU = NativeFirebaseConfig(
    "emulator", "emulator", "demo-geo-attendance", "1:000000000000:android:0000000000000000",
    "AIzaSyDemoEmulatorNotARealKey0123456789", "127.0.0.1", 19099, 18080, 15001,
)
internal val PROD = NativeFirebaseConfig("production", "[DEFAULT]", "geo-attendance-cfff0", null, null, null, null, null, null)

class ConfigValidationTest {
    private fun v(c: NativeFirebaseConfig, debuggable: Boolean = true) = NativeFirebaseConfigValidator.validate(c, debuggable)

    @Test fun validEmulatorAndProductionConfigsPass() {
        assertTrue(v(EMU) is ConfigCheck.Valid)
        assertTrue(v(PROD) is ConfigCheck.Valid)
        assertTrue("production is valid in release too", v(PROD, debuggable = false) is ConfigCheck.Valid)
    }

    @Test fun releaseBuildsNeverAcceptEmulatorConfig() {
        assertEquals(ConfigCheck.Invalid("environment"), v(EMU, debuggable = false))
    }

    @Test fun emulatorNeedsDemoProjectNamedAppAndValidEndpoint() {
        assertEquals(ConfigCheck.Invalid("projectId"), v(EMU.copy(projectId = "geo-attendance-cfff0")))
        assertEquals(ConfigCheck.Invalid("appName"), v(EMU.copy(appName = "[DEFAULT]")))
        assertEquals(ConfigCheck.Invalid("apiKey"), v(EMU.copy(apiKey = "demo-key")))
        assertEquals(ConfigCheck.Invalid("applicationId"), v(EMU.copy(applicationId = "x")))
        assertEquals(ConfigCheck.Invalid("emulatorHost"), v(EMU.copy(emulatorHost = "http://10.0.2.2")))
        assertEquals(ConfigCheck.Invalid("emulatorHost"), v(EMU.copy(emulatorHost = "a/b")))
        assertEquals(ConfigCheck.Invalid("authPort"), v(EMU.copy(authPort = 0)))
        assertEquals(ConfigCheck.Invalid("firestorePort"), v(EMU.copy(firestorePort = 70000)))
        assertEquals(ConfigCheck.Invalid("functionsPort"), v(EMU.copy(functionsPort = null)))
        assertEquals(ConfigCheck.Invalid("functionsPort"), v(EMU.copy(functionsPort = 0)))
        assertTrue(v(EMU.copy(emulatorHost = "10.0.2.2")) is ConfigCheck.Valid)
    }

    @Test fun productionRejectsEmulatorFieldsDemoProjectAndWrongApp() {
        assertEquals(ConfigCheck.Invalid("emulator"), v(PROD.copy(emulatorHost = "127.0.0.1")))
        assertEquals(ConfigCheck.Invalid("projectId"), v(PROD.copy(projectId = "demo-geo-attendance")))
        assertEquals(ConfigCheck.Invalid("appName"), v(PROD.copy(appName = "emulator")))
        assertEquals(ConfigCheck.Invalid("environment"), v(PROD.copy(environment = "lab")))
    }

    @Test fun persistedConfigRoundTripsAndIsRevalidatedOnLoad() {
        val f = Fixture()
        val store = NativeFirebaseConfigStore(f.db)
        assertEquals(ConfigCheck.Invalid("missing"), store.load(true))
        store.save(EMU)
        assertEquals(ConfigCheck.Valid(EMU), store.load(true))
        assertEquals("a release build refuses a persisted emulator config", ConfigCheck.Invalid("environment"), store.load(false))
        f.db.execute("INSERT OR REPLACE INTO kv(k, v) VALUES('nf_host', 'evil.example/..')")
        assertEquals("a tampered row cannot select an app", ConfigCheck.Invalid("emulatorHost"), store.load(true))
        store.clear()
        assertEquals(ConfigCheck.Invalid("missing"), store.load(true))
    }

    @Test fun nothingSecretIsPersisted() {
        val f = Fixture()
        NativeFirebaseConfigStore(f.db).save(EMU)
        val keys = f.db.query("SELECT k FROM kv WHERE k LIKE 'nf_%'") { it.string(0)!! }.toSet()
        assertEquals(setOf("nf_env", "nf_app", "nf_project", "nf_appid", "nf_key", "nf_host", "nf_auth_port", "nf_fs_port", "nf_fn_port"), keys)
        assertFalse(keys.any { it.contains("token") || it.contains("pass") })
    }
}

class FakeFactory(var apps: MutableMap<String, AppHandle> = mutableMapOf()) : FirebaseAppFactory {
    var created = 0
    var raceWith: AppHandle? = null
    override fun existing(name: String) = apps[name]
    override fun create(config: NativeFirebaseConfig): AppHandle {
        created++
        raceWith?.let { apps[config.appName] = it; throw IllegalStateException("exists") }
        return AppHandle(config.appName, config.projectId, config.applicationId!!, config.apiKey!!).also { apps[config.appName] = it }
    }
}

class FakeSession(var uid: String?, var token: TokenResult = TokenResult.Ok("t")) : AuthSession {
    var refreshes = 0
    override fun currentUid() = uid
    override fun idToken(forceRefresh: Boolean): TokenResult { if (forceRefresh) refreshes++; return token }
}

class FakeGateway(val session: FakeSession) : AuthGateway {
    val opened = mutableListOf<Pair<String, NativeFirebaseConfig>>()
    override fun open(app: AppHandle, config: NativeFirebaseConfig): AuthSession { opened += app.name to config; return session }
}

class FakeProfiles(var result: ProfileResult = ProfileResult.ActiveEmployee) : EmployeeProfileReader {
    var reads = 0
    var onRead: () -> Unit = {}
    override fun read(config: NativeFirebaseConfig, uid: String, idToken: String): ProfileResult { reads++; onRead(); return result }
}

class NativeFirebaseInitTest {
    private fun init(factory: FakeFactory, session: FakeSession = FakeSession("uid-alice")) =
        NativeFirebase(factory, FakeGateway(session))

    @Test fun createsTheNamedEmulatorAppOnceAndReusesIt() {
        val factory = FakeFactory()
        val nf = init(factory)
        assertTrue(nf.open(EMU) != null)
        assertTrue(nf.open(EMU) != null)
        assertEquals(1, factory.created)
        assertEquals(setOf("emulator"), factory.apps.keys)
    }

    @Test fun neverReplacesAnExistingAppAndFailsClosedOnMismatch() {
        val other = AppHandle("emulator", "demo-other", EMU.applicationId!!, EMU.apiKey!!)
        val factory = FakeFactory(mutableMapOf("emulator" to other))
        assertNull(init(factory).open(EMU))
        assertEquals(0, factory.created)
        assertEquals("the existing app is untouched", other, factory.apps["emulator"])
    }

    @Test fun adoptsAnAppFlutterCreatedFirstWhenItMatches() {
        val flutterApp = AppHandle("emulator", EMU.projectId, EMU.applicationId!!, EMU.apiKey!!)
        val factory = FakeFactory()
        factory.raceWith = flutterApp
        assertEquals(flutterApp, init(factory).open(EMU)?.first)
    }

    @Test fun productionNeedsTheNativeDefaultAppAndNeverCreatesOne() {
        val factory = FakeFactory()
        assertNull(init(factory).open(PROD))
        assertEquals(0, factory.created)
        factory.apps["[DEFAULT]"] = AppHandle("[DEFAULT]", PROD.projectId, "1:1:android:1", "AIza")
        assertTrue(init(factory).open(PROD) != null)
        factory.apps["[DEFAULT]"] = AppHandle("[DEFAULT]", "other-project", "1:1:android:1", "AIza")
        assertNull("wrong project fails closed", init(factory).open(PROD))
    }

    @Test fun emulatorModeNeverFallsBackToTheDefaultApp() {
        val factory = FakeFactory(mutableMapOf("[DEFAULT]" to AppHandle("[DEFAULT]", "geo-attendance-cfff0", "1:1:android:1", "AIza")))
        val gateway = FakeGateway(FakeSession("uid-alice"))
        NativeFirebase(factory, gateway).open(EMU)
        assertEquals(listOf("emulator"), gateway.opened.map { it.first })
    }

    @Test fun concurrentOpensCreateTheAppExactlyOnce() {
        val factory = FakeFactory()
        val nf = init(factory)
        val threads = (1..8).map { Thread { nf.open(EMU) } }
        threads.forEach { it.start() }; threads.forEach { it.join() }
        assertEquals(1, factory.created)
    }
}

class NativeSessionProviderTest {
    private val f = Fixture()
    private val factory = FakeFactory()
    private val session = FakeSession("uid-alice")
    private val profiles = FakeProfiles()
    private val configs = NativeFirebaseConfigStore(f.db)
    private val provider = NativeSessionProvider(configs, f.identities, NativeFirebase(factory, FakeGateway(session)), profiles, true)

    init { f.identities.set(ALICE); configs.save(EMU) }

    private fun failure(s: SessionState) = (s as SessionState.Failed).reason

    @Test fun resolvesTheAuthorizedEmployeeForTheIntendedProjectAndEnvironment() {
        val s = provider.resolve(ALICE) as SessionState.Authorized
        assertEquals(ALICE.employeeUid, s.employeeUid); assertEquals(ALICE.projectId, s.projectId); assertEquals("emulator", s.environment)
        assertEquals("t", s.tokenProvider())
    }

    @Test fun missingOrInvalidConfigFailsClosed() {
        configs.clear()
        assertEquals(SessionFailure.CONFIG_MISSING, failure(provider.resolve(ALICE)))
        f.db.execute("INSERT OR REPLACE INTO kv(k, v) VALUES('nf_env', 'emulator')")
        assertEquals(SessionFailure.CONFIG_INVALID, failure(provider.resolve(ALICE)))
        assertEquals(0, profiles.reads)
    }

    @Test fun projectAndEnvironmentMismatchAreDetectedBeforeAnyNetworkUse() {
        configs.save(EMU.copy(projectId = "demo-other"))
        assertEquals(SessionFailure.PROJECT_MISMATCH, failure(provider.resolve(ALICE)))
        configs.save(PROD)
        assertEquals(SessionFailure.ENVIRONMENT_MISMATCH, failure(provider.resolve(ALICE)))
        assertEquals(0, profiles.reads); assertEquals(0, factory.created)
    }

    @Test fun noUserAndWrongUserAreTypedAndNeverAuthorized() {
        session.uid = null
        assertEquals(SessionFailure.NO_USER, failure(provider.resolve(ALICE)))
        session.uid = "uid-bob"
        assertEquals(SessionFailure.UID_MISMATCH, failure(provider.resolve(ALICE)))
        assertEquals("no profile read for the wrong user", 0, profiles.reads)
    }

    @Test fun tokenFailuresAreTyped() {
        for (r in listOf(SessionFailure.AUTH_EXPIRED, SessionFailure.ACCOUNT_DISABLED, SessionFailure.NETWORK_UNAVAILABLE, SessionFailure.TOKEN_REFRESH_FAILED)) {
            session.token = TokenResult.Failed(r)
            assertEquals(r, failure(provider.resolve(ALICE)))
        }
    }

    @Test fun profileDecisionsMapToFailures() {
        profiles.result = ProfileResult.Denied(SessionFailure.UNSUPPORTED_ROLE)
        assertEquals(SessionFailure.UNSUPPORTED_ROLE, failure(provider.resolve(ALICE)))
        profiles.result = ProfileResult.Denied(SessionFailure.EMPLOYEE_INACTIVE)
        assertEquals(SessionFailure.EMPLOYEE_INACTIVE, failure(provider.resolve(ALICE)))
        profiles.result = ProfileResult.Unavailable(SessionFailure.NETWORK_UNAVAILABLE)
        assertEquals(SessionFailure.NETWORK_UNAVAILABLE, failure(provider.resolve(ALICE)))
    }

    @Test fun logoutDuringTheProfileReadInvalidatesTheResult() {
        profiles.onRead = { f.identities.clear() }
        assertEquals(SessionFailure.SESSION_INVALIDATED, failure(provider.resolve(ALICE)))
    }

    @Test fun accountSwitchDuringTheProfileReadInvalidatesTheResult() {
        profiles.onRead = { f.identities.set(BOB) }
        assertEquals(SessionFailure.SESSION_INVALIDATED, failure(provider.resolve(ALICE)))
    }

    @Test fun signOutDuringTheProfileReadInvalidatesTheResult() {
        profiles.onRead = { session.uid = null }
        assertEquals(SessionFailure.SESSION_INVALIDATED, failure(provider.resolve(ALICE)))
    }

    @Test fun theTokenProviderStopsWorkingAfterTheUserOrIdentityChanges() {
        val s = provider.resolve(ALICE) as SessionState.Authorized
        f.identities.clear()
        assertNull(s.tokenProvider())
    }

    @Test fun noPerResolveForcedRefreshAndNoTokenIsPersisted() {
        repeat(3) { provider.resolve(ALICE) }
        assertEquals(0, session.refreshes)
        val rows = f.db.query("SELECT k, v FROM kv") { it.string(0)!! + "=" + it.string(1) }
        assertFalse(rows.any { it.contains("=t") && it.startsWith("sync_token") })
    }

    @Test fun initFailureIsTyped() {
        factory.apps["emulator"] = AppHandle("emulator", "demo-other", EMU.applicationId!!, EMU.apiKey!!)
        assertEquals(SessionFailure.INIT_FAILED, failure(provider.resolve(ALICE)))
    }
}

class ProfileParserTest {
    private fun doc(role: String?, active: Boolean?) = buildString {
        append("{\"fields\":{")
        val parts = mutableListOf<String>()
        if (role != null) parts += "\"role\":{\"stringValue\":\"$role\"}"
        if (active != null) parts += "\"isActive\":{\"booleanValue\":$active}"
        append(parts.joinToString(",")); append("}}")
    }

    @Test fun onlyAnActiveEmployeeIsAuthorized() {
        assertEquals(ProfileResult.ActiveEmployee, ProfileParser.parse(doc("employee", true)))
        assertEquals(ProfileResult.Denied(SessionFailure.EMPLOYEE_INACTIVE), ProfileParser.parse(doc("employee", false)))
        assertEquals(ProfileResult.Denied(SessionFailure.EMPLOYEE_INACTIVE), ProfileParser.parse(doc("employee", null)))
        assertEquals(ProfileResult.Denied(SessionFailure.UNSUPPORTED_ROLE), ProfileParser.parse(doc("admin", true)))
        assertEquals(ProfileResult.Denied(SessionFailure.UNSUPPORTED_ROLE), ProfileParser.parse(doc("manager", true)))
        assertEquals(ProfileResult.Denied(SessionFailure.PROFILE_MISSING), ProfileParser.parse(doc(null, true)))
        assertEquals(ProfileResult.Denied(SessionFailure.PROFILE_MISSING), ProfileParser.parse("not json"))
        assertEquals(ProfileResult.Denied(SessionFailure.PROFILE_MISSING), ProfileParser.parse("{}"))
    }
}

class EngineSessionIntegrationTest {
    private val f = Fixture()
    private var now = 10_000_000L
    private val session = FakeSession("uid-alice")
    private val profiles = FakeProfiles()
    private val configs = NativeFirebaseConfigStore(f.db)
    private val provider = NativeSessionProvider(configs, f.identities, NativeFirebase(FakeFactory(), FakeGateway(session)), profiles, true)
    private fun engine(transport: AttendanceTransport = UnavailableTransport) =
        SyncEngine(f.queue, f.identities, transport, provider, clock = { now })

    init { f.identities.set(ALICE); configs.save(EMU); f.add(employeeEvent("e1")) }

    @Test fun withoutATransportTheSessionIsProbedAndEventsStayPending() {
        val r = engine().runOnce()
        assertEquals(SyncRunKind.TRANSPORT_UNAVAILABLE, r.kind)
        assertEquals("AUTHORIZED", f.identities.lastSessionCode(f.identities.epoch()))
        assertEquals(DeliveryState.PENDING, f.state("e1"))
        assertEquals(0, f.queue.status(ALICE).synced)
    }

    @Test fun theProbeIsThrottledButARetryAfterTheWindowReprobes() {
        engine().runOnce(); engine().runOnce()
        assertEquals(1, profiles.reads)
        now += PROBE_MIN_INTERVAL_MS + 1
        engine().runOnce()
        assertEquals(2, profiles.reads)
    }

    @Test fun anInactiveEmployeeIsReportedAndStillNothingIsAlteredOrSynced() {
        profiles.result = ProfileResult.Denied(SessionFailure.EMPLOYEE_INACTIVE)
        engine().runOnce()
        assertEquals("EMPLOYEE_INACTIVE", f.identities.lastSessionCode(f.identities.epoch()))
        assertEquals(DeliveryState.PENDING, f.state("e1"))
    }

    @Test fun aNewIdentityEpochIsProbedImmediately() {
        engine().runOnce()
        f.identities.clear(); f.identities.set(ALICE)
        engine().runOnce()
        assertEquals(2, profiles.reads)
    }

    private class OkTransport : AttendanceTransport {
        override fun isAvailable() = true
        override fun send(identity: SyncIdentity, session: SessionState.Authorized, events: List<DeliveryEvent>) =
            TransportResponse.Outcomes(events.associate { it.id to EventOutcome.Accepted() })
    }

    @Test fun withATransportADefiniteFailureBlocksAndATransientOneKeepsEventsRetryable() {
        profiles.result = ProfileResult.Denied(SessionFailure.EMPLOYEE_INACTIVE)
        assertEquals(SyncRunKind.BLOCKED_AUTH, engine(OkTransport()).runOnce().kind)
        assertEquals(DeliveryState.BLOCKED_AUTH, f.state("e1"))
        assertEquals("a blocked event is preserved, never synced", 0, f.queue.status(ALICE).synced)
        profiles.result = ProfileResult.Unavailable(SessionFailure.NETWORK_UNAVAILABLE)
        val r = engine(OkTransport()).runOnce()
        assertEquals(SyncRunKind.RETRY_LATER, r.kind)
        assertTrue(r.retryAtMs != null)
    }
}

class DeviceClaimSessionTest {
    private val f = Fixture()
    private val session = FakeSession("uid-alice")
    private val configs = NativeFirebaseConfigStore(f.db)
    private var local: String? = "fp-local"
    private val provider = NativeSessionProvider(
        configs, f.identities, NativeFirebase(FakeFactory(), FakeGateway(session)), FakeProfiles(), true, localDeviceFingerprint = { local },
    )
    private fun jwt(dev: String?) = "h." + com.sriainfotech.geoattendance.device.DevicePayloads
        .b64((if (dev == null) """{"sub":"u"}""" else """{"dev":"$dev"}""").toByteArray()).trimEnd('=').replace('+', '-').replace('/', '_') + ".s"

    init { f.identities.set(ALICE); configs.save(EMU) }

    @Test fun aTokenForAnotherPhonesKeyIsForeignAndParksRowsWithoutDeletingThem() {
        session.token = TokenResult.Ok(jwt("fp-other"))
        assertEquals(SessionFailure.DEVICE_MISMATCH, (provider.resolve(ALICE) as SessionState.Failed).reason)
        f.add(employeeEvent("e1"))
        val transport = object : AttendanceTransport {
            override fun isAvailable() = true
            override fun send(identity: SyncIdentity, session: SessionState.Authorized, events: List<DeliveryEvent>): TransportResponse = error("must not send")
        }
        val r = SyncEngine(f.queue, f.identities, transport, provider, clock = { 1L }).runOnce()
        assertEquals(SyncRunKind.BLOCKED_AUTH, r.kind)
        assertEquals(DeliveryState.BLOCKED_AUTH, f.state("e1"))
    }

    @Test fun aDeviceTokenWithNoLocalKeyIsForeign() {
        session.token = TokenResult.Ok(jwt("fp-local")); local = null
        assertEquals(SessionFailure.DEVICE_MISMATCH, (provider.resolve(ALICE) as SessionState.Failed).reason)
    }

    @Test fun matchingOrAbsentDevClaimIsNotDecidedHere() {
        session.token = TokenResult.Ok(jwt("fp-local"))
        assertTrue(provider.resolve(ALICE) is SessionState.Authorized)
        session.token = TokenResult.Ok(jwt(null))
        assertTrue(provider.resolve(ALICE) is SessionState.Authorized)
    }
}
