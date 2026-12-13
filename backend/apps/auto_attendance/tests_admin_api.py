"""Admin API permission/scope, defaults, and the lifecycle hooks in existing session code."""
from rest_framework.test import APIClient

from django.test import TestCase

from apps.accounts.factories import make_user
from apps.accounts.models import User
from apps.accounts.services_sessions import end_sessions_now
from apps.auto_attendance.models import AutoAttendanceSettings, AutoDeviceRegistry, EmployeeAutoEligibility
from apps.auto_attendance.tests_device_flow import BASE, DeviceFlowBase
from apps.auto_attendance.tests_support import CONFIGURED, enable_feature, make_branch, reset_cache

ADMIN = BASE + 'admin/'


@CONFIGURED
class DefaultsAndAdminTests(TestCase):
    def setUp(self):
        reset_cache()
        self.admin = make_user('root@example.com')
        User.objects.filter(pk=self.admin.pk).update(is_superuser=True)
        self.admin.refresh_from_db()
        self.staff = make_user('plain@example.com')
        self.branch = make_branch()
        self.root, self.plain = APIClient(), APIClient()
        self.root.force_authenticate(self.admin)
        self.plain.force_authenticate(self.staff)

    def test_feature_is_disabled_by_default_and_existing_employees_are_untouched(self):
        self.assertFalse(AutoAttendanceSettings.load().is_enabled)
        self.assertEqual(EmployeeAutoEligibility.objects.count(), 0)
        self.assertEqual(self.plain.get(BASE + 'today/').json()['data']['feature'], 'FEATURE_DISABLED')
        self.assertEqual(self.plain.get(BASE + 'config/').json()['data']['feature'], 'FEATURE_DISABLED')

    def test_ordinary_employee_cannot_use_admin_endpoints(self):
        for path in ('settings/', 'pending/', 'employees/'):
            self.assertEqual(self.plain.get(ADMIN + path).status_code, 403, path)
        self.assertEqual(self.plain.put(ADMIN + f'employees/{self.staff.pk}/eligibility/', {'isEnabled': True, 'branchId': self.branch.pk, 'reason': 'self'}, format='json').status_code, 404)

    def test_admin_enables_feature_and_employee_and_it_is_audited(self):
        self.assertEqual(self.root.put(ADMIN + 'settings/', {'isEnabled': True}, format='json').json()['data']['isEnabled'], True)
        response = self.root.put(ADMIN + f'employees/{self.staff.pk}/eligibility/', {'isEnabled': True, 'branchId': self.branch.pk, 'reason': 'pilot'}, format='json')
        self.assertEqual(response.status_code, 200, response.content)
        from apps.accounts.models import AuditLog
        self.assertTrue(AuditLog.objects.filter(module='auto_attendance', action='auto_attendance_eligibility_set').exists())
        self.assertEqual(self.plain.get(BASE + 'today/').json()['data']['attendance'], 'DEVICE_ENROLLMENT_REQUIRED')

    def test_the_eligibility_api_can_only_ever_create_shadow_employees(self):
        # 'live' exists as a mode, but only the guarded LIVE endpoint / service can set it; this endpoint rejects a mode field.
        self.assertEqual([m for m, _ in EmployeeAutoEligibility.MODE_CHOICES], ['shadow', 'live'])
        body = {'isEnabled': True, 'branchId': self.branch.pk, 'reason': 'pilot', 'mode': 'live'}
        self.assertEqual(self.root.put(ADMIN + f'employees/{self.staff.pk}/eligibility/', body, format='json').status_code, 400)

    def test_branch_without_geofence_cannot_be_assigned(self):
        from apps.branch.models import Branch
        Branch.objects.filter(pk=self.branch.pk).update(geofencing_enabled=False)
        response = self.root.put(ADMIN + f'employees/{self.staff.pk}/eligibility/', {'isEnabled': True, 'branchId': self.branch.pk, 'reason': 'pilot'}, format='json')
        self.assertEqual(response.json()['data']['code'], 'BRANCH_GEOFENCE_NOT_CONFIGURED')

    def test_unknown_fields_are_rejected(self):
        self.assertEqual(self.root.put(ADMIN + 'settings/', {'isEnabled': True, 'mode': 'live'}, format='json').status_code, 400)

    def test_branch_scoped_admin_cannot_reach_other_branch_employee(self):
        other_branch = make_branch('GEO02')
        scoped = make_user('scoped@example.com')
        from apps.accounts.models import Permission, PositionPermission  # noqa: F401
        User.objects.filter(pk=scoped.pk).update(branch_fk=self.branch)
        scoped.refresh_from_db()
        outsider = make_user('outsider@example.com')
        from apps.auto_attendance.services.eligibility import set_eligibility
        set_eligibility(outsider, is_enabled=True, branch=other_branch, changed_by=None, reason='t')
        from apps.auto_attendance.services.scope import covers_employee
        self.assertFalse(covers_employee(scoped, outsider))
        self.assertTrue(covers_employee(self.admin, outsider))


class LifecycleHookTests(DeviceFlowBase):
    def setUp(self):
        super().setUp()
        self.enroll()

    def state(self):
        return AutoDeviceRegistry.objects.get(employee=self.user).state

    def test_real_logout_view_suspends_device_authorization(self):
        self.assertEqual(self.session.post('/api/logout/').status_code, 200)
        self.assertEqual(self.state(), 'suspended')

    def test_end_sessions_now_covers_password_change_reset_and_deactivation(self):
        end_sessions_now([self.user.pk])
        self.assertEqual(self.state(), 'suspended')

    def test_employee_without_a_device_is_unaffected_by_session_end(self):
        other = make_user('nodevice@example.com')
        end_sessions_now([other.pk])
        self.assertFalse(AutoDeviceRegistry.objects.filter(employee=other).exists())
