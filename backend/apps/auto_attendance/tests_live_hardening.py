"""Smart Geo hardening from the security and audit reviews: a reason for the live switch, no self-service on codes and live mode,
and a branch manager re-saving someone never takes them out of live mode. Synthetic data only."""
from apps.accounts.models import AuditLog
from apps.auto_attendance.models import AutoAttendanceSettings, EmployeeAutoEligibility
from apps.auto_attendance.services import admin_ops, eligibility
from apps.auto_attendance.tests_live_admin import BASE, LiveAdminBase

ADMIN = '/api/attendance/auto/admin/'


class LiveHardeningTests(LiveAdminBase):
    def test_switching_live_mode_needs_a_reason_and_changes_nothing_without_one(self):
        response = self.root.put(BASE + 'settings/', {'liveEnabled': False}, format='json')
        self.assertEqual(response.status_code, 400, response.content)
        self.assertEqual(response.json()['data']['code'], 'REASON_REQUIRED')
        self.assertTrue(AutoAttendanceSettings.load().live_enabled)

    def test_the_reason_is_kept_in_the_audit_entry(self):
        self.root.put(BASE + 'settings/', {'liveEnabled': False, 'reason': 'Pausing the pilot'}, format='json')
        entry = AuditLog.objects.filter(action='auto_attendance_live_settings_changed').latest('created_at')
        self.assertEqual(entry.changes['reason'], 'Pausing the pilot')

    def test_a_manager_cannot_change_their_own_live_mode(self):
        response = self.root.put(f'{ADMIN}employees/{self.boss.pk}/live-mode/', {'mode': 'live', 'reason': 'For me'}, format='json')
        self.assertEqual(response.status_code, 403, response.content)
        self.assertEqual(response.json()['data']['code'], 'SELF_CHANGE_NOT_ALLOWED')

    def test_a_manager_cannot_give_themselves_a_phone_code_or_remove_their_own_phone(self):
        code = self.root.post(f'{ADMIN}employees/{self.boss.pk}/device/open-enrollment/', {'reason': 'For me'}, format='json')
        self.assertEqual(code.status_code, 403, code.content)
        revoke = self.root.post(f'{ADMIN}employees/{self.boss.pk}/device/revoke/', {'reason': 'For me'}, format='json')
        self.assertEqual(revoke.status_code, 403, revoke.content)

    def test_re_saving_a_live_person_keeps_them_live_and_the_audit_says_so(self):
        before = eligibility.current_row(self.user.pk)
        self.assertEqual(before.mode, EmployeeAutoEligibility.MODE_LIVE)
        row = admin_ops.set_employee(self.boss, self.user, is_enabled=True, branch=before.monitoring_branch, reason='Routine re-save')
        self.assertEqual(row.mode, EmployeeAutoEligibility.MODE_LIVE)
        entry = AuditLog.objects.filter(action='auto_attendance_eligibility_set', object_id=str(self.user.pk)).latest('created_at')
        self.assertEqual((entry.changes['mode'], entry.changes['previous_mode']), ('live', 'live'))

    def test_switching_a_live_person_off_works_and_turning_them_back_on_starts_in_shadow(self):
        branch = eligibility.current_row(self.user.pk).monitoring_branch
        off = admin_ops.set_employee(self.boss, self.user, is_enabled=False, branch=branch, reason='Left the pilot')
        self.assertFalse(off.is_enabled)
        again = admin_ops.set_employee(self.boss, self.user, is_enabled=True, branch=branch, reason='Back')
        self.assertEqual(again.mode, EmployeeAutoEligibility.MODE_SHADOW)
