"""
Branch scope of the Workforce dashboard widgets. An HR user without dashboard.view_company_wide sees only their own branch
(_hr_dashboard_branch) in every widget: recruitment funnel, today's attendance split, the lifecycle list, the headcount trend
and the payroll overview. Each cache key carries the branch, so one branch's figures are never served to another.
Found by the pentester, security-architect, auditor and HR reviews of the dashboard redesign.
"""
from __future__ import annotations

import datetime
import uuid

from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.tokens import RoleBasedRefreshToken
from apps.dashboard.views.people import _anniversary_in

PERMISSIONS = ['employees.view', 'recruitment.view', 'payroll.view']


def _client_for(user) -> APIClient:
    client = APIClient()
    client.cookies['royal_access_token'] = str(RoleBasedRefreshToken.for_user(user).access_token)
    return client


def _branch(name):
    from apps.branch.models import Branch, City, State

    state, _ = State.objects.get_or_create(code='TG', defaults={'name': 'Telangana'})
    city, _ = City.objects.get_or_create(name='Hyderabad', state=state)
    return Branch.objects.create(branch_code=name[:4].upper(), branch_name=name, state=state, city=city)


def _employee(branch_name, **extra):
    suffix = uuid.uuid4().hex[:8]
    extra.setdefault('full_name', f'Person {suffix}')
    # Joined 200 days ago, so the person has no work anniversary within the next 30 days whatever day the tests run. (The factory's
    # fixed 1 Jan 2020 turned every one of them into a "7 years" anniversary between 2 Dec and 1 Jan.)
    extra.setdefault('date_of_joining', timezone.localdate() - datetime.timedelta(days=200))
    return make_user(f'{suffix}@example.com', employee_id=f'E{suffix}', branch=branch_name, **extra)


