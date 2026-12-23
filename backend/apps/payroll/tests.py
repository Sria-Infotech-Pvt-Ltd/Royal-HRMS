"""Regression tests for the bugs fixed in the 2026-07-22 engineering audit.

Prior to this file, apps/payroll/tests.py was the unmodified Django
`startapp` stub — this app (and this repo) had zero real test coverage.
"""
from __future__ import annotations

import datetime
from decimal import Decimal

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import User
from apps.attendance.models import AttendanceRecord
from apps.branch.models import Branch, City, State
from apps.notifications.models import Notification
from apps.payroll.models import EmployeePayslip, PayrollAccessScope, PayrollCycle, PayrollSettings
from config.test_runner import TEST_COMPANY_CODE


def _login(client: APIClient, email: str, password: str = 'TestPass123!'):
    resp = client.post(
        reverse('login'),
        {'company_code': TEST_COMPANY_CODE, 'email': email, 'password': password},
        format='json',
    )
    assert resp.status_code == 200, resp.data
    return resp


class CycleEmployeeDailyScopingTests(TestCase):
    """Regression test for the 'manager' vs 'manager__team_lead' role-name
    bug in CycleEmployeeDailyView — a manager could previously view ANY
    employee's daily attendance, not just their own direct reports, because
    the scoping check compared against a role name nobody actually has.
    """

    def setUp(self):
        cache.clear()  # avoid cross-test-class login-throttle pollution
        self.client = APIClient()
        manager_role = make_role(
            'manager__team_lead', permission_codenames=['payroll.view'], can_manage_team=True,
        )
        employee_role = make_role('employee')

        self.manager = make_user('manager@test.com', role=manager_role, password='TestPass123!')
        self.own_report = make_user(
            'report@test.com', role=employee_role, password='TestPass123!',
            reporting_manager=self.manager,
        )
        self.other_employee = make_user(
            'other@test.com', role=employee_role, password='TestPass123!',
        )

        self.cycle = PayrollCycle.objects.create(
            cycle_start=datetime.date(2026, 1, 1),
            cycle_end=datetime.date(2026, 1, 31),
            pay_date=datetime.date(2026, 2, 1),
            created_by=self.manager,
        )
        for emp in (self.own_report, self.other_employee):
            AttendanceRecord.objects.create(
                employee=emp, date=datetime.date(2026, 1, 15),
                status=AttendanceRecord.STATUS_PRESENT,
            )

        _login(self.client, 'manager@test.com')

    def _daily_url(self, employee):
        return reverse(
            'payroll-employee-daily',
            kwargs={'pk': self.cycle.pk, 'employee_pk': str(employee.pk)},
        )

    def test_manager_can_view_own_direct_report(self):
        resp = self.client.get(self._daily_url(self.own_report))
        self.assertEqual(resp.status_code, 200)

    def test_manager_cannot_view_non_report_employee(self):
        resp = self.client.get(self._daily_url(self.other_employee))
        self.assertEqual(resp.status_code, 403)


class PayrollCycleCreationNotifiesManagersTests(TestCase):
    """Regression test: creating a payroll cycle must notify active
    manager__team_lead users. Previously the notification query filtered on
    role__name='manager', which never matched any real user.
    """

    def setUp(self):
        cache.clear()  # avoid cross-test-class login-throttle pollution
        self.client = APIClient()
        state, _ = State.objects.get_or_create(code='TG', defaults={'name': 'Telangana'})
        city, _ = City.objects.get_or_create(name='Hyderabad', state=state)
        branch = Branch.objects.create(
            branch_code='HYD02', branch_name='Notify Test Branch', address='Test Address',
            state=state, city=city,
            latitude=Decimal('17.4'), longitude=Decimal('78.4'),
            allowed_radius_meters=150, geofencing_enabled=True,
        )
        hr_role = make_role('hr', permission_codenames=['payroll.create', 'payroll.view'])
        manager_role = make_role('manager__team_lead', can_manage_team=True)

        self.hr_user = make_user(
            'hr@test.com', role=hr_role, password='TestPass123!', branch=branch.branch_name,
        )
        self.manager = make_user(
            'manager2@test.com', role=manager_role, password='TestPass123!', branch=branch.branch_name,
        )

        _login(self.client, 'hr@test.com')

    def test_cycle_creation_notifies_active_managers(self):
        resp = self.client.post(
            reverse('payroll-cycle-list'),
            {
                'cycle_start': '2026-02-01',
                'cycle_end': '2026-02-28',
                'pay_date': '2026-03-01',
            },
            format='json',
        )
        self.assertEqual(resp.status_code, 201, resp.data)
        self.assertTrue(
            Notification.objects.filter(user=self.manager, module='payroll').exists(),
            'Manager was not notified of the new payroll cycle awaiting attendance sign-off.',
        )


