"""LIVE mode admin endpoints (phase 3): permission, scope, switches, drift list and parity report. Synthetic data only."""
import datetime
from unittest import mock

from rest_framework.test import APIClient

from apps.accounts.models import AuditLog, User
from apps.attendance.models import AttendanceRecord
from apps.auto_attendance.models import AutoAttendanceSettings, AutoDailySummary, EmployeeAutoEligibility
from apps.auto_attendance.services import live_bridge, live_close
from apps.auto_attendance.tests_live_bridge import BridgeBase, set_face_flag, switch_live
from apps.auto_attendance.tests_support import make_branch

BASE = '/api/attendance/auto/admin/live/'


class LiveAdminBase(BridgeBase):
    def setUp(self):
        super().setUp()
        self.boss = User.objects.create_user(email='boss@example.com', password='x', full_name='Boss')
        User.objects.filter(pk=self.boss.pk).update(is_superuser=True)
        self.boss.refresh_from_db()
        self.root = APIClient()
        self.root.force_authenticate(self.boss)
        self.plain_user = User.objects.create_user(email='plain2@example.com', password='x', full_name='Plain')
        self.plain = APIClient()
        self.plain.force_authenticate(self.plain_user)

    def scoped_client(self, branch):
        scoped = User.objects.create_user(email='scoped2@example.com', password='x', full_name='Scoped')
        User.objects.filter(pk=scoped.pk).update(branch_fk=branch)
        scoped.refresh_from_db()
        client = APIClient()
        client.force_authenticate(scoped)
        return client

    def manage_only(self):
        return mock.patch('apps.auto_attendance.services.scope._has_perm', side_effect=lambda user, perm: perm == 'auto_attendance.manage')


class SettingsTests(LiveAdminBase):
    def test_read_shows_readiness(self):
        data = self.root.get(BASE + 'settings/').json()['data']
        self.assertEqual((data['liveEnabled'], data['faceCoversAuto'], data['readyForLive']), (True, True, True))

    def test_ordinary_employee_is_refused(self):
        self.assertEqual(self.plain.get(BASE + 'settings/').status_code, 403)
        self.assertEqual(self.plain.put(BASE + 'settings/', {'liveEnabled': False}, format='json').status_code, 403)

    def test_switch_changes_are_audited_and_take_effect(self):
        self.assertEqual(self.root.put(BASE + 'settings/', {'liveEnabled': False, 'reason': 'Pausing live mode'}, format='json').json()['data']['readyForLive'], False)
        self.assertFalse(AutoAttendanceSettings.load().live_enabled)
        self.assertTrue(AuditLog.objects.filter(action='auto_attendance_live_settings_changed').exists())
        self.assertEqual(live_bridge.write_in_punch(self.user, self.day).reason, 'LIVE_OFF')

    def test_face_flag_can_be_turned_off_and_back_on(self):
        self.root.put(BASE + 'settings/', {'faceCoversAuto': False}, format='json')
        self.assertEqual(live_bridge.write_in_punch(self.user, self.day).reason, 'FACE_POLICY_OFF')
        self.root.put(BASE + 'settings/', {'faceCoversAuto': True, 'faceCoversAutoReason': 'Owner approval D3'}, format='json')
        self.assertEqual(live_bridge.write_in_punch(self.user, self.day).outcome, 'WRITTEN')

    def test_turning_the_face_exception_on_needs_a_recorded_reason(self):
        self.root.put(BASE + 'settings/', {'faceCoversAuto': False}, format='json')
        refused = self.root.put(BASE + 'settings/', {'faceCoversAuto': True}, format='json')
        self.assertEqual((refused.status_code, refused.json()['data']['code']), (400, 'REASON_REQUIRED'))
        self.assertEqual(live_bridge.write_in_punch(self.user, self.day).reason, 'FACE_POLICY_OFF')
        self.root.put(BASE + 'settings/', {'faceCoversAuto': True, 'faceCoversAutoReason': 'Owner approval D3'}, format='json')
        entry = AuditLog.objects.filter(action='auto_attendance_live_settings_changed').latest('created_at')
        self.assertIn('Owner approval D3', str(entry.changes))

    def test_unknown_field_rejected(self):
        self.assertEqual(self.root.put(BASE + 'settings/', {'bogus': 1}, format='json').status_code, 400)

    def test_branch_limited_manager_can_read_but_not_change(self):
        limited = self.scoped_client(self.branch)
        with self.manage_only():
            self.assertEqual(limited.get(BASE + 'settings/').status_code, 200)
            self.assertEqual(limited.put(BASE + 'settings/', {'liveEnabled': False}, format='json').status_code, 403)
        self.assertTrue(AutoAttendanceSettings.load().live_enabled)