class WidgetBranchScopeTests(TestCase):
    def setUp(self):
        cache.clear()
        self.north, self.south = _branch('North'), _branch('South')
        role = make_role('branch_hr', permission_codenames=PERMISSIONS)
        self.north_hr = _employee('North', role=role)
        self.south_hr = _employee('South', role=role)
        self.admin = _employee('North', role=make_role('company_hr', permission_codenames=PERMISSIONS + ['dashboard.view_company_wide']))

    def _get(self, user, url):
        response = _client_for(user).get(url)
        self.assertEqual(response.status_code, 200, response.data)
        return response.data['data']

    def test_recruitment_funnel_counts_only_the_viewers_branch_and_does_not_share_its_cache(self):
        from apps.recruitment.models import Candidate

        for branch, count in ((self.north, 2), (self.south, 1)):
            for _ in range(count):
                Candidate.objects.create(name='Synthetic', email=f'{uuid.uuid4().hex[:8]}@example.com', position_applied='Engineer', branch=branch)
        url = '/api/dashboard/hr/recruitment-funnel/'
        north = self._get(self.north_hr, url)   # warms North's cache first
        self.assertEqual((north['applications'], north['open_positions']), (2, None))
        self.assertEqual(self._get(self.south_hr, url)['applications'], 1)
        self.assertEqual(self._get(self.admin, url)['applications'], 3)

    def test_attendance_split_counts_only_the_viewers_branch(self):
        from apps.attendance.models import AttendanceRecord

        today = timezone.localdate()
        for branch in ('North', 'South', 'South'):
            AttendanceRecord.objects.create(employee=_employee(branch), date=today, status='present')
        url = '/api/dashboard/hr/attendance-summary/'
        self.assertEqual(self._get(self.north_hr, url)['present'], 1)
        self.assertEqual(self._get(self.south_hr, url)['present'], 2)
        self.assertEqual(self._get(self.admin, url)['present'], 3)

    def test_lifecycle_lists_only_people_of_the_viewers_branch(self):
        joined = timezone.localdate().replace(year=timezone.localdate().year - 2, day=1)
        north_person = _employee('North', date_of_joining=joined)
        south_person = _employee('South', date_of_joining=joined)
        url = '/api/dashboard/hr/employee-lifecycle/'
        north_ids = [row['employee_id'] for row in self._get(self.north_hr, url)['work_anniversaries']['employees']]
        self.assertIn(north_person.employee_id, north_ids)
        self.assertNotIn(south_person.employee_id, north_ids)
        south_ids = [row['employee_id'] for row in self._get(self.south_hr, url)['work_anniversaries']['employees']]
        self.assertEqual((north_person.employee_id in south_ids, south_person.employee_id in south_ids), (False, True))

    def test_headcount_trend_counts_only_the_viewers_branch(self):
        _employee('South')
        url = '/api/dashboard/trends/headcount/'
        north_now = self._get(self.north_hr, url)['series'][-1]['count']
        company_now = self._get(self.admin, url)['series'][-1]['count']
        self.assertEqual(company_now - north_now, 2)   # South's HR user and the extra South employee

    def test_payroll_overview_shows_the_viewers_branch_cycle_and_never_a_cancelled_one(self):
        from apps.payroll.models import PayrollCycle

        def cycle(branch, start, status):
            return PayrollCycle.objects.create(
                branch=branch, cycle_start=start, cycle_end=start + datetime.timedelta(days=29),
                pay_date=start + datetime.timedelta(days=31), status=status, created_by=self.admin,
            )

        cycle(self.north, datetime.date(2026, 10, 1), PayrollCycle.STATUS_PROCESSING)
        cycle(self.north, datetime.date(2026, 11, 1), PayrollCycle.STATUS_CANCELLED)
        cycle(self.south, datetime.date(2026, 12, 1), PayrollCycle.STATUS_DRAFT)
        url = '/api/dashboard/module/payroll-overview/'
        north = self._get(self.north_hr, url)
        self.assertEqual((north['cycle_status'], north['cycle_start']), ('processing', '2026-10-01'))
        self.assertEqual(self._get(self.admin, url)['cycle_start'], '2026-12-01')

    def test_a_legacy_company_wide_cycle_shows_to_a_branch_viewer_with_only_their_branchs_totals(self):
        from apps.payroll.models import EmployeePayslip, PayrollCycle

        legacy = PayrollCycle.objects.create(
            branch=None, cycle_start=datetime.date(2026, 11, 1), cycle_end=datetime.date(2026, 11, 30),
            pay_date=datetime.date(2026, 12, 1), status=PayrollCycle.STATUS_PAYSLIPS_GENERATED, created_by=self.admin,
        )
        for person, net in ((_employee('North'), 100), (_employee('South'), 900)):
            EmployeePayslip.objects.create(
                cycle=legacy, employee=person, annual_ctc=net * 12, monthly_ctc=net, gross_earnings=net, total_deductions=0, net_pay=net,
            )
        north = self._get(self.north_hr, '/api/dashboard/module/payroll-overview/')
        self.assertEqual((north['cycle_start'], north['net_pay']), ('2026-11-01', '100.00'))   # exact decimal strings, not floats
        self.assertEqual(self._get(self.admin, '/api/dashboard/module/payroll-overview/')['net_pay'], '1000.00')


class AnniversaryDateTests(TestCase):
    def test_a_29_february_joiner_has_the_anniversary_on_28_february_in_other_years(self):
        self.assertEqual(_anniversary_in(datetime.date(2024, 2, 29), 2026), datetime.date(2026, 2, 28))
        self.assertEqual(_anniversary_in(datetime.date(2024, 2, 29), 2028), datetime.date(2028, 2, 29))
        self.assertEqual(_anniversary_in(datetime.date(2020, 7, 15), 2026), datetime.date(2026, 7, 15))