class UpdatePayslipReimbBonusDecimalTests(TestCase):
    """Regression test: the Decimal/float TypeError fix in the last commit
    only covered the bonus_breakdown path. reimbursements, flat bonus, and
    lop_days all had the identical unguarded assignment and would throw the
    same error the moment a flat JSON number came in from the frontend.
    """

    def setUp(self):
        cache.clear()  # avoid cross-test-class login-throttle pollution
        self.client = APIClient()
        hr_role = make_role('hr', permission_codenames=['payroll.view', 'payroll.edit'])
        self.hr_user = make_user('hrpay@test.com', role=hr_role, password='TestPass123!')
        # The cycle below is company-wide (no branch): editing its payslips needs
        # all-branch payroll access.
        PayrollAccessScope.objects.create(user=self.hr_user, scope=PayrollAccessScope.SCOPE_ALL)
        employee_role = make_role('employee')
        self.employee = make_user('payee@test.com', role=employee_role, password='TestPass123!')

        PayrollSettings.objects.create(
            id='00000000-0000-0000-0000-000000000001',
            enable_reimbursements=True,
            enable_bonuses=True,
        )
        cycle = PayrollCycle.objects.create(
            cycle_start=datetime.date(2026, 1, 1),
            cycle_end=datetime.date(2026, 1, 31),
            pay_date=datetime.date(2026, 2, 1),
            created_by=self.hr_user,
        )
        self.payslip = EmployeePayslip.objects.create(
            cycle=cycle, employee=self.employee,
            annual_ctc=Decimal('600000.00'), monthly_ctc=Decimal('50000.00'),
            basic=Decimal('20000.00'), hra=Decimal('8000.00'),
            special_allowance=Decimal('2000.00'),
            total_working_days=26,
        )
        _login(self.client, 'hrpay@test.com')

    def _url(self):
        return reverse('payslip-reimb-bonus', kwargs={'pk': self.payslip.pk})

    def test_flat_reimbursements_as_json_float_does_not_crash(self):
        resp = self.client.patch(self._url(), {'reimbursements': 1500.50}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.payslip.refresh_from_db()
        self.assertEqual(self.payslip.reimbursements, Decimal('1500.50'))
        self.assertEqual(
            self.payslip.gross_earnings,
            Decimal('20000.00') + Decimal('8000.00') + Decimal('2000.00') + Decimal('1500.50'),
        )

    def test_flat_bonus_as_json_float_does_not_crash(self):
        resp = self.client.patch(self._url(), {'bonus': 999.99}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.payslip.refresh_from_db()
        self.assertEqual(self.payslip.bonus, Decimal('999.99'))

    def test_lop_days_as_json_float_does_not_crash(self):
        # Phase 2: LOP is no longer edited here (Payroll Days) — a clean 400, never a 500, nothing changed.
        resp = self.client.patch(self._url(), {'lop_days': 1.5}, format='json')
        self.assertEqual(resp.status_code, 400, resp.data)
        self.payslip.refresh_from_db()
        self.assertEqual(self.payslip.lop_days, Decimal('0'))

    def test_invalid_reimbursements_returns_clean_validation_error_not_500(self):
        resp = self.client.patch(self._url(), {'reimbursements': 'not-a-number'}, format='json')
        self.assertEqual(resp.status_code, 400)


# ── Branch-wise payroll: approval rules, payroll access scope, isolation ─────

JAN = (datetime.date(2026, 1, 1), datetime.date(2026, 1, 31), datetime.date(2026, 2, 1))


class _BranchPayrollFixture(TestCase):
    """Two branches (Surat, Hyderabad), a Branch Admin for each, a company
    administrator, managers (one of them managing across branches) and a
    role with no payroll permissions used as a configured L2 approver."""

    def setUp(self):
        cache.clear()
        state, _ = State.objects.get_or_create(code='GJ', defaults={'name': 'Gujarat'})
        city, _ = City.objects.get_or_create(name='Surat', state=state)

        def branch(code, name):
            return Branch.objects.create(branch_code=code, branch_name=name, address='Addr', state=state, city=city,
                                         latitude=Decimal('21.1'), longitude=Decimal('72.8'),
                                         allowed_radius_meters=150, geofencing_enabled=False)
        self.surat, self.hyd = branch('PS01', 'PA Surat'), branch('PH01', 'PA Hyderabad')

        ba = make_role('pa_branch_admin', permission_codenames=['payroll.view', 'payroll.create', 'payroll.edit'])
        ba.can_manage_branch = True
        ba.save()
        admin_role = make_role('pa_admin', permission_codenames=[
            'settings.edit', 'payroll.view', 'payroll.create', 'payroll.edit',
            'attendance.view', 'attendance.create', 'attendance.edit'])
        mgr_role = make_role('pa_manager', can_manage_team=True)
        emp_role = make_role('pa_employee')
        self.checker_role = make_role('pa_checker')

        def user(email, role, branch_obj=None, **kw):
            return make_user(email, role=role, branch=branch_obj.branch_name if branch_obj else '', **kw)
        self.admin = user('pa.admin@test.com', admin_role)
        self.surat_admin = user('pa.sba@test.com', ba, self.surat)
        self.hyd_admin = user('pa.hba@test.com', ba, self.hyd)
        self.mgr_s = user('pa.mgrs@test.com', mgr_role, self.surat)
        self.mgr_h = user('pa.mgrh@test.com', mgr_role, self.hyd)
        self.emp_s1 = user('pa.es1@test.com', emp_role, self.surat, reporting_manager=self.mgr_s)
        self.emp_s2 = user('pa.es2@test.com', emp_role, self.surat, reporting_manager=self.mgr_h)  # cross-branch
        self.emp_h1 = user('pa.eh1@test.com', emp_role, self.hyd, reporting_manager=self.mgr_h)
        self.checker = user('pa.chk@test.com', self.checker_role, self.surat)
        PayrollSettings.objects.create(approval_levels=PayrollSettings.APPROVAL_L1_L2)
        for emp in (self.emp_s1, self.emp_s2, self.emp_h1):
            AttendanceRecord.objects.create(employee=emp, date=datetime.date(2026, 1, 15),
                                            status=AttendanceRecord.STATUS_PRESENT)
        self._clients = {}

    def api(self, u):
        if u.pk not in self._clients:
            c = APIClient()
            _login(c, u.email)
            self._clients[u.pk] = c
        return self._clients[u.pk]

    def cycle(self, branch, status=PayrollCycle.STATUS_ATTENDANCE_PENDING, start=JAN):
        return PayrollCycle.objects.create(cycle_start=start[0], cycle_end=start[1], pay_date=start[2],
                                           branch=branch, status=status, created_by=self.admin)

    def approve(self, u, cycle, level):
        return self.api(u).post(reverse('payroll-approve-attendance', args=[cycle.pk]), {'level': level},
                                format='json')

    def summary(self, u, cycle):
        return self.api(u).get(reverse('payroll-attendance-summary', args=[cycle.pk]))

    def create_cycle(self, u, **extra):
        return self.api(u).post(reverse('payroll-cycle-list'), {
            'cycle_start': '2026-01-01', 'cycle_end': '2026-01-31', 'pay_date': '2026-02-01', **extra,
        }, format='json')

    def rule(self, **data):
        r = self.api(self.admin).put(reverse('payroll-approval-rules'), data, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        return r


class PayrollBranchIsolationTests(_BranchPayrollFixture):

    def test_attendance_approval_shows_only_the_cycles_branch(self):
        s, h = self.cycle(self.surat), self.cycle(self.hyd)
        self.assertEqual(self.summary(self.hyd_admin, s).status_code, 403)
        names = [e['employee_id'] for e in self.summary(self.hyd_admin, h).data['data']['employees']]
        self.assertEqual(names, [self.emp_h1.employee_id])
        self.assertEqual(self.summary(self.hyd_admin, self.cycle(None, start=(
            datetime.date(2026, 3, 1), datetime.date(2026, 3, 31), datetime.date(2026, 4, 1)))).status_code, 403)
        daily = reverse('payroll-employee-daily', args=[h.pk, str(self.emp_s1.pk)])
        self.assertEqual(self.api(self.hyd_admin).get(daily).status_code, 403)       # other branch's employee

    def test_other_branch_cannot_approve_or_open_the_cycle(self):
        s = self.cycle(self.surat)
        s.attendance_approved_by_l1 = self.mgr_s
        s.save()
        self.assertEqual(self.approve(self.hyd_admin, s, 'L2').status_code, 403)
        self.assertEqual(self.api(self.hyd_admin).get(reverse('payroll-cycle-detail', args=[s.pk])).status_code, 403)
        self.assertEqual(self.approve(self.surat_admin, s, 'L2').status_code, 200)

    def test_payslip_edit_dispatch_and_exports_are_branch_scoped(self):
        s = self.cycle(self.surat, status=PayrollCycle.STATUS_PAYSLIPS_GENERATED)
        slip = EmployeePayslip.objects.create(cycle=s, employee=self.emp_s1, annual_ctc=Decimal('1'),
                                              monthly_ctc=Decimal('1'), total_working_days=26)
        hyd = self.api(self.hyd_admin)
        self.assertEqual(hyd.patch(reverse('payslip-reimb-bonus', args=[slip.pk]), {'bonus': 1},
                                   format='json').status_code, 404)
        self.assertEqual(hyd.post(reverse('payslip-dispatch', args=[s.pk])).status_code, 404)
        self.assertEqual(hyd.get(reverse('cycle-expense-summary', args=[s.pk])).status_code, 404)
        self.assertEqual(hyd.get(reverse('payroll-cycle-esic', args=[s.pk])).status_code, 403)
        # The Surat admin can now reach their own branch's statutory export (was always refused).
        self.assertNotEqual(self.api(self.surat_admin).get(reverse('payroll-cycle-esic', args=[s.pk])).status_code,
                            403)

    def test_overlapping_company_wide_and_branch_cycles_are_refused(self):
        self.cycle(self.surat)
        r = self.create_cycle(self.admin)                                  # company-wide over a branch cycle
        self.assertEqual(r.status_code, 400)
        self.assertIn('PA Surat', r.data['message'])
        self.assertEqual(self.create_cycle(self.admin, branch_id=str(self.hyd.pk)).status_code, 201)
        self.cycle(None, start=(datetime.date(2026, 3, 1), datetime.date(2026, 3, 31), datetime.date(2026, 4, 1)))
        r = self.api(self.surat_admin).post(reverse('payroll-cycle-list'), {
            'cycle_start': '2026-03-01', 'cycle_end': '2026-03-31', 'pay_date': '2026-04-01'}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('company-wide', r.data['message'])

    def test_already_paid_employees_are_left_out_of_an_overlapping_cycle(self):
        wide = self.cycle(None, status=PayrollCycle.STATUS_PAID)           # existing overlap (old data)
        EmployeePayslip.objects.create(cycle=wide, employee=self.emp_s1, annual_ctc=Decimal('1'),
                                       monthly_ctc=Decimal('1'), total_working_days=26)
        s = self.cycle(self.surat, status=PayrollCycle.STATUS_ATTENDANCE_APPROVED)
        d = self.api(self.surat_admin).get(reverse('payroll-cycle-eligible-employees', args=[s.pk])).data['data']
        self.assertNotIn(self.emp_s1.pk, [e['id'] for e in d['results']])
        self.assertEqual([e['id'] for e in d['already_in_other_cycle']], [self.emp_s1.pk])
        # Salary warnings cover only this cycle's branch, and other branches can't read them.
        issue_ids = {i['id'] for i in d['salary_issues']}
        self.assertIn(str(self.emp_s2.pk), issue_ids)
        self.assertFalse(issue_ids & {str(self.emp_h1.pk), str(self.mgr_h.pk), str(self.emp_s1.pk)})
        self.assertEqual(self.api(self.hyd_admin).get(
            reverse('payroll-cycle-eligible-employees', args=[s.pk])).status_code, 403)

    def test_paid_payroll_locks_only_its_own_branch_attendance(self):
        rec = AttendanceRecord.objects.get(employee=self.emp_s1)
        url = reverse('hr-attendance-detail', args=[rec.pk])
        body = {'status': 'present', 'reason': 'Correction'}
        self.cycle(self.hyd, status=PayrollCycle.STATUS_PAID)
        self.assertNotEqual(self.api(self.admin).patch(url, body, format='json').status_code, 409)
        self.cycle(self.surat, status=PayrollCycle.STATUS_PAID)
        self.assertEqual(self.api(self.admin).patch(url, body, format='json').status_code, 409)


class PayrollApprovalRuleTests(_BranchPayrollFixture):

    def test_reporting_managers_any_one_and_role_l2_without_payroll_permission(self):
        self.rule(l1_type='reporting_manager', l1_condition='any', l2_type='role', l2_role_id=self.checker_role.pk)
        r = self.create_cycle(self.surat_admin)
        self.assertEqual(r.status_code, 201, r.data)
        cycle = PayrollCycle.objects.get(pk=r.data['data']['id'])
        rows = {a.manager_id: a for a in cycle.manager_approvals.all()}
        self.assertEqual(set(rows), {self.mgr_s.pk, self.mgr_h.pk})        # actual managers, incl. other branch
        self.assertEqual(rows[self.mgr_h.pk].employee_ids, [str(self.emp_s2.pk)])
        # The Hyderabad manager sees only their own Surat reportee.
        seen = [e['employee_id'] for e in self.summary(self.mgr_h, cycle).data['data']['employees']]
        self.assertEqual(seen, [self.emp_s2.employee_id])
        self.assertEqual(self.approve(self.mgr_h, cycle, 'L1').status_code, 200)
        cycle.refresh_from_db()
        self.assertIsNotNone(cycle.attendance_l1_approved_at)            # any one approval completes L1
        self.assertEqual(self.approve(self.mgr_s, cycle, 'L1').status_code, 400)
        # L2: only the configured role — payroll.edit alone is not enough, and the
        # checker needs no payroll permission.
        self.assertEqual(self.approve(self.surat_admin, cycle, 'L2').status_code, 403)
        pending = self.api(self.checker).get(reverse('payroll-pending-approval')).data['data']
        self.assertEqual([c['id'] for c in pending], [str(cycle.pk)])
        self.assertEqual(self.approve(self.checker, cycle, 'L2').status_code, 200)
        cycle.refresh_from_db()
        self.assertEqual(cycle.status, PayrollCycle.STATUS_ATTENDANCE_APPROVED)

    def test_all_condition_blocked_approver_and_audited_reassignment(self):
        self.rule(l1_type='role', l1_condition='all', l1_role_id=self.checker_role.pk, l2_type='branch_admin')
        self.checker.is_active = False
        self.checker.save()                                              # nobody holds the role any more
        cycle = PayrollCycle.objects.get(pk=self.create_cycle(self.admin, branch_id=str(self.surat.pk)).data['data']['id'])
        row = cycle.manager_approvals.get()
        self.assertIsNone(row.manager_id)
        status_ = self.api(self.admin).get(reverse('payroll-manager-approvals', args=[cycle.pk])).data['data']
        self.assertEqual(len(status_['approval']['l1_blocked']), 1)
        url = reverse('payroll-reassign-approver', args=[cycle.pk])
        body = {'level': 'L1', 'approval_id': str(row.pk), 'user_id': str(self.mgr_s.pk), 'reason': 'Role vacant'}
        self.assertEqual(self.api(self.surat_admin).post(url, body, format='json').status_code, 403)
        self.assertEqual(self.api(self.admin).post(url, {**body, 'reason': ''}, format='json').status_code, 400)
        self.assertEqual(self.api(self.admin).post(url, body, format='json').status_code, 200)
        from apps.accounts.models import AuditLog
        log = AuditLog.objects.get(action='payroll_approver_reassigned', object_id=str(cycle.pk))
        self.assertEqual(log.changes['reason'], 'Role vacant')
        # The administrator can't approve themselves; the reassigned approver can.
        self.assertEqual(self.approve(self.admin, cycle, 'L1').status_code, 403)
        self.assertEqual(self.approve(self.mgr_s, cycle, 'L1').status_code, 200)
        # L2 = Branch Admin of Surat only.
        self.assertEqual(self.approve(self.hyd_admin, cycle, 'L2').status_code, 403)
        self.assertEqual(self.approve(self.surat_admin, cycle, 'L2').status_code, 200)

    def test_branch_rule_wins_and_later_changes_do_not_touch_existing_cycles(self):
        self.rule(l1_type='reporting_manager', l1_condition='all', l2_type='branch_admin')
        self.rule(branch_id=str(self.hyd.pk), l1_type='employee', l1_user_id=str(self.mgr_h.pk),
                  l2_type='employee', l2_user_id=str(self.hyd_admin.pk))
        h = PayrollCycle.objects.get(pk=self.create_cycle(self.hyd_admin).data['data']['id'])
        self.assertEqual(h.approval_config['l1_type'], 'employee')
        self.rule(branch_id=str(self.hyd.pk), l1_type='reporting_manager', l2_type='branch_admin')
        h.refresh_from_db()
        self.assertEqual((h.approval_config['l1_type'], h.manager_approvals.get().manager_id),
                         ('employee', self.mgr_h.pk))

    def test_without_a_rule_the_original_workflow_is_unchanged(self):
        cycle = PayrollCycle.objects.get(pk=self.create_cycle(self.surat_admin).data['data']['id'])
        self.assertIsNone(cycle.approval_config)
        self.assertEqual(set(cycle.manager_approvals.values_list('manager_id', flat=True)), {self.mgr_s.pk})

    def test_only_administrators_change_rules_and_payroll_access(self):
        # Branch Admin role without settings.edit: neither rules nor payroll branch access.
        sba = self.api(self.surat_admin)
        self.assertEqual(sba.put(reverse('payroll-approval-rules'), {'l1_type': 'reporting_manager',
                                                                    'l2_type': 'branch_admin'},
                                 format='json').status_code, 403)
        self.assertEqual(sba.put(reverse('payroll-access-scopes'), {'user_id': str(self.surat_admin.pk),
                                                                   'scope': 'all'}, format='json').status_code, 403)


class PayrollAccessScopeTests(_BranchPayrollFixture):

    def test_selected_branches_widen_payroll_only(self):
        h = self.cycle(self.hyd)
        sba = self.api(self.surat_admin)
        self.assertEqual(sba.get(reverse('payroll-cycle-detail', args=[h.pk])).status_code, 403)
        r = self.api(self.admin).put(reverse('payroll-access-scopes'), {
            'user_id': str(self.surat_admin.pk), 'scope': 'selected', 'branch_ids': [str(self.hyd.pk)]},
            format='json')
        self.assertEqual(r.status_code, 200, r.data)
        me = sba.get(reverse('payroll-access-scope-me')).data['data']
        self.assertEqual(sorted(b['branch_name'] for b in me['branches']), ['PA Hyderabad', 'PA Surat'])
        self.assertEqual(sba.get(reverse('payroll-cycle-detail', args=[h.pk])).status_code, 200)
        self.assertEqual(len(sba.get(reverse('payroll-branch-status')).data['data']), 2)
        # Payroll scope gives no approval rights: the Hyderabad L2 is still Hyderabad's.
        h.attendance_approved_by_l1 = self.mgr_h
        h.save()
        self.rule(l1_type='reporting_manager', l2_type='branch_admin')
        h2 = self.create_cycle(self.surat_admin, branch_id=str(self.hyd.pk),
                               cycle_start='2026-03-01', cycle_end='2026-03-31', pay_date='2026-04-01')
        self.assertEqual(h2.status_code, 201, h2.data)
        self.assertEqual(self.api(self.admin).delete(
            reverse('payroll-access-scope-detail', args=[self.surat_admin.pk])).status_code, 200)
        self.assertEqual(sba.get(reverse('payroll-cycle-detail', args=[h.pk])).status_code, 403)

    def test_payroll_branches_open_attendance_view_only(self):
        role = make_role('pa_ba_att', permission_codenames=['payroll.view', 'attendance.view', 'attendance.edit',
                                                             'attendance.export'])
        role.can_manage_branch = True
        role.save()
        self.surat_admin.role = role
        self.surat_admin.save()
        sba = self.api(self.surat_admin)

        def branches(branch):
            r = sba.get(reverse('hr-attendance-list'), {'date': '2026-01-15', 'branch': branch})
            self.assertEqual(r.status_code, 200, r.data)
            return {row['branch'] for row in r.data['data']['results']}
        rec_h = AttendanceRecord.objects.get(employee=self.emp_h1)
        detail = reverse('hr-attendance-detail', args=[rec_h.pk])
        # Own branch only until a System Admin gives Hyderabad in Payroll Branch Access.
        self.assertEqual(branches('PA Hyderabad'), {'PA Surat'})
        self.assertEqual(branches(''), {'PA Surat'})
        self.assertEqual(sba.get(detail).status_code, 404)
        scope = PayrollAccessScope.objects.create(user=self.surat_admin, scope=PayrollAccessScope.SCOPE_SELECTED)
        scope.branches.add(self.hyd)
        self.assertEqual(branches('PA Hyderabad'), {'PA Hyderabad'})
        self.assertEqual(branches(''), {'PA Surat', 'PA Hyderabad'})      # All = own + given branches
        self.assertEqual(branches('PA Surat'), {'PA Surat'})
        stats = sba.get(reverse('hr-attendance-dashboard'), {'date': '2026-01-15', 'branch': 'PA Hyderabad'})
        self.assertEqual(stats.status_code, 200, stats.data)
        self.assertEqual(sba.get(detail).status_code, 200)
        # Export search and single-employee export reach the given branch too.
        self.emp_h1.employee_id = 'PAH001'
        self.emp_h1.save(update_fields=['employee_id'])
        found = sba.get(reverse('hr-attendance-list'), {'date': '2026-01-15', 'search': self.emp_h1.employee_id})
        self.assertEqual([r['employee_id'] for r in found.data['data']['results']], [self.emp_h1.employee_id])
        self.assertEqual(sba.get(reverse('hr-attendance-export'), {
            'date': '2026-01-15', 'employee': self.emp_h1.employee_id}).status_code, 200)
        # Viewing only: editing a Hyderabad record is still refused.
        self.assertEqual(sba.patch(detail, {'status': 'absent'}, format='json').status_code in (403, 404), True)

    def test_payroll_branches_cover_salary_setup_corrections_and_adjustments(self):
        from apps.payroll.models import EmployeeSalaryConfig, PayrollAdjustment
        sba = self.api(self.surat_admin)

        def assign(emp, date='2026-01-01'):
            return sba.post(reverse('employee-salary-list'), {
                'employee': str(emp.pk), 'annual_ctc': '480000', 'effective_from': date}, format='json')

        def adjust(emp):
            return sba.post(reverse('payroll-adjustment-list'), {
                'employee': str(emp.pk), 'month': '2026-01', 'type': 'addition', 'label': 'Incentive',
                'amount': '500'}, format='json')

        def listed_uuids():
            d = sba.get(reverse('employee-salary-list'), {'scope': 'employees'}).data['data']
            return {e['uuid'] for e in d['results']}
        # Own branch only (no Payroll Branch Access row): Hyderabad refused, Surat unchanged.
        self.assertEqual(assign(self.emp_s1).status_code, 201)
        self.assertEqual(assign(self.emp_h1).status_code, 403)
        self.assertEqual(adjust(self.emp_h1).status_code, 403)
        self.assertEqual(sba.get(reverse('employee-salary-history', args=[self.emp_h1.pk])).status_code, 403)
        self.assertNotIn(str(self.emp_h1.pk), listed_uuids())
        h_cfg = EmployeeSalaryConfig.objects.create(employee=self.emp_h1, annual_ctc='480000',
                                                    effective_from=datetime.date(2026, 2, 1))
        fix = lambda: sba.patch(reverse('employee-salary-detail', args=[h_cfg.pk]),
                                {'effective_from': '2026-01-10', 'reason': 'Wrong date.'}, format='json')
        self.assertEqual(fix().status_code, 403)

        # Given Hyderabad in Payroll Branch Access: salary setup, history, correction and adjustments open up.
        scope = PayrollAccessScope.objects.create(user=self.surat_admin, scope=PayrollAccessScope.SCOPE_SELECTED)
        scope.branches.add(self.hyd)
        self.assertIn(str(self.emp_h1.pk), listed_uuids())
        self.assertEqual(sba.get(reverse('employee-salary-history', args=[self.emp_h1.pk])).status_code, 200)
        self.assertEqual(fix().status_code, 200)
        self.assertEqual(adjust(self.emp_h1).status_code, 201)
        listed = {c['employee'] for c in sba.get(reverse('employee-salary-list')).data['data']['results']}
        self.assertIn(str(self.emp_h1.pk), {str(x) for x in listed})
        self.assertEqual(set(PayrollAdjustment.objects.values_list('employee__branch', flat=True)), {'PA Hyderabad'})
        # Never beyond the given branches: the Hyderabad admin (own branch only) still can't touch Surat.
        hba = self.api(self.hyd_admin)
        self.assertEqual(hba.post(reverse('employee-salary-list'), {
            'employee': str(self.emp_s2.pk), 'annual_ctc': '480000', 'effective_from': '2026-01-01'},
            format='json').status_code, 403)
        # Payroll access gives no salary rights without payroll.edit.
        viewer = make_user('pa.viewer@test.com', role=make_role('pa_viewer', permission_codenames=['payroll.view']),
                           branch=self.surat.branch_name)
        PayrollAccessScope.objects.create(user=viewer, scope=PayrollAccessScope.SCOPE_ALL)
        self.assertEqual(self.api(viewer).post(reverse('employee-salary-list'), {
            'employee': str(self.emp_h1.pk), 'annual_ctc': '480000', 'effective_from': '2026-03-01'},
            format='json').status_code, 403)

    def test_payroll_register_follows_payroll_branch_access(self):
        def payslip(cycle, emp):
            EmployeePayslip.objects.create(cycle=cycle, employee=emp, annual_ctc=Decimal('120000'),
                                           monthly_ctc=Decimal('10000'), basic=Decimal('10000'),
                                           gross_earnings=Decimal('10000'), net_pay=Decimal('10000'),
                                           total_working_days=26)
        done = PayrollCycle.STATUS_PAYSLIPS_GENERATED
        s, h = self.cycle(self.surat, status=done), self.cycle(self.hyd, status=done)
        wide = self.cycle(None, status=done, start=(datetime.date(2026, 3, 1), datetime.date(2026, 3, 31),
                                                    datetime.date(2026, 4, 1)))
        payslip(s, self.emp_s1)
        payslip(h, self.emp_h1)
        payslip(wide, self.emp_s2)
        get = lambda u, c: self.api(u).get(reverse('payroll-cycle-register', args=[c.pk])).status_code
        self.assertEqual((get(self.surat_admin, s), get(self.surat_admin, h), get(self.surat_admin, wide)),
                         (200, 403, 403))
        self.assertEqual(get(self.mgr_s, s), 403)                              # no payroll permission
        self.assertEqual((get(self.admin, s), get(self.admin, h), get(self.admin, wide)), (200, 200, 200))
        scope = PayrollAccessScope.objects.create(user=self.surat_admin, scope=PayrollAccessScope.SCOPE_SELECTED)
        scope.branches.add(self.hyd)
        self.assertEqual((get(self.surat_admin, h), get(self.surat_admin, wide)), (200, 403))
        scope.scope = PayrollAccessScope.SCOPE_ALL
        scope.save()
        self.assertEqual(get(self.surat_admin, wide), 200)
        # Older payslip (no saved details) of a branch run: the run's branch, not the current one.
        self.emp_h1.branch = self.surat.branch_name
        self.emp_h1.save(update_fields=['branch'])
        old = EmployeePayslip.objects.get(cycle=h, employee=self.emp_h1)
        d = self.api(self.admin).get(reverse('payslip-detail', args=[old.pk])).data['data']
        self.assertEqual((d['branch'], d['identity_is_current']), ('PA Hyderabad', True))

    def test_salary_setup_counts_filters_and_scope_use_one_dataset(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        from apps.payroll.models import EmployeeSalaryConfig
        url = reverse('employee-salary-list')
        emp_role = make_role('pa_employee')

        def setup(u, **params):
            r = self.api(u).get(url, {'scope': 'employees', **params})
            return r

        def add(n, branch_obj, with_ctc):
            for i in range(n):
                e = make_user(f'pa.ss{branch_obj.pk}.{with_ctc}.{i}@test.com', role=emp_role,
                              branch=branch_obj.branch_name, full_name=f'SS {branch_obj.pk} {with_ctc} {i}')
                if with_ctc:
                    EmployeeSalaryConfig.objects.create(employee=e, annual_ctc=Decimal('240000'),
                                                        effective_from=datetime.date(2027, 1, 1))  # future-dated counts
        base = setup(self.admin).data['data']['summary']
        add(20, self.surat, True)
        add(15, self.surat, False)
        add(3, self.hyd, True)
        make_user('pa.ss.inactive@test.com', role=emp_role, branch=self.surat.branch_name, is_active=False)
        make_user('pa.ss.sysadmin@test.com', role=make_role('system_admin'), branch=self.surat.branch_name)

        # Admin, all branches: counts cover every matching employee, not one page.
        d = setup(self.admin, page_size=10).data['data']
        self.assertEqual(d['summary'], {'total': base['total'] + 38, 'configured': base['configured'] + 23,
                                        'missing': base['missing'] + 15})
        self.assertEqual((d['count'], len(d['results'])), (d['summary']['total'], 10))
        self.assertIsNone(d['results'][0]['config'])                     # missing CTC listed first
        self.assertIn('PA Hyderabad', d['branch_options'])
        # Branch filter + search work together, on the same set as the counts.
        d = setup(self.admin, branch='PA Surat', search='SS').data['data']
        self.assertEqual(d['summary'], {'total': 35, 'configured': 20, 'missing': 15})
        self.assertTrue(all(r['branch'] == 'PA Surat' for r in d['results']))
        self.assertTrue(all(r['config'] is not None for r in d['results'] if ' True ' in r['full_name']))
        uuids = {r['uuid'] for r in setup(self.admin, search='SS', page_size=100).data['data']['results']}
        self.assertFalse(any(u.is_active is False or (u.role and u.role.name == 'system_admin')
                             for u in User.objects.filter(pk__in=uuids)))

        # Query count does not grow with the number of employees on the page
        # (both pages hold employees with and without CTC).
        with CaptureQueriesContext(connection) as small:
            setup(self.admin, page_size=45)
        with CaptureQueriesContext(connection) as large:
            setup(self.admin, page_size=70)
        self.assertEqual(len(small.captured_queries), len(large.captured_queries))

        # Branch Admin: own branch only; another branch is refused until given.
        sba = self.surat_admin
        d = setup(sba).data['data']
        self.assertEqual(d['branch_options'], ['PA Surat'])
        self.assertTrue(all(r['branch'] == 'PA Surat' for r in setup(sba, page_size=100).data['data']['results']))
        self.assertEqual(setup(sba, branch='PA Hyderabad').status_code, 403)
        scope = PayrollAccessScope.objects.create(user=sba, scope=PayrollAccessScope.SCOPE_SELECTED)
        scope.branches.add(self.hyd)
        d = setup(sba, branch='PA Hyderabad', search='SS').data['data']
        self.assertEqual(d['summary'], {'total': 3, 'configured': 3, 'missing': 0})
        self.assertEqual(sorted(setup(sba).data['data']['branch_options']), ['PA Hyderabad', 'PA Surat'])
        # No payroll permission: refused.
        self.assertEqual(setup(self.emp_s1).status_code, 403)

    def test_batch_processing_runs_only_fully_approved_branches(self):
        PayrollAccessScope.objects.create(user=self.surat_admin, scope=PayrollAccessScope.SCOPE_ALL)
        s = self.cycle(self.surat, status=PayrollCycle.STATUS_ATTENDANCE_APPROVED)
        h = self.cycle(self.hyd)
        url = reverse('payroll-process-batch')
        ids = [str(s.pk), str(h.pk)]
        preview = self.api(self.surat_admin).post(url, {'cycle_ids': ids}, format='json').data['data']['cycles']
        self.assertEqual({c['branch']: c['ready'] for c in preview}, {'PA Surat': True, 'PA Hyderabad': False})
        done = self.api(self.surat_admin).post(url, {'cycle_ids': ids, 'confirm': True},
                                               format='json').data['data']['cycles']
        self.assertEqual({c['branch']: c['processed'] for c in done}, {'PA Surat': True, 'PA Hyderabad': False})
        h.refresh_from_db()
        s.refresh_from_db()
        self.assertEqual((s.status, h.status), (PayrollCycle.STATUS_PAYSLIPS_GENERATED,
                                                PayrollCycle.STATUS_ATTENDANCE_PENDING))
        # Out-of-scope cycles are refused outright.
        self.assertEqual(self.api(self.hyd_admin).post(url, {'cycle_ids': ids}, format='json').status_code, 404)


class BranchAdminPayrollSettingsTests(_BranchPayrollFixture):
    """A Branch Admin whose role holds settings.edit manages only their own
    branch's approval rule and reassignments — never the company default,
    another branch, or anyone's payroll branch access."""

    def setUp(self):
        super().setUp()
        role = make_role('pa_branch_admin_s', permission_codenames=[
            'payroll.view', 'payroll.create', 'payroll.edit', 'settings.edit'])
        role.can_manage_branch = True
        role.save()
        self.sba = make_user('pa.sba2@test.com', role=role, branch=self.surat.branch_name)

    def test_own_branch_rule_only(self):
        c, url = self.api(self.sba), reverse('payroll-approval-rules')
        body = {'l1_type': 'reporting_manager', 'l2_type': 'branch_admin'}
        self.assertEqual(c.put(url, body, format='json').status_code, 403)                     # company default
        self.assertEqual(c.put(url, {**body, 'branch_id': str(self.hyd.pk)}, format='json').status_code, 403)
        self.assertEqual(c.put(url, {**body, 'branch_id': str(self.surat.pk)}, format='json').status_code, 200)
        self.rule(**body)
        hyd_rule = self.rule(branch_id=str(self.hyd.pk), **body).data['data']
        d = c.get(url).data['data']
        self.assertFalse(d['is_company_admin'])
        self.assertEqual({(r['branch']['branch_name'] if r['branch'] else None, r['editable']) for r in d['rules']},
                         {(None, False), ('PA Surat', True)})                              # Hyderabad not shown
        self.assertEqual(c.delete(reverse('payroll-approval-rule-detail', args=[hyd_rule['id']])).status_code, 403)
        # Payroll Branch Access: System Admin only. A Branch Admin with settings.edit
        # can't grant it to anyone, nor widen their own access.
        self.assertFalse(d['can_manage_access'])
        self.assertEqual(d['access_branches'], [])
        self.assertEqual(c.get(reverse('payroll-access-scopes')).status_code, 403)
        for scope in ({'scope': 'all'}, {'scope': 'selected', 'branch_ids': [str(self.hyd.pk)]}):
            self.assertEqual(c.put(reverse('payroll-access-scopes'), {'user_id': str(self.sba.pk), **scope},
                                   format='json').status_code, 403)
        self.assertFalse(PayrollAccessScope.objects.filter(user=self.sba).exists())
        # An existing assignment (made by a System Admin) is kept and can't be removed by them either.
        PayrollAccessScope.objects.create(user=self.sba, scope=PayrollAccessScope.SCOPE_SELECTED,
                                          updated_by=self.admin).branches.add(self.hyd)
        self.assertEqual(c.delete(reverse('payroll-access-scope-detail', args=[self.sba.pk])).status_code, 403)
        me = c.get(reverse('payroll-access-scope-me')).data['data']
        self.assertEqual(sorted(b['branch_name'] for b in me['branches']), ['PA Hyderabad', 'PA Surat'])

    def test_reassigns_only_on_own_branch(self):
        self.rule(l1_type='employee', l1_user_id=str(self.mgr_s.pk), l2_type='branch_admin')
        s = PayrollCycle.objects.get(pk=self.create_cycle(self.admin, branch_id=str(self.surat.pk)).data['data']['id'])
        h = PayrollCycle.objects.get(pk=self.create_cycle(self.admin, branch_id=str(self.hyd.pk)).data['data']['id'])
        body = {'level': 'L1', 'user_id': str(self.emp_s1.pk), 'reason': 'Approver on leave'}
        c = self.api(self.sba)
        self.assertEqual(c.post(reverse('payroll-reassign-approver', args=[h.pk]),
                                {**body, 'approval_id': str(h.manager_approvals.get().pk)}, format='json').status_code, 403)
        self.assertEqual(c.post(reverse('payroll-reassign-approver', args=[s.pk]),
                                {**body, 'approval_id': str(s.manager_approvals.get().pk)}, format='json').status_code, 200)


class SamePersonBothLevelsTests(_BranchPayrollFixture):

    def test_one_employee_can_be_l1_and_l2(self):
        self.rule(l1_type='employee', l1_user_id=str(self.checker.pk),
                  l2_type='employee', l2_user_id=str(self.checker.pk))
        cycle = PayrollCycle.objects.get(pk=self.create_cycle(self.surat_admin).data['data']['id'])
        self.assertEqual(self.approve(self.checker, cycle, 'L1').status_code, 200)
        pending = self.api(self.checker).get(reverse('payroll-pending-approval')).data['data']
        self.assertEqual([c['id'] for c in pending], [str(cycle.pk)])             # now waiting for their L2
        self.assertEqual(self.approve(self.checker, cycle, 'L2').status_code, 200)
        cycle.refresh_from_db()
        self.assertEqual(cycle.status, PayrollCycle.STATUS_ATTENDANCE_APPROVED)


class AttendanceApprovalHistoryTests(_BranchPayrollFixture):

    def test_history_is_scoped_paginated_and_excludes_pending(self):
        months = [(datetime.date(2026, m, 1), datetime.date(2026, m, 28), datetime.date(2026, m, 28))
                  for m in (1, 2, 3)]
        done = [self.cycle(self.surat, status=PayrollCycle.STATUS_ATTENDANCE_APPROVED, start=p) for p in months]
        self.cycle(self.surat, start=(datetime.date(2026, 4, 1), datetime.date(2026, 4, 28),
                                      datetime.date(2026, 4, 28)))                    # still pending
        self.cycle(self.hyd, status=PayrollCycle.STATUS_PAID)                          # other branch
        for c in done:
            c.manager_approvals.create(manager=self.mgr_s, approved_at=c.created_at)
        url = reverse('payroll-approval-history')
        d = self.api(self.surat_admin).get(url, {'page_size': 2}).data['data']        # payroll admin of Surat
        self.assertEqual((d['count'], d['total_pages'], len(d['results'])), (3, 2, 2))
        self.assertEqual(d['results'][0]['cycle_start'], '2026-03-01')                # newest first
        mine = self.api(self.mgr_s).get(url).data['data']['results']                   # approver: own rows
        self.assertEqual(len(mine), 3)
        self.assertTrue(all(r['my_approved_at'] for r in mine))
        self.assertEqual(self.api(self.mgr_h).get(url).data['data']['count'], 0)       # took no part
        self.assertEqual(self.api(self.admin).get(url).data['data']['count'], 4)       # company admin: all branches


class CrossBranchApproverTests(_BranchPayrollFixture):
    """Approver dropdowns search the server (no 50-employee cap); one person can
    approve L1 and L2 for several branches; L1 by role stays within the branch."""

    def setUp(self):
        super().setUp()
        role = make_role('pa_people_emp')
        self.priya = make_user('pa.priya@test.com', role=role, branch=self.surat.branch_name,
                               full_name='Priya Crossbranch', employee_id='PCX001')
        for i in range(60):                                        # 60 newer joiners
            make_user(f'pa.newer{i}@test.com', role=role, branch=self.surat.branch_name,
                      full_name=f'Newer Joiner {i}', employee_id=f'PNJ{i:03d}')
        self.url = reverse('payroll-people-search')

    def search(self, u, q, **extra):
        return self.api(u).get(self.url, {'q': q, **extra})

    def test_search_finds_anyone_with_each_screen_permission(self):
        r = self.search(self.admin, 'crossbranch', purpose='rules')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data['data'], [{'id': str(self.priya.pk), 'name': 'Priya Crossbranch',
                                           'employee_id': 'PCX001', 'branch': 'PA Surat'}])
        self.assertEqual(self.search(self.admin, 'PCX001', purpose='access').data['data'][0]['id'], str(self.priya.pk))
        self.assertEqual(len(self.search(self.admin, 'Newer', purpose='rules').data['data']), 20)   # capped list
        self.assertEqual(self.search(self.admin, '', purpose='rules').data['data'], [])
        # Branch Admin with rule rights: own branch (+ Payroll Branch Access branches) only.
        sba = make_user('pa.sba3@test.com', role=self._ba_settings_role(), branch=self.surat.branch_name)
        self.assertEqual(len(self.search(sba, 'crossbranch', purpose='rules').data['data']), 1)
        hyd_name = self.emp_h1.full_name
        self.assertFalse(any(p['id'] == str(self.emp_h1.pk)
                             for p in self.search(sba, hyd_name, purpose='rules').data['data']))
        self.assertEqual(self.search(sba, 'crossbranch', purpose='access').status_code, 403)   # System Admin only
        # No rule rights at all: refused; unknown purpose: refused.
        self.assertEqual(self.search(self.emp_s1, 'crossbranch', purpose='rules').status_code, 403)
        self.assertEqual(self.search(self.admin, 'x', purpose='other').status_code, 400)
        # Reassign: needs reassign rights on that cycle.
        h = self.cycle(self.hyd)
        self.assertEqual(self.search(self.admin, 'crossbranch', purpose='reassign', cycle=str(h.pk)).status_code, 200)
        self.assertEqual(self.search(sba, 'crossbranch', purpose='reassign', cycle=str(h.pk)).status_code, 403)

    def _ba_settings_role(self):
        role = make_role('pa_ba_settings', permission_codenames=['payroll.view', 'settings.edit'])
        role.can_manage_branch = True
        role.save()
        return role

    def test_one_person_approves_both_levels_for_two_branches(self):
        for emp, code in ((self.emp_h1, 'PEH1'), (self.emp_s1, 'PES1')):
            emp.employee_id = code
            emp.save(update_fields=['employee_id'])
        for branch in (self.surat, self.hyd):
            self.rule(branch_id=str(branch.pk), l1_type='employee', l1_user_id=str(self.priya.pk),
                      l2_type='employee', l2_user_id=str(self.priya.pk))
        resp = self.create_cycle(self.admin, branch_id=str(self.hyd.pk))
        self.assertEqual(resp.status_code, 201, resp.data)
        cycle = PayrollCycle.objects.get(pk=resp.data['data']['id'])
        pending = self.api(self.priya).get(reverse('payroll-pending-approval')).data['data']
        self.assertIn(str(cycle.pk), [str(c['id']) for c in pending])
        summary = self.summary(self.priya, cycle)
        self.assertEqual(summary.status_code, 200)
        names = [e['employee_id'] for e in summary.data['data']['employees']]
        self.assertIn(self.emp_h1.employee_id, names)
        self.assertNotIn(self.emp_s1.employee_id, names)                       # only the cycle's branch
        self.assertEqual(self.approve(self.priya, cycle, 'L1').status_code, 200)
        self.assertTrue(Notification.objects.filter(user=self.priya, module='payroll').exists())
        self.assertEqual(self.approve(self.priya, cycle, 'L2').status_code, 200)
        cycle.refresh_from_db()
        self.assertEqual(cycle.status, PayrollCycle.STATUS_ATTENDANCE_APPROVED)
        # Approver only: no payroll processing.
        self.assertEqual(self.api(self.priya).post(reverse('payroll-process', args=[cycle.pk])).status_code, 403)

    def test_role_based_l1_only_includes_the_cycle_branch(self):
        checker_h = make_user('pa.chk.h@test.com', role=self.checker_role, branch=self.hyd.branch_name)
        self.rule(branch_id=str(self.hyd.pk), l1_type='role', l1_role_id=str(self.checker_role.pk),
                  l1_condition='all', l2_type='branch_admin')
        cycle = PayrollCycle.objects.get(pk=self.create_cycle(self.admin, branch_id=str(self.hyd.pk)).data['data']['id'])
        self.assertEqual(set(cycle.manager_approvals.values_list('manager_id', flat=True)), {checker_h.pk})
        # An explicitly chosen person from another branch is still allowed.
        self.rule(branch_id=str(self.hyd.pk), l1_type='employee', l1_user_id=str(self.checker.pk), l2_type='branch_admin')
        cycle2 = PayrollCycle.objects.get(pk=self.create_cycle(
            self.admin, branch_id=str(self.hyd.pk), cycle_start='2026-03-01', cycle_end='2026-03-31',
            pay_date='2026-04-01').data['data']['id'])
        self.assertEqual(list(cycle2.manager_approvals.values_list('manager_id', flat=True)), [self.checker.pk])



class AutomaticPayrollCycleTests(_BranchPayrollFixture):
    """Payroll Settings → automatic cycles (off by default): the cycle is created the day
    after the configured period ends (catch-up until the pay date), by the branch's Branch
    Admin (else the System Admin, with HR told), never twice and never after HR cancelled
    it. Approvals, processing, Dispatch and Mark Paid stay manual. Paid cycles close when
    the query window has passed and no query is open."""

    def setUp(self):
        super().setUp()
        from apps.accounts.models import Role
        from apps.payroll.models import EmployeeSalaryConfig
        sa_role, _ = Role.objects.get_or_create(name='system_admin', defaults={'display_name': 'System Admin'})
        self.sysadmin = make_user('pa.sys@test.com', role=sa_role, full_name='Sys Admin')
        # Settings: 25th → 24th, paid on the 30th (the model defaults).
        PayrollSettings.objects.update(cycle_start_day=25, cycle_end_day=24, pay_day=30, auto_cycle_mode='branch')
        for emp in (self.emp_s1, self.emp_h1):
            EmployeeSalaryConfig.objects.create(employee=emp, annual_ctc=Decimal('360000'),
                                                effective_from=datetime.date(2025, 1, 1))

    def run_job(self, day):
        from apps.payroll.tasks import create_due_cycles
        return create_due_cycles(today=day)

    def auto_cycles(self):
        return PayrollCycle.objects.filter(cycle_start=datetime.date(2025, 12, 25), cycle_end=datetime.date(2026, 1, 24))

    def test_period_follows_the_configured_days(self):
        from apps.payroll.tasks import payroll_period
        s = PayrollSettings.objects.first()
        self.assertEqual(payroll_period(s, 2026, 1),
                         (datetime.date(2025, 12, 25), datetime.date(2026, 1, 24), datetime.date(2026, 1, 30)))
        s.cycle_start_day, s.cycle_end_day, s.pay_day = 1, 31, 31
        self.assertEqual(payroll_period(s, 2028, 2),                           # leap February, capped days
                         (datetime.date(2028, 2, 1), datetime.date(2028, 2, 29), datetime.date(2028, 2, 29)))
        self.assertEqual(payroll_period(s, 2026, 4)[1], datetime.date(2026, 4, 30))

    def test_off_by_default_creates_nothing(self):
        PayrollSettings.objects.update(auto_cycle_mode='')
        self.assertEqual(self.run_job(datetime.date(2026, 1, 25)), {'mode': 'off'})
        self.assertFalse(PayrollCycle.objects.exists())

    def test_branch_cycles_created_by_each_branch_admin_once(self):
        from apps.accounts.models import AuditLog
        out = self.run_job(datetime.date(2026, 1, 25))                        # the day after the period ends
        self.assertEqual(sorted(out['created']), ['PA Hyderabad', 'PA Surat'])
        cycles = {c.branch.branch_name: c for c in self.auto_cycles().select_related('branch')}
        self.assertEqual((cycles['PA Surat'].created_by, cycles['PA Hyderabad'].created_by),
                         (self.surat_admin, self.hyd_admin))
        surat = cycles['PA Surat']
        self.assertEqual((surat.status, surat.pay_date), (PayrollCycle.STATUS_ATTENDANCE_PENDING, datetime.date(2026, 1, 30)))
        log = AuditLog.objects.get(action='payroll_cycle_created', object_id=str(surat.pk))
        self.assertEqual((log.changes['source'], log.changes['creator_rule'], log.user), ('automatic', 'branch_admin',
                                                                                         self.surat_admin))
        self.assertTrue(surat.manager_approvals.filter(manager=self.mgr_s).exists())    # approvers seeded
        self.assertTrue(Notification.objects.filter(user=self.mgr_s, module='payroll').exists())
        again = self.run_job(datetime.date(2026, 1, 26))                      # retry / next day
        self.assertEqual(sorted(again['existing']), ['PA Hyderabad', 'PA Surat'])
        self.assertEqual(self.auto_cycles().count(), 2)
        # HR cancels Surat's: it is never recreated.
        r = self.api(self.admin).post(reverse('payroll-cancel-cycle', args=[surat.pk]), {'reason': 'Run manually'},
                                      format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertIn('PA Surat', self.run_job(datetime.date(2026, 1, 27))['existing'])
        self.assertEqual(self.auto_cycles().filter(branch=self.surat).count(), 1)
        # Branches without payroll employees get no cycle.
        self.assertFalse(PayrollCycle.objects.exclude(branch__in=[self.surat, self.hyd]).exists())

    def test_catch_up_until_the_pay_date_then_stops(self):
        # Jan 24: the period ending today is not over; the previous one is past its pay date.
        self.assertEqual(self.run_job(datetime.date(2026, 1, 24))['skipped'], 'past pay date')
        self.assertFalse(self.auto_cycles().exists())
        self.assertEqual(len(self.run_job(datetime.date(2026, 1, 30))['created']), 2)  # missed days, still in time
        PayrollCycle.objects.all().delete()
        self.assertEqual(self.run_job(datetime.date(2026, 1, 31))['skipped'], 'past pay date')
        self.assertFalse(PayrollCycle.objects.exists())

    def test_fallback_to_system_admin_tells_hr(self):
        self.hyd_admin.is_active = False
        self.hyd_admin.save(update_fields=['is_active'])
        self.run_job(datetime.date(2026, 1, 25))
        hyd = self.auto_cycles().get(branch=self.hyd)
        self.assertEqual(hyd.created_by, self.sysadmin)
        from apps.accounts.models import AuditLog
        self.assertEqual(AuditLog.objects.get(action='payroll_cycle_created', object_id=str(hyd.pk))
                         .changes['creator_rule'], 'system_admin_fallback')
        self.assertTrue(Notification.objects.filter(user=self.admin, title='Payroll Cycle Created Without a Branch Admin')
                        .exists())

    def test_company_wide_mode_and_overlap_with_manual_cycles(self):
        PayrollSettings.objects.update(auto_cycle_mode='company')
        self.cycle(self.surat, start=(datetime.date(2025, 12, 25), datetime.date(2026, 1, 24), datetime.date(2026, 1, 30)))
        out = self.run_job(datetime.date(2026, 1, 25))
        self.assertEqual(out['overlap'], ['company-wide'])                    # a branch cycle exists: none created
        PayrollCycle.objects.all().delete()
        out = self.run_job(datetime.date(2026, 1, 25))
        cycle = self.auto_cycles().get()
        self.assertEqual((out['created'], cycle.branch, cycle.created_by), (['company-wide'], None, self.sysadmin))

    def test_no_system_admin_reports_failure_and_creates_nothing(self):
        self.sysadmin.delete()
        self.surat_admin.is_active = self.hyd_admin.is_active = False
        self.surat_admin.save(update_fields=['is_active'])
        self.hyd_admin.save(update_fields=['is_active'])
        out = self.run_job(datetime.date(2026, 1, 25))
        self.assertEqual(sorted(out['failed']), ['PA Hyderabad', 'PA Surat'])
        self.assertFalse(PayrollCycle.objects.exists())
        self.assertTrue(Notification.objects.filter(user=self.admin, title='Automatic Payroll Cycle Failed').exists())

    def test_branch_admin_stays_in_their_branch(self):
        self.run_job(datetime.date(2026, 1, 25))
        hyd = self.auto_cycles().get(branch=self.hyd)
        self.assertEqual(self.api(self.surat_admin).post(reverse('payroll-process', args=[hyd.pk])).status_code, 403)
        self.assertEqual(self.api(self.surat_admin).get(reverse('payroll-cycle-detail', args=[hyd.pk])).status_code, 403)
        self.assertEqual(self.approve(self.surat_admin, hyd, 'L2').status_code, 403)

    def test_paid_cycles_close_after_the_query_window_unless_a_query_is_open(self):
        from django.utils import timezone
        from apps.accounts.models import AuditLog
        from apps.payroll.models import PayslipQuery
        from apps.payroll.tasks import close_paid_cycles
        now = timezone.now()
        past = now - datetime.timedelta(hours=1)
        paid = self.cycle(self.surat, status=PayrollCycle.STATUS_PAID)
        open_q = self.cycle(self.hyd, status=PayrollCycle.STATUS_PAID)
        window = self.cycle(self.surat, status=PayrollCycle.STATUS_QUERY_WINDOW_OPEN,
                            start=(datetime.date(2026, 2, 1), datetime.date(2026, 2, 28), datetime.date(2026, 3, 1)))
        PayrollCycle.objects.filter(pk__in=[paid.pk, open_q.pk, window.pk]).update(query_window_closes_at=past)
        slip = EmployeePayslip.objects.create(cycle=open_q, employee=self.emp_h1, status=EmployeePayslip.STATUS_SENT,
                                              annual_ctc=Decimal('360000'), monthly_ctc=Decimal('30000'))
        PayslipQuery.objects.create(payslip=slip, raised_by=self.emp_h1, description='Basic looks wrong')
        self.assertEqual(close_paid_cycles(now=now)['closed'], [str(paid.pk)])
        statuses = dict(PayrollCycle.objects.values_list('pk', 'status'))
        self.assertEqual((statuses[paid.pk], statuses[open_q.pk], statuses[window.pk]),
                         ('closed', 'paid', 'query_window_open'))             # not paid yet: never closed
        self.assertEqual(AuditLog.objects.get(action='payroll_cycle_closed').changes['source'], 'automatic')
        r = self.api(self.admin).post(reverse('payroll-mark-paid', args=[paid.pk]))
        self.assertEqual(r.status_code, 400)                                   # Mark Paid refuses a closed cycle
        PayslipQuery.objects.update(status=PayslipQuery.STATUS_RESOLVED)
        self.assertEqual(close_paid_cycles(now=now)['closed'], [str(open_q.pk)])
        PayrollSettings.objects.update(auto_cycle_mode='')
        PayrollCycle.objects.filter(pk=paid.pk).update(status=PayrollCycle.STATUS_PAID)
        self.assertEqual(close_paid_cycles(now=now), {'mode': 'off'})          # off: never closes

    def test_setting_is_editable_and_validated(self):
        url = reverse('payroll-settings')
        r = self.api(self.admin).put(url, {'auto_cycle_mode': 'company'}, format='json')
        self.assertEqual((r.status_code, r.data['data']['auto_cycle_mode']), (200, 'company'), r.data)
        self.assertEqual(self.api(self.admin).put(url, {'auto_cycle_mode': 'weekly'}, format='json').status_code, 400)


class CycleReferenceTests(_BranchPayrollFixture):
    """Readable cycle references (display only): <branch code>-<MON>-<YYYY>, numbered per branch and
    salary month by creation (cancelled included); Branch Payroll Status picks the cycle deterministically
    and lists earlier cycles still open — within the user's branch scope."""

    NOV = (datetime.date(2026, 11, 1), datetime.date(2026, 11, 30), datetime.date(2026, 12, 15))

    def make(self, branch, start, end, status=PayrollCycle.STATUS_ATTENDANCE_PENDING):
        return PayrollCycle.objects.create(cycle_start=start, cycle_end=end, pay_date=end, branch=branch,
                                           status=status, created_by=self.admin)

    def test_reference_format_numbering_and_salary_month(self):
        from apps.payroll.models import cycle_reference, cycle_references
        d = datetime.date
        h = self.make(self.hyd, d(2026, 11, 1), d(2026, 11, 30))
        s1 = self.make(self.surat, d(2026, 10, 1), d(2026, 10, 30), PayrollCycle.STATUS_CANCELLED)
        s2 = self.make(self.surat, d(2026, 10, 1), d(2026, 10, 30), PayrollCycle.STATUS_QUERY_WINDOW_OPEN)
        custom = self.make(self.surat, d(2026, 10, 26), d(2026, 11, 25))      # salary month = November
        company = PayrollCycle.objects.create(cycle_start=d(2026, 11, 1), cycle_end=d(2026, 11, 30),
                                              pay_date=d(2026, 12, 1), branch=None, created_by=self.admin)
        refs = cycle_references([h, s1, s2, custom, company])
        self.assertEqual(refs, {h.pk: 'PH01-NOV-2026', s1.pk: 'PS01-OCT-2026', s2.pk: 'PS01-OCT-2026-2',
                                custom.pk: 'PS01-NOV-2026', company.pk: 'ALL-NOV-2026'})
        self.assertEqual(cycle_reference(s2), 'PS01-OCT-2026-2')            # same on its own
        PayrollCycle.objects.filter(pk=s1.pk).update(status=PayrollCycle.STATUS_CANCELLED)
        self.make(self.surat, d(2026, 10, 1), d(2026, 10, 30))                # a later re-run
        self.assertEqual(cycle_reference(s2), 'PS01-OCT-2026-2')            # never renumbered

    def test_serializer_list_and_detail_agree(self):
        h = self.make(self.hyd, *self.NOV[:2])
        s = self.make(self.surat, *self.NOV[:2])
        api = self.api(self.admin)
        listed = {c['id']: c['reference'] for c in api.get(reverse('payroll-cycle-list')).data['data']['results']}
        self.assertEqual((listed[str(h.pk)], listed[str(s.pk)]), ('PH01-NOV-2026', 'PS01-NOV-2026'))
        detail = api.get(reverse('payroll-cycle-detail', args=[h.pk])).data['data']
        self.assertEqual((detail['id'], detail['reference']), (str(h.pk), 'PH01-NOV-2026'))   # UUID unchanged

    def test_branch_status_latest_tie_break_and_older_open(self):
        d = datetime.date
        old_open = self.make(self.hyd, d(2026, 8, 1), d(2026, 8, 30))
        self.make(self.hyd, d(2026, 9, 1), d(2026, 9, 30), PayrollCycle.STATUS_PAID)          # finished: not listed
        first = self.make(self.hyd, *self.NOV[:2])
        second = self.make(self.hyd, *self.NOV[:2], status=PayrollCycle.STATUS_PAYSLIPS_GENERATED)  # same start
        self.make(self.hyd, d(2026, 12, 1), d(2026, 12, 30), PayrollCycle.STATUS_CANCELLED)  # ignored
        rows = {r['branch_code']: r for r in self.api(self.admin).get(reverse('payroll-branch-status')).data['data']}
        hyd = rows['PH01']
        self.assertEqual((hyd['cycle_id'], hyd['cycle_reference']), (str(second.pk), 'PH01-NOV-2026-2'))
        self.assertEqual([(o['cycle_id'], o['cycle_reference']) for o in hyd['older_open_cycles']],
                         [(str(old_open.pk), 'PH01-AUG-2026'), (str(first.pk), 'PH01-NOV-2026')])
        self.assertEqual((rows['PS01']['cycle_id'], rows['PS01']['older_open_cycles']), (None, []))

    def test_branch_status_keeps_branch_scope(self):
        self.make(self.hyd, *self.NOV[:2])
        self.make(self.surat, *self.NOV[:2])
        rows = self.api(self.surat_admin).get(reverse('payroll-branch-status')).data['data']
        self.assertEqual([r['branch_code'] for r in rows], ['PS01'])
        self.assertEqual(rows[0]['cycle_reference'], 'PS01-NOV-2026')
