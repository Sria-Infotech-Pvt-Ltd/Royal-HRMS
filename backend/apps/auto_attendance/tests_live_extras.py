"""LIVE extras: notice text by mode, held days, written list, emergency stop, parity additions. Synthetic data only."""
import datetime
from decimal import Decimal

from apps.accounts.models import AuditLog
from apps.attendance.models import AttendanceAuditLog, AttendanceRecord
from apps.attendance.services_audit_log import write_audit_log
from apps.auto_attendance.models import AutoAttendanceSettings, AutoDailySummary, AutoOfficialLink, EmployeeAutoEligibility
from apps.auto_attendance.services import employee_state, live_admin, live_bridge, live_close, live_parity
from apps.auto_attendance.tests_live_admin import BASE, LiveAdminBase
from apps.auto_attendance.tests_support import make_branch
from apps.hrms.models import LeaveRequest, REQ_APPROVED


class NoticeTests(LiveAdminBase):
    def test_text_depends_on_mode(self):
        self.assertEqual(employee_state.official_notice('shadow'), employee_state.SHADOW_NOTICE)
        self.assertEqual(employee_state.official_notice('live'), employee_state.LIVE_NOTICE)
        self.assertNotEqual(employee_state.SHADOW_NOTICE, employee_state.LIVE_NOTICE)

    def test_today_and_config_show_the_right_text(self):
        self.assertEqual(employee_state.today_view(self.user)['officialAttendanceNotice'], employee_state.LIVE_NOTICE)
        client = self.employee_client()
        self.assertEqual(client.get('/api/attendance/auto/config/').json()['data']['officialAttendanceNotice'], employee_state.LIVE_NOTICE)
        EmployeeAutoEligibility.objects.update(mode='shadow')
        self.assertEqual(employee_state.today_view(self.user)['officialAttendanceNotice'], employee_state.SHADOW_NOTICE)
        self.assertEqual(client.get('/api/attendance/auto/config/').json()['data']['officialAttendanceNotice'], employee_state.SHADOW_NOTICE)

    def employee_client(self):
        from rest_framework.test import APIClient
        client = APIClient()
        client.force_authenticate(self.user)
        return client


class HeldDaysTests(LiveAdminBase):
    def test_verified_day_without_a_record_is_held(self):
        rows = self.root.get(BASE + 'held/').json()['data']['results']
        self.assertEqual([(r['employeeId'], r['date'], r['reason']) for r in rows], [(str(self.user.pk), self.day.isoformat(), 'NOT_WRITTEN_YET')])

    def test_review_day_reason(self):
        AutoDailySummary.objects.update(review_required=True)
        self.assertEqual(self.root.get(BASE + 'held/').json()['data']['results'][0]['reason'], 'REVIEW_REQUIRED')

    def test_day_with_an_official_record_is_not_held(self):
        AttendanceRecord.objects.create(employee=self.user, date=self.day, status='present')
        self.assertEqual(self.root.get(BASE + 'held/').json()['data']['results'], [])

    def test_shadow_employee_and_today_are_not_held(self):
        EmployeeAutoEligibility.objects.update(mode='shadow')
        self.assertEqual(live_admin.held_queryset().count(), 0)
        EmployeeAutoEligibility.objects.update(mode='live')
        self.assertEqual(live_admin.held_queryset(today=self.day).count(), 0)   # the day itself is not closed yet

    def test_scope_and_permission(self):
        self.assertEqual(live_admin.held_queryset(make_branch('GEO07').pk).count(), 0)
        self.assertEqual(live_admin.held_queryset(self.branch.pk).count(), 1)
        self.assertEqual(self.plain.get(BASE + 'held/').status_code, 403)


