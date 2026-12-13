package com.sriainfotech.geoattendance.geofence

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class MonitoringConfigValidatorTest {
    private fun employee(
        uid: String? = "uid-A", project: String? = "geo-proj", env: String? = "emulator", office: String? = "main",
        version: Int? = 1, lat: Double? = 18.5, lng: Double? = 73.8, radius: Double? = 150.0, tz: String? = "Asia/Kolkata",
    ) = MonitoringConfigValidator.employee(uid, project, env, office, version, lat, lng, radius, tz)

    private fun invalid(r: ConfigResult) = (r as? ConfigResult.Invalid)?.message

    @Test fun validEmployeeConfigIsAccepted() {
        val c = (employee() as ConfigResult.Ok).config
        assertEquals(MonitoringMode.EMPLOYEE, c.mode)
        assertEquals("uid-A", c.employeeUid)
    }

    @Test fun invalidValuesAreRejectedAtTheNativeBoundary() {
        assertTrue(invalid(employee(uid = null))!!.contains("employeeUid"))
        assertTrue(invalid(employee(uid = "  "))!!.contains("employeeUid"))
        assertTrue(invalid(employee(uid = "a/b"))!!.contains("employeeUid"))
        assertTrue(invalid(employee(uid = "x".repeat(129)))!!.contains("employeeUid"))
        assertTrue(invalid(employee(project = ""))!!.contains("projectId"))
        for (env in listOf(null, "lab", "legacy", "staging", "")) assertTrue(env.toString(), invalid(employee(env = env))!!.contains("environment"))
        assertTrue(invalid(employee(office = "bad id"))!!.contains("officeId"))
        assertTrue(invalid(employee(office = null))!!.contains("officeId"))
        assertTrue(invalid(employee(version = 0))!!.contains("officeConfigVersion"))
        assertTrue(invalid(employee(version = null))!!.contains("officeConfigVersion"))
        assertTrue(invalid(employee(tz = null))!!.contains("timezone"))
        assertTrue(invalid(employee(lat = 91.0))!!.contains("latitude"))
        assertTrue(invalid(employee(lat = Double.NaN))!!.contains("latitude"))
        assertTrue(invalid(employee(lng = -181.0))!!.contains("longitude"))
        assertTrue(invalid(employee(lng = null))!!.contains("longitude"))
        for (r in listOf(49.0, 5001.0, Double.POSITIVE_INFINITY, null)) assertTrue(invalid(employee(radius = r))!!.contains("radiusMeters"))
    }

    @Test fun labConfigHasNoOwnerAndAlwaysUsesTheLabEnvironment() {
        val c = (MonitoringConfigValidator.lab(18.5, 73.8, 150.0) as ConfigResult.Ok).config
        assertEquals(MonitoringMode.LAB, c.mode)
        assertEquals("lab", c.environment)
        assertEquals(null, c.employeeUid)
        assertTrue(MonitoringConfigValidator.lab(100.0, 73.8, 150.0) is ConfigResult.Invalid)
    }
}

class MonitoringPolicyTest {
    private fun cfg(uid: String = "uid-A", version: Int = 1, lat: Double = 18.5, mode: String = MonitoringMode.EMPLOYEE) =
        if (mode == MonitoringMode.LAB) {
            (MonitoringConfigValidator.lab(lat, 73.8, 150.0) as ConfigResult.Ok).config
        } else {
            (MonitoringConfigValidator.employee(uid, "p", "emulator", "main", version, lat, 73.8, 150.0, "Asia/Kolkata") as ConfigResult.Ok).config
        }

    private fun reg(c: MonitoringConfig, gen: Int = 1, ended: Long? = null) = RegistrationRecord(
        gen, c.mode, c.employeeUid, c.projectId, c.environment, c.officeId, c.officeConfigVersion,
        c.latitude, c.longitude, c.radiusMeters, c.timezone, 1L, ended,
    )

    private fun start(c: MonitoringConfig, cur: RegistrationRecord?, enabled: Boolean = true, registered: Boolean = true, debug: Boolean = true) =
        MonitoringPolicy.decideStart(c, cur, enabled, registered, debug)

    @Test fun repeatedIdenticalStartDoesNotCreateANewGeneration() {
        val c = cfg()
        assertEquals(StartDecision.Unchanged, start(c, reg(c)))
        assertEquals(StartDecision.Unchanged, start(c.copy(), reg(c)))
    }

    @Test fun anyChangeOfOwnerVersionOrGeometryStartsANewGeneration() {
        val c = cfg()
        assertEquals(StartDecision.NewGeneration, start(cfg(uid = "uid-B"), reg(c)))
        assertEquals(StartDecision.NewGeneration, start(cfg(version = 2), reg(c)))
        assertEquals(StartDecision.NewGeneration, start(cfg(lat = 18.6), reg(c)))
        assertEquals(StartDecision.NewGeneration, start(c.copy(projectId = "other"), reg(c)))
        assertEquals(StartDecision.NewGeneration, start(c.copy(environment = "production"), reg(c)))
    }