class ApprovalExtrasAndLifecycleTests(TestCase):
    """The priority inbox's extra kinds (each only for someone who may act on it) and the real notice-period and upcoming
    anniversary lists."""

    def setUp(self):
        cache.clear()
        _branch('North')
        self.hr = _employee('North', role=make_role('extras_hr', permission_codenames=['employees.view', 'separation.approve', 'employees.confirm']))

    def _get(self, url):
        response = _client_for(self.hr).get(url)
        self.assertEqual(response.status_code, 200, response.data)
        return response.data['data']

    def test_counts_only_what_the_viewer_may_act_on_in_their_branch(self):
        from apps.hrms.models import SEP_PENDING, SeparationRequest

        today = timezone.localdate()
        for branch in ('North', 'South'):
            SeparationRequest.objects.create(
                employee=_employee(branch), separation_type='resignation', request_date=today,
                proposed_last_working_day=today + datetime.timedelta(days=30), status=SEP_PENDING,
            )
        joined = today - datetime.timedelta(days=170)
        _employee('North', employment_status='probation', date_of_joining=joined, probation_period_months=6)
        _employee('North', employment_status='probation', date_of_joining=today, probation_period_months=6)
        data = self._get('/api/dashboard/hr/action-queue/')
        self.assertEqual((data['separation_pending'], data['probation_due']), (1, 1))
        self.assertEqual((data['wfh_pending'], data['face_id_pending'], data['timesheet_pending']), (None, None, None))

    def test_lists_people_serving_notice_and_anniversaries_in_the_next_30_days(self):
        from apps.hrms.models import SEP_APPROVED, SeparationRequest

        today = timezone.localdate()
        leaving = _employee('North')
        SeparationRequest.objects.create(
            employee=leaving, separation_type='resignation', request_date=today,
            proposed_last_working_day=today + datetime.timedelta(days=10), status=SEP_APPROVED,
        )
        soon = today + datetime.timedelta(days=20)
        _employee('North', full_name='Anniversary Person', date_of_joining=_anniversary_in(soon, soon.year - 3))
        data = self._get('/api/dashboard/hr/employee-lifecycle/')
        notice = data['notice_period']['employees']
        self.assertEqual([(row['employee_id'], row['days_left']) for row in notice], [(leaving.employee_id, 10)])
        upcoming = data['upcoming_anniversaries']['employees']
        self.assertEqual([(row['full_name'], row['years_completed']) for row in upcoming], [('Anniversary Person', 3)])
        self.assertNotIn('employee_id', upcoming[0])   # only what the dashboard shows

    def test_leaves_out_the_viewers_own_requests_and_flags_unsettled_exits_and_probations_without_a_period(self):
        from apps.hrms.models import SEP_APPROVED, SEP_PENDING, SeparationRequest

        today = timezone.localdate()
        SeparationRequest.objects.create(   # the viewer's own resignation: never counted for them
            employee=self.hr, separation_type='resignation', request_date=today,
            proposed_last_working_day=today + datetime.timedelta(days=3), status=SEP_PENDING,
        )
        SeparationRequest.objects.create(   # someone else's, ending within a week
            employee=_employee('North'), separation_type='resignation', request_date=today,
            proposed_last_working_day=today + datetime.timedelta(days=3), status=SEP_PENDING,
        )
        SeparationRequest.objects.create(   # left last week, no settlement yet
            employee=_employee('North'), separation_type='resignation', request_date=today - datetime.timedelta(days=40),
            proposed_last_working_day=today - datetime.timedelta(days=7), status=SEP_APPROVED,
        )
        _employee('North', employment_status='probation', probation_period_months=None)
        from apps.accounts.models import User

        # Test users start on probation with no period set (the factory default), so the expected number comes from the data.
        no_period = User.objects.filter(
            is_active=True, branch='North', employment_status='probation', probation_period_months__isnull=True,
        ).count()
        data = self._get('/api/dashboard/hr/action-queue/')
        self.assertGreaterEqual(no_period, 1)
        self.assertEqual(
            (data['separation_pending'], data['separation_due_soon'], data['settlement_pending'], data['probation_no_period']),
            (1, 1, 1, no_period),
        )

    def test_payroll_cost_trend_needs_payroll_access(self):
        self.assertEqual(_client_for(self.hr).get('/api/dashboard/trends/payroll-cost/').status_code, 403)