class WrittenAndStopTests(LiveAdminBase):
    def write_day(self):
        live_bridge.write_in_punch(self.user, self.day)
        live_close.close_day(self.user, self.day)

    def window(self):
        return {'from': self.day, 'to': self.day}

    def test_written_list_shows_both_punches_and_drift(self):
        self.write_day()
        AutoDailySummary.objects.update(latest_out_at=self.at(19, 0))
        live_close.detect_drift(self.user, self.day)
        rows = self.root.get(BASE + 'written/', self.window()).json()['data']['results']
        self.assertEqual({(r['punchType'], r['driftNote']) for r in rows}, {('IN', ''), ('OUT', 'OUT_TIME_CHANGED')})

    def test_written_list_validation_scope_and_permission(self):
        self.assertEqual(self.root.get(BASE + 'written/', {'from': self.day, 'to': self.day - datetime.timedelta(days=1)}).status_code, 400)
        self.assertEqual(self.plain.get(BASE + 'written/', self.window()).status_code, 403)
        self.write_day()
        self.assertEqual(live_admin.written_queryset(self.day, self.day, make_branch('GEO06').pk).count(), 0)
        self.assertEqual(live_admin.written_queryset(self.day, self.day, self.branch.pk).count(), 2)

    def test_stop_turns_live_off_reports_and_is_audited(self):
        self.write_day()
        data = self.root.post(BASE + 'stop/', {'reason': 'incident check'}, format='json').json()['data']
        self.assertEqual((data['liveEnabled'], data['wasEnabled'], data['liveEmployees'], data['punchesWritten']), (False, True, 1, 2))
        self.assertFalse(AutoAttendanceSettings.load().live_enabled)
        self.assertTrue(AuditLog.objects.filter(action='auto_attendance_live_stopped').exists())
        self.assertEqual(EmployeeAutoEligibility.objects.get(effective_to__isnull=True).mode, 'live')   # modes kept, so a restart resumes
        self.assertEqual(AutoOfficialLink.objects.count(), 2)                                          # nothing deleted

    def test_no_new_writes_after_stop(self):
        self.root.post(BASE + 'stop/', {'reason': 'incident check'}, format='json')
        self.assertEqual(live_bridge.write_in_punch(self.user, self.day).reason, 'LIVE_OFF')
        self.assertEqual(live_close.run_pass(self.at(12, 0) + datetime.timedelta(days=1)), {'skipped': 'LIVE_OFF'})

    def test_stop_needs_an_all_branch_manager_and_a_reason(self):
        self.assertEqual(self.plain.post(BASE + 'stop/', {'reason': 'try it'}, format='json').status_code, 403)
        self.assertEqual(self.root.post(BASE + 'stop/', {}, format='json').status_code, 400)
        limited = self.scoped_client(self.branch)
        with self.manage_only():
            self.assertEqual(limited.post(BASE + 'stop/', {'reason': 'try it'}, format='json').status_code, 403)
        self.assertTrue(AutoAttendanceSettings.load().live_enabled)

    def test_stop_when_already_off(self):
        self.root.post(BASE + 'stop/', {'reason': 'first stop'}, format='json')
        self.assertEqual(self.root.post(BASE + 'stop/', {'reason': 'second stop'}, format='json').json()['data']['wasEnabled'], False)


class ParityAdditionTests(LiveAdminBase):
    def official(self, **values):
        defaults = {'employee': self.user, 'date': self.day, 'status': 'present', 'first_punch_in': datetime.time(8, 50), 'last_punch_out': datetime.time(18, 0),
                    'total_working_minutes': 490, 'overtime_minutes': 0, 'is_late': False}
        return AttendanceRecord.objects.create(**{**defaults, **values})

    def leave(self, start, end, lop='1', lwp=False, total='1'):
        return LeaveRequest.objects.create(
            employee=self.user, leave_type='lwp' if lwp else 'casual', duration='full_day', start_date=start, end_date=end,
            total_days=Decimal(total), lop_days=Decimal(lop), reason='t', status=REQ_APPROVED, is_lwp=lwp,
        )

    def report(self):
        return live_parity.parity_report(self.day, self.day)

    def test_hr_edited_day_is_flagged_and_can_be_left_out(self):
        self.official()
        write_audit_log(employee=self.user, date=self.day, event=AttendanceAuditLog.EVENT_MANUALLY_EDITED, action='edit')
        data = self.report()
        self.assertEqual((data['rows'][0]['manuallyAdjusted'], data['manuallyAdjustedDays'], data['presenceMatchPercentExcludingAdjusted']), (True, 1, None))

    def test_unadjusted_day_is_counted_in_the_clean_percentage(self):
        self.official()
        data = self.report()
        self.assertEqual((data['rows'][0]['manuallyAdjusted'], data['manuallyAdjustedDays'], data['presenceMatchPercentExcludingAdjusted']), (False, 0, 100.0))

    def test_approved_leave_lop_is_added_to_both_sides(self):
        self.official()
        self.leave(self.day, self.day, lop='0.5')
        total = self.report()['employeeTotals'][0]
        self.assertEqual((Decimal(total['approvedLeaveLopDays']), Decimal(total['officialTotalLopDays']), Decimal(total['autoTotalLopDays'])),
                         (Decimal('0.5'), Decimal('0.5'), Decimal('0.5')))

    def test_lwp_counts_all_its_days(self):
        self.official()
        self.leave(self.day, self.day, lop='0', lwp=True, total='1')
        self.assertEqual(Decimal(self.report()['employeeTotals'][0]['approvedLeaveLopDays']), Decimal('1'))

    def test_partial_overlap_is_left_out_and_counted(self):
        self.official()
        self.leave(self.day - datetime.timedelta(days=2), self.day + datetime.timedelta(days=2), lop='2', total='5')
        data = self.report()
        self.assertEqual((Decimal(data['employeeTotals'][0]['approvedLeaveLopDays']), data['partialLeaveRequestsLeftOut']), (Decimal('0'), 1))