    @Test fun anInactiveOrEndedRegistrationIsNeverTreatedAsUnchanged() {
        val c = cfg()
        assertEquals(StartDecision.NewGeneration, start(c, reg(c), enabled = false))
        assertEquals(StartDecision.NewGeneration, start(c, reg(c, ended = 5L)))
        assertEquals(StartDecision.NewGeneration, start(c, null))
    }

    @Test fun aPausedButEnabledSameRegistrationIsResumedInPlaceWithoutANewGeneration() {
        val c = cfg()
        assertEquals(StartDecision.Unchanged, start(c, reg(c), registered = false))
    }

    @Test fun theLabCannotStartInReleaseOrWhileEmployeeMonitoringIsActive() {
        val lab = cfg(mode = MonitoringMode.LAB)
        assertTrue(start(lab, null, debug = false) is StartDecision.Refuse)
        assertTrue(start(lab, reg(cfg())) is StartDecision.Refuse)
        assertEquals(StartDecision.NewGeneration, start(lab, reg(cfg()), enabled = false))
        assertEquals(StartDecision.NewGeneration, start(lab, null))
    }

    @Test fun employeeMonitoringMayReplaceLabMonitoring() {
        val lab = cfg(mode = MonitoringMode.LAB)
        assertEquals(StartDecision.NewGeneration, start(cfg(), reg(lab)))
    }

    @Test fun stopIsOwnershipChecked() {
        val emp = reg(cfg())
        val lab = reg(cfg(mode = MonitoringMode.LAB))
        assertEquals(StopDecision.Proceed, MonitoringPolicy.decideStop(MonitoringMode.EMPLOYEE, emp, true))
        assertEquals(StopDecision.NotOwner, MonitoringPolicy.decideStop(MonitoringMode.EMPLOYEE, lab, true))
        assertEquals(StopDecision.Proceed, MonitoringPolicy.decideStop(MonitoringMode.EMPLOYEE, null, false))
        assertTrue(MonitoringPolicy.decideStop(MonitoringMode.LAB, emp, true) is StopDecision.Refuse)
        assertEquals(StopDecision.Proceed, MonitoringPolicy.decideStop(MonitoringMode.LAB, lab, true))
        assertEquals(StopDecision.Proceed, MonitoringPolicy.decideStop(MonitoringMode.LAB, emp, false))
    }

    @Test fun rebootRestoresOnlyEnabledActiveRegistrations() {
        val emp = reg(cfg())
        assertEquals(RestoreDecision.Restore, MonitoringPolicy.decideRestore(emp, true, debuggable = false))
        assertTrue(MonitoringPolicy.decideRestore(emp, false, true) is RestoreDecision.Skip)
        assertTrue(MonitoringPolicy.decideRestore(null, true, true) is RestoreDecision.Skip)
        assertTrue((MonitoringPolicy.decideRestore(reg(cfg(), ended = 1L), true, true) as RestoreDecision.Skip).disable)
    }

    @Test fun releaseBuildsNeverRestoreLabOrLegacyMonitoring() {
        val lab = reg(cfg(mode = MonitoringMode.LAB))
        assertTrue((MonitoringPolicy.decideRestore(lab, true, debuggable = false) as RestoreDecision.Skip).disable)
        assertEquals(RestoreDecision.Restore, MonitoringPolicy.decideRestore(lab, true, debuggable = true))
    }

    @Test fun injectionIsDebugOnlyAndNeverForEmployeeMonitoring() {
        assertFalse(MonitoringPolicy.mayInject(null, debuggable = false))
        assertFalse(MonitoringPolicy.mayInject(reg(cfg()), debuggable = true))
        assertTrue(MonitoringPolicy.mayInject(reg(cfg(mode = MonitoringMode.LAB)), debuggable = true))
        assertTrue(MonitoringPolicy.mayInject(null, debuggable = true))
    }
}

class StartStopOrderingTest {
    @Test fun aStopAfterAStartSupersedesItAndOwnsTheCleanup() {
        val g = OpGuard()
        val start = g.begin()
        val stop = g.beginStop()
        assertFalse(g.isCurrent(start))
        assertTrue(g.isCurrent(stop))
        assertTrue(g.shouldRemoveWhenSuperseded())
    }

    @Test fun aNewerStartOwnsTheRegistrationAfterAnEarlierStartAndStop() {
        val g = OpGuard()
        g.begin(); g.beginStop()
        val latest = g.begin()
        assertTrue(g.isCurrent(latest))
        assertFalse(g.shouldRemoveWhenSuperseded())
    }
}