class EmployeeModeTests(LiveAdminBase):
    def url(self):
        return f'/api/attendance/auto/admin/employees/{self.user.pk}/live-mode/'

    def test_switch_to_shadow_and_back_to_live(self):
        self.assertEqual(self.root.put(self.url(), {'mode': 'shadow', 'reason': 'pause'}, format='json').json()['data']['mode'], 'shadow')
        self.assertEqual(self.root.put(self.url(), {'mode': 'live', 'reason': 'resume'}, format='json').json()['data']['mode'], 'live')
        self.assertTrue(AuditLog.objects.filter(action='auto_attendance_live_mode_set').exists())

    def test_live_refused_when_the_switch_is_off(self):
        switch_live(False)
        response = self.root.put(self.url(), {'mode': 'live', 'reason': 'try'}, format='json')
        self.assertEqual((response.status_code, response.json()['data']['code']), (409, 'LIVE_NOT_ENABLED'))

    def test_live_refused_when_the_face_flag_is_off(self):
        set_face_flag(False)
        self.assertEqual(self.root.put(self.url(), {'mode': 'live', 'reason': 'try'}, format='json').json()['data']['code'], 'LIVE_FACE_POLICY_OFF')

    def test_not_enrolled_employee(self):
        other = User.objects.create_user(email='newbie@example.com', password='x', full_name='New')
        response = self.root.put(f'/api/attendance/auto/admin/employees/{other.pk}/live-mode/', {'mode': 'live', 'reason': 'try'}, format='json')
        self.assertEqual(response.json()['data']['code'], 'NOT_ENROLLED')

    def test_invalid_mode_and_missing_reason(self):
        self.assertEqual(self.root.put(self.url(), {'mode': 'bogus', 'reason': 'x'}, format='json').status_code, 400)
        self.assertEqual(self.root.put(self.url(), {'mode': 'live'}, format='json').status_code, 400)

    def test_ordinary_employee_and_branch_limited_manager_refused(self):
        self.assertEqual(self.plain.put(self.url(), {'mode': 'shadow', 'reason': 'abc'}, format='json').status_code, 403)
        limited = self.scoped_client(self.branch)
        with self.manage_only():
            self.assertEqual(limited.put(self.url(), {'mode': 'shadow', 'reason': 'abc'}, format='json').status_code, 403)
        self.assertEqual(EmployeeAutoEligibility.objects.get(employee=self.user, effective_to__isnull=True).mode, 'live')


class ListTests(LiveAdminBase):
    def test_pilot_lists_live_employees_only(self):
        rows = self.root.get(BASE + 'pilot/').json()['data']['results']
        self.assertEqual([r['employeeId'] for r in rows], [str(self.user.pk)])
        self.root.put(f'/api/attendance/auto/admin/employees/{self.user.pk}/live-mode/', {'mode': 'shadow', 'reason': 'pause'}, format='json')
        self.assertEqual(self.root.get(BASE + 'pilot/').json()['data']['results'], [])

    def test_drift_list_is_scoped_by_branch(self):
        live_bridge.write_in_punch(self.user, self.day)
        AutoDailySummary.objects.update(first_observed_at=self.at(8, 40))
        live_close.detect_drift(self.user, self.day)
        rows = self.root.get(BASE + 'drift/').json()['data']['results']
        self.assertEqual((len(rows), rows[0]['note']), (1, 'IN_TIME_CHANGED'))
        other = make_branch('GEO09')
        self.assertEqual(self.scoped_client(other).get(BASE + 'drift/').status_code, 403)   # no manage permission at all
        from apps.auto_attendance.services import live_admin
        self.assertEqual(live_admin.drift_queryset(other.pk).count(), 0)
        self.assertEqual(live_admin.drift_queryset(self.branch.pk).count(), 1)

    def test_lists_need_permission(self):
        for name in ('pilot/', 'drift/'):
            self.assertEqual(self.plain.get(BASE + name).status_code, 403, name)
