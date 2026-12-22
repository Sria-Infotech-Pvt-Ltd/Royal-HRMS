"""Employment separation after the approved last working day (Phase 1).

Covers: notice -> separated timing (IST, day after the last working day), the rollout
boundary (server switch + company start date, backlog untouched), the daily job
(idempotent, re-runnable), login / per-request / refresh refusal, old tokens never
valid again after reactivation, pending requests and approvals of the departed
employee, approver resolution, notice-period date limits, HR withdraw / change of the
last working day, Termination / Absconding, the backlog API and HR processing, the
settings endpoint, and the separation.terminate permission seed.
"""
from __future__ import annotations

import time
from datetime import timedelta
from importlib import import_module
from types import SimpleNamespace
from unittest import mock

from django.apps import apps as django_apps
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import AuditLog, Permission, RolePermission, User
from apps.accounts.services_approval import _only_eligible
from apps.accounts.tests import _login
from apps.hrms import services_separation as sep
from apps.hrms.models import (
    REQ_APPROVED, REQ_CANCELLED, REQ_L2_PENDING, REQ_PENDING, SEP_APPROVED, SEP_WITHDRAWN,
    LeaveRequest, SeparationActivity, SeparationApprovalStage, SeparationDateChange, SeparationRequest,
    SeparationSettings, WorkFromHomeRequest,
)

TODAY = timezone.localdate()
ON = override_settings(AUTO_SEPARATION_ALLOWED=True)


def _days(n):
    return TODAY + timedelta(days=n)


def _approved(employee, last_day, kind='resignation', **extra):
    req = SeparationRequest.objects.create(
        employee=employee, separation_type=kind, reason='personal_reason',
        request_date=min(last_day, TODAY) - timedelta(days=30), proposed_last_working_day=last_day,
        status=SEP_APPROVED, **extra)
    sep.on_separation_approved(req)
    employee.refresh_from_db()
    return req


def _auto_from(day):
    row = SeparationSettings.get()
    row.auto_separation_from = day
    row.save()


def _bearer_auth(token):
    """CookieJWTAuthentication for a Bearer-header request (mobile / voice clients)."""
    from rest_framework.test import APIRequestFactory
    from apps.accounts.authentication import CookieJWTAuthentication
    request = APIRequestFactory().get('/api/employees/me/', HTTP_AUTHORIZATION=f'Bearer {token}')
    return CookieJWTAuthentication().authenticate(request)


def _leave(employee, start, end, status=REQ_PENDING, l1=None, l2=None):
    return LeaveRequest.objects.create(employee=employee, leave_type='casual', start_date=start, end_date=end,
                                       total_days=(end - start).days + 1, reason='Family function at home',
                                       status=status, l1_approver=l1, l2_approver=l2)


class Base(TestCase):
    def setUp(self):
        cache.clear()
        self.hr_role = make_role('sep_hr', permission_codenames=['separation.approve', 'employees.view', 'leave.approve'])
        self.mgr_role = make_role('sep_mgr', permission_codenames=['leave.approve'], can_manage_team=True)
        self.badmin_role = make_role('sep_badmin', permission_codenames=['separation.approve'])
        self.badmin_role.can_manage_branch = True
        self.badmin_role.save()
        self.emp_role = make_role('sep_emp', permission_codenames=['attendance.view'])
        self.hr = make_user('sep.hr@test.com', role=self.hr_role, branch='Alpha', employee_id='SH1', full_name='Hema HR')
        self.manager = make_user('sep.mgr@test.com', role=self.mgr_role, branch='Alpha', employee_id='SM1')
        self.badmin = make_user('sep.ba@test.com', role=self.badmin_role, branch='Alpha', employee_id='SB1')
        self.emp = make_user('sep.emp@test.com', role=self.emp_role, branch='Alpha', employee_id='SE1',
                             full_name='Ravi Kumar')
        User.objects.filter(pk=self.emp.pk).update(hr=self.hr, reporting_manager=self.manager)
        self.emp.refresh_from_db()

    def client_for(self, user):
        c = APIClient()
        _login(c, user.email)
        return c


class TimingAndBoundaryTests(Base):
    def test_access_kept_on_last_working_day_and_blocked_from_next_day_when_enabled(self):
        _auto_from(_days(-30))
        with ON:
            _approved(self.emp, TODAY)
            self.assertIsNone(sep.separation_block(self.emp))                        # last working day: normal
            self.assertIsNotNone(sep.separation_block(self.emp, today=_days(1)))     # from 00:00 next day
            self.emp.refresh_from_db()
            self.assertEqual(self.emp.separation_status, User.SEPARATION_NOTICE)

    def test_nothing_enforced_while_server_switch_is_off(self):
        _auto_from(_days(-30))
        _approved(self.emp, _days(-2))
        self.assertIsNone(sep.separation_block(self.emp))
        self.assertEqual(sep.process_due_separations(), {'enabled': False})
        self.assertEqual(self.client_for(self.emp).get(reverse('my-profile')).status_code, 200)

    def test_backlog_before_start_date_is_never_locked_out_or_auto_processed(self):
        _approved(self.emp, _days(-40))                    # approved before rollout
        _auto_from(_days(-10))
        with ON:
            self.assertIsNone(sep.separation_block(self.emp))
            self.assertEqual(sep.process_due_separations()['separated'], 0)
            self.assertEqual(self.client_for(self.emp).get(reverse('my-profile')).status_code, 200)
            self.assertEqual([r.employee_id for r in sep.backlog_queryset()], [self.emp.pk])


@ON
class DailyJobTests(Base):
    def setUp(self):
        super().setUp()
        _auto_from(_days(-30))

    def test_separates_once_keeps_records_and_face_data(self):
        req = _approved(self.emp, _days(-1))
        with mock.patch('apps.attendance.services_face_lifecycle.purge_face_data_for_employee') as purge:
            self.assertEqual(sep.process_due_separations(), {'enabled': True, 'separated': 1, 'failed': 0})
            self.assertEqual(sep.process_due_separations()['separated'], 0)        # re-run: nothing more
        purge.assert_not_called()
        self.emp.refresh_from_db()
        req.refresh_from_db()
        self.assertFalse(self.emp.is_active)
        self.assertEqual(self.emp.separation_status, User.SEPARATION_SEPARATED)
        self.assertIsNotNone(self.emp.separated_at)
        self.assertIsNotNone(self.emp.tokens_valid_after)
        self.assertIsNotNone(req.separated_at)
        self.assertIsNone(req.separated_by)
        self.assertTrue(User.objects.filter(pk=self.emp.pk).exists())
        self.assertTrue(SeparationActivity.objects.filter(request=req, message__contains='separated automatically').exists())
        self.assertTrue(AuditLog.objects.filter(action='employee_separated', object_id=str(req.pk)).exists())

    def test_future_last_day_not_processed_and_notice_dates_synced(self):
        req = SeparationRequest.objects.create(
            employee=self.emp, separation_type='resignation', reason='personal_reason', request_date=TODAY,
            proposed_last_working_day=_days(10), status=SEP_APPROVED)       # approved before this release
        self.assertEqual(sep.process_due_separations()['separated'], 0)
        self.emp.refresh_from_db()
        self.assertTrue(self.emp.is_active)
        self.assertEqual((self.emp.employment_end_date, self.emp.separation_status),
                         (req.proposed_last_working_day, User.SEPARATION_NOTICE))

    def test_a_failing_employee_does_not_stop_the_others(self):
        other = make_user('sep.other@test.com', role=self.emp_role, branch='Alpha', employee_id='SE2')
        _approved(self.emp, _days(-1))
        _approved(other, _days(-1))
        real = sep.separate_employee
        calls = []

        def flaky(req, **kw):
            calls.append(req.employee_id)
            if req.employee_id == self.emp.pk:
                raise RuntimeError('boom')
            return real(req, **kw)
        with mock.patch.object(sep, 'separate_employee', side_effect=flaky):
            self.assertEqual(sep.process_due_separations(), {'enabled': True, 'separated': 1, 'failed': 1})
        with mock.patch.object(sep, 'separate_employee', side_effect=real):  # retry later picks up the failed one
            self.assertEqual(sep.process_due_separations()['separated'], 1)

    def test_task_is_a_noop_with_the_server_switch_off(self):
        from apps.hrms.tasks import process_due_separations
        with override_settings(AUTO_SEPARATION_ALLOWED=False):
            self.assertEqual(process_due_separations.run(), {})


@ON
class AuthenticationTests(Base):
    def setUp(self):
        super().setUp()
        _auto_from(_days(-30))

    def test_login_api_and_refresh_refused_after_separation(self):
        c = self.client_for(self.emp)
        refresh = c.cookies['royal_refresh_token'].value
        access = c.cookies['royal_access_token'].value
        self.assertEqual(_bearer_auth(access)[0], self.emp)                # valid before separation
        _approved(self.emp, _days(-1))
        # Backstop: the job has not run yet, the date alone blocks.
        self.assertEqual(c.get(reverse('my-profile')).status_code, 401)
        self.assertIsNone(_bearer_auth(access))                       # mobile / voice: Bearer header
        r = APIClient().post(reverse('token-refresh'), {'refresh': refresh}, format='json')
        self.assertEqual(r.status_code, 401)
        login = APIClient().post(reverse('login'), {'company_code': 'TESTCO', 'email': self.emp.email,
                                                    'password': 'TestPass123!'}, format='json')
        self.assertEqual(login.status_code, 403)
        self.assertIn('employment ended', login.data['message'])
        sep.process_due_separations()
        login = APIClient().post(reverse('login'), {'company_code': 'TESTCO', 'email': self.emp.email,
                                                    'password': 'TestPass123!'}, format='json')
        self.assertEqual(login.status_code, 403)
        self.assertIn('employment ended', login.data['message'])

    def test_refresh_refused_for_a_manually_deactivated_account(self):
        c = self.client_for(self.emp)
        refresh = c.cookies['royal_refresh_token'].value
        User.objects.filter(pk=self.emp.pk).update(is_active=False)
        r = APIClient().post(reverse('token-refresh'), {'refresh': refresh}, format='json')
        self.assertEqual(r.status_code, 401)

    def test_old_tokens_stay_invalid_after_reactivation(self):
        admin = make_user('sep.admin@test.com', role=make_role('sep_admin', permission_codenames=[
            'employees.edit', 'employees.view', 'settings.edit']), employee_id='SA1')
        c = self.client_for(self.emp)
        old_access = c.cookies['royal_access_token'].value
        old_refresh = c.cookies['royal_refresh_token'].value
        a = self.client_for(admin)
        url = reverse('employee-detail', args=['SE1'])
        self.assertEqual(a.patch(url, {'is_active': False}, format='json').status_code, 200)
        self.assertEqual(a.patch(url, {'is_active': True}, format='json').status_code, 200)
        stale = APIClient()
        stale.cookies['royal_access_token'] = old_access
        self.assertEqual(stale.get(reverse('my-profile')).status_code, 401)
        self.assertIsNone(_bearer_auth(old_access))
        self.assertEqual(APIClient().post(reverse('token-refresh'), {'refresh': old_refresh},
                                          format='json').status_code, 401)
        time.sleep(1.01 - time.time() % 1)  # iat is whole seconds; log in after the cutoff second
        fresh = self.client_for(self.emp)                                   # a new login works
        self.assertEqual(fresh.get(reverse('my-profile')).status_code, 200)

    def test_token_issued_in_the_same_second_as_the_cutoff_is_revoked(self):
        from apps.accounts.account_access import token_revoked
        cutoff = timezone.now().replace(microsecond=900000)
        user = User(tokens_valid_after=cutoff)
        second = int(cutoff.timestamp())
        self.assertTrue(token_revoked(user, {'iat': second}))       # may predate the cutoff
        self.assertTrue(token_revoked(user, {'iat': second - 60}))
        self.assertFalse(token_revoked(user, {'iat': second + 1}))
        self.assertFalse(token_revoked(User(), {'iat': second}))     # no cutoff set

    def test_separated_employee_cannot_simply_be_reactivated(self):
        admin = make_user('sep.admin2@test.com', role=make_role('sep_admin2', permission_codenames=[
            'employees.edit', 'employees.view', 'settings.edit']), employee_id='SA2')
        _approved(self.emp, _days(-1))
        sep.process_due_separations()
        r = self.client_for(admin).patch(reverse('employee-detail', args=['SE1']), {'is_active': True}, format='json')
        self.assertEqual(r.status_code, 409)
        self.emp.refresh_from_db()
        self.assertFalse(self.emp.is_active)


@ON
class RequestsAndApprovalsTests(Base):
    def setUp(self):
        super().setUp()
        _auto_from(_days(-30))

    def test_own_requests_after_last_day_cancelled_others_left_for_hr(self):
        last = _days(-1)
        _approved(self.emp, last)
        after = _leave(self.emp, _days(2), _days(3))
        spanning = _leave(self.emp, _days(-2), _days(1), status=REQ_L2_PENDING)
        approved = _leave(self.emp, _days(5), _days(5), status=REQ_APPROVED)
        before = _leave(self.emp, _days(-5), _days(-4))
        wfh = WorkFromHomeRequest.objects.create(employee=self.emp, start_date=_days(4), end_date=_days(4),
                                                 latitude=1, longitude=1, status=REQ_PENDING)
        sep.process_due_separations()
        for obj, status in ((after, REQ_CANCELLED), (spanning, REQ_L2_PENDING), (approved, REQ_APPROVED),
                            (before, REQ_PENDING), (wfh, REQ_CANCELLED)):
            obj.refresh_from_db()
            self.assertEqual(obj.status, status)
        spanning.refresh_from_db()
        self.assertEqual((spanning.start_date, spanning.end_date), (_days(-2), _days(1)))   # never shortened silently

    def test_pending_approvals_of_departed_manager_and_hr_are_moved(self):
        colleague = make_user('sep.col@test.com', role=self.emp_role, branch='Alpha', employee_id='SC1')
        User.objects.filter(pk=colleague.pk).update(hr=self.hr, reporting_manager=self.manager)
        colleague.refresh_from_db()
        at_l1 = _leave(colleague, _days(5), _days(5), l1=self.manager, l2=self.hr)
        hr_leaving = make_user('sep.hr2@test.com', role=self.hr_role, branch='Alpha', employee_id='SH2')
        at_l2 = _leave(colleague, _days(6), _days(6), status=REQ_L2_PENDING, l2=hr_leaving)
        stage_req = SeparationRequest.objects.create(employee=colleague, separation_type='resignation',
                                                     reason='personal_reason', request_date=TODAY,
                                                     proposed_last_working_day=_days(30))
        stage = SeparationApprovalStage.objects.create(request=stage_req, stage='manager', sequence=1,
                                                       approver=self.manager)
        _approved(self.manager, _days(-1))
        _approved(hr_leaving, _days(-1))
        sep.process_due_separations()
        at_l1.refresh_from_db(); at_l2.refresh_from_db(); stage.refresh_from_db()
        self.assertEqual((at_l1.status, at_l1.l1_approver_id), (REQ_L2_PENDING, None))   # straight to its HR
        self.assertEqual(at_l2.l2_approver_id, self.hr.pk)                                # requester's HR
        self.assertIsNone(stage.approver_id)                                              # open to branch approvers

    def test_no_eligible_fallback_leaves_it_unassigned_and_tells_admins(self):
        loner = make_user('sep.loner@test.com', role=self.emp_role, branch='Gamma', employee_id='SL1')
        boss = make_user('sep.boss@test.com', role=self.hr_role, branch='Gamma', employee_id='SX1')
        admin = make_user('sep.admin3@test.com', role=make_role('sep_admin3', permission_codenames=['settings.edit']),
                          employee_id='SA3')
        item = _leave(loner, _days(5), _days(5), status=REQ_L2_PENDING, l2=boss)
        _approved(boss, _days(-1))
        with self.captureOnCommitCallbacks(execute=True):
            summary = sep.separate_employee(SeparationRequest.objects.get(employee=boss))
        item.refresh_from_db()
        self.assertIsNone(item.l2_approver_id)
        self.assertEqual(summary['approvals_unassigned'], 1)
        from apps.notifications.models import Notification
        note = Notification.objects.filter(user=admin, title='Employee Separated').first()
        self.assertIsNotNone(note)
        self.assertIn('could not be assigned', note.message)

    def test_new_requests_never_route_to_a_departed_approver_or_to_oneself(self):
        _approved(self.manager, _days(-1))
        sep.process_due_separations()
        self.manager.refresh_from_db()
        self.assertEqual(_only_eligible(self.emp, self.manager, self.hr), (None, self.hr))
        User.objects.filter(pk=self.hr.pk).update(is_active=False)
        self.hr.refresh_from_db()
        self.emp.refresh_from_db()
        self.assertEqual(_only_eligible(self.emp, None, self.hr), (None, self.badmin))   # then Branch Admin
        self.assertEqual(_only_eligible(self.badmin, None, self.badmin)[1], None)         # never oneself

    def test_dates_after_last_working_day_refused_during_notice(self):
        _approved(self.emp, _days(5))
        c = self.client_for(self.emp)
        leave = c.post(reverse('leave-request-list'), {'leave_type': 'casual', 'duration': 'full_day',
                                                       'start_date': _days(6).isoformat(), 'end_date': _days(6).isoformat(),
                                                       'reason': 'Family function at home'}, format='json')
        self.assertEqual(leave.status_code, 400)
        self.assertIn('last working day', leave.data['message'])
        wfh = c.post(reverse('wfh-request-list'), {'start_date': _days(4).isoformat(), 'end_date': _days(7).isoformat(),
                                                   'reason': 'Internet installation at home', 'latitude': '12.9',
                                                   'longitude': '77.6'}, format='json')
        self.assertEqual(wfh.status_code, 400)
        self.assertIn('last working day', wfh.data['message'])
        self.assertIsNone(sep.beyond_employment(self.emp, _days(5)))       # up to the last day is fine

    def test_punch_and_timesheet_refused_after_last_day(self):
        from apps.attendance.services_attendance import PunchService
        from apps.hrms.views.projects import ProjectError, _check_day
        _approved(self.emp, _days(-1))           # auto start is earlier: but test the date rule itself
        User.objects.filter(pk=self.emp.pk).update(separation_status=User.SEPARATION_NOTICE)
        self.emp.refresh_from_db()
        with self.assertRaisesMessage(ValueError, 'last working day'):
            PunchService.record_punch(self.emp, {'punch_type': 'IN'})
        with self.assertRaisesMessage(ProjectError, 'last working day'):
            _check_day(self.emp, TODAY)


class HRActionTests(Base):
    def test_withdraw_needs_reason_restores_employee_and_is_audited(self):
        req = _approved(self.emp, _days(10))
        hr = self.client_for(self.hr)
        url = reverse('separation-withdraw', args=[req.pk])
        self.assertEqual(hr.post(url, {'reason': ' '}, format='json').status_code, 400)
        r = hr.post(url, {'reason': 'Employee decided to stay'}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        req.refresh_from_db(); self.emp.refresh_from_db()
        self.assertEqual(req.status, SEP_WITHDRAWN)
        self.assertEqual((self.emp.employment_end_date, self.emp.separation_status), (None, ''))
        self.assertTrue(AuditLog.objects.filter(action='separation_withdrawn').exists())

    def test_employee_cannot_withdraw_or_change_own_and_other_branch_hr_cannot_see_it(self):
        req = _approved(self.emp, _days(10))
        mine = self.client_for(self.emp)
        self.assertEqual(mine.post(reverse('separation-withdraw', args=[req.pk]), {'reason': 'x'}, format='json').status_code, 404)
        other = make_user('sep.hrb@test.com', role=self.hr_role, branch='Beta', employee_id='SHB')
        self.assertEqual(self.client_for(other).post(reverse('separation-withdraw', args=[req.pk]),
                                                     {'reason': 'x'}, format='json').status_code, 404)

    def test_early_release_and_extension_keep_history(self):
        req = _approved(self.emp, _days(20))
        hr = self.client_for(self.hr)
        url = reverse('separation-change-date', args=[req.pk])
        self.assertEqual(hr.post(url, {'new_date': _days(10).isoformat()}, format='json').status_code, 400)  # reason
        self.assertEqual(hr.post(url, {'new_date': _days(-1).isoformat(), 'reason': 'x'}, format='json').status_code, 400)
        self.assertEqual(hr.post(url, {'new_date': _days(10).isoformat(), 'reason': 'Early release agreed'},
                                 format='json').status_code, 200)
        self.assertEqual(hr.post(url, {'new_date': _days(25).isoformat(), 'reason': 'Handover not complete'},
                                 format='json').status_code, 200)
        req.refresh_from_db(); self.emp.refresh_from_db()
        self.assertEqual((req.original_last_working_day, req.proposed_last_working_day), (_days(20), _days(25)))
        self.assertEqual(self.emp.employment_end_date, _days(25))
        self.assertEqual(SeparationDateChange.objects.filter(request=req).count(), 2)

    @ON
    def test_no_withdraw_or_date_change_after_separation(self):
        _auto_from(_days(-30))
        req = _approved(self.emp, _days(-1))
        sep.process_due_separations()
        hr = self.client_for(self.hr)
        self.assertEqual(hr.post(reverse('separation-withdraw', args=[req.pk]), {'reason': 'x'},
                                 format='json').status_code, 400)
        self.assertEqual(hr.post(reverse('separation-change-date', args=[req.pk]),
                                 {'new_date': _days(5).isoformat(), 'reason': 'x'}, format='json').status_code, 400)


class TerminationTests(Base):
    def setUp(self):
        super().setUp()
        self.term_role = make_role('sep_term', permission_codenames=['separation.approve', 'separation.terminate',
                                                                      'employees.view'])
        self.term_hr = make_user('sep.term@test.com', role=self.term_role, branch='Alpha', employee_id='ST1')

    def body(self, **over):
        return {'employee_id': 'SE1', 'separation_type': 'termination', 'reason': 'disciplinary',
                'request_date': TODAY.isoformat(), 'proposed_last_working_day': _days(-3).isoformat(),
                'notice_period_days': 0, 'comments': 'Policy violation confirmed by inquiry', **over}

    def test_permission_required_and_types_hidden_without_it(self):
        hr = self.client_for(self.hr)
        types = [t['value'] for t in hr.get(reverse('separation-type-list')).data['data']]
        self.assertNotIn('termination', types)
        self.assertEqual(hr.post(reverse('separation-request-list'), self.body(), format='json').status_code, 403)
        t = self.client_for(self.term_hr)
        self.assertIn('absconding', [x['value'] for x in t.get(reverse('separation-type-list')).data['data']])

    def test_reason_required_not_for_self_past_date_allowed_and_filer_cannot_approve(self):
        t = self.client_for(self.term_hr)
        self.assertEqual(t.post(reverse('separation-request-list'), self.body(comments=''), format='json').status_code, 400)
        self.assertEqual(t.post(reverse('separation-request-list'), self.body(employee_id='ST1'),
                                format='json').status_code, 403)
        r = t.post(reverse('separation-request-list'), self.body(), format='json')
        self.assertEqual(r.status_code, 201, r.data)
        req = SeparationRequest.objects.get(pk=r.data['data']['id'])
        self.assertEqual(req.proposed_last_working_day, _days(-3))
        first = req.approval_stages.order_by('sequence').first()
        url = reverse('separation-stage-action', args=[req.pk, first.pk])
        self.assertEqual(t.post(url, {'action': 'approve'}, format='json').status_code, 403)
        from apps.hrms.serializers import _stage_actionable
        self.assertFalse(any(_stage_actionable(self.term_hr, req, s) for s in req.approval_stages.all()))

    def test_permission_seed_grants_no_role(self):
        mod = import_module('apps.accounts.migrations.0111_employee_separation')
        Permission.objects.filter(codename='separation.terminate').delete()
        editor = SimpleNamespace(connection=SimpleNamespace(schema_name='tenant_test'))
        mod.seed_permission(django_apps, editor)
        mod.seed_permission(django_apps, editor)
        perm = Permission.objects.get(codename='separation.terminate')
        self.assertFalse(RolePermission.objects.filter(permission=perm).exists())


class BacklogAndSettingsTests(Base):
    def test_backlog_lists_and_hr_processes_after_review(self):
        req = _approved(self.emp, _days(-20))
        hr = self.client_for(self.hr)
        rows = hr.get(reverse('separation-backlog')).data['data']
        self.assertEqual([r['employee_id'] for r in rows], ['SE1'])
        self.assertEqual(rows[0]['account_status'], 'Active')
        self.assertEqual(rows[0]['final_payroll_status'], 'Not processed')
        url = reverse('separation-process', args=[req.pk])
        self.assertEqual(hr.post(url, {}, format='json').status_code, 400)                # must confirm
        r = hr.post(url, {'confirm': True}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        req.refresh_from_db(); self.emp.refresh_from_db()
        self.assertEqual(req.separated_by_id, self.hr.pk)
        self.assertFalse(self.emp.is_active)
        self.assertEqual(hr.post(url, {'confirm': True}, format='json').status_code, 400)  # only once
        self.assertEqual(hr.get(reverse('separation-backlog')).data['data'], [])

    def test_hr_can_process_on_the_last_working_day_but_not_before(self):
        hr = self.client_for(self.hr)
        req = _approved(self.emp, _days(1))
        url = reverse('separation-process', args=[req.pk])
        self.assertFalse(hr.get(reverse('separation-request-detail', args=[req.pk]))
                         .data['data']['lifecycle_actions']['process_separation'])
        r = hr.post(url, {'confirm': True}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('from the last working day onwards', r.data['message'])
        self.emp.refresh_from_db()
        self.assertTrue(self.emp.is_active)

        req.proposed_last_working_day = TODAY
        req.save(update_fields=['proposed_last_working_day'])
        self.assertTrue(hr.get(reverse('separation-request-detail', args=[req.pk]))
                        .data['data']['lifecycle_actions']['process_separation'])
        r = hr.post(url, {'confirm': True}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.emp.refresh_from_db()
        self.assertFalse(self.emp.is_active)

    def test_backlog_respects_branch(self):
        _approved(self.emp, _days(-20))
        other = make_user('sep.hrc@test.com', role=self.hr_role, branch='Beta', employee_id='SHC')
        self.assertEqual(self.client_for(other).get(reverse('separation-backlog')).data['data'], [])

    def test_settings_need_settings_edit_server_switch_and_no_past_date(self):
        admin = make_user('sep.admin4@test.com', role=make_role('sep_admin4', permission_codenames=['settings.edit']),
                          employee_id='SA4')
        url = reverse('separation-settings')
        self.assertEqual(self.client_for(self.hr).put(url, {'auto_separation_from': TODAY.isoformat()},
                                                      format='json').status_code, 403)
        a = self.client_for(admin)
        self.assertEqual(a.put(url, {'auto_separation_from': TODAY.isoformat()}, format='json').status_code, 409)
        with ON:
            self.assertEqual(a.put(url, {'auto_separation_from': _days(-1).isoformat()}, format='json').status_code, 400)
            r = a.put(url, {'auto_separation_from': TODAY.isoformat()}, format='json')
            self.assertEqual(r.status_code, 200, r.data)
            self.assertTrue(r.data['data']['active'])
            self.assertEqual(a.put(url, {'auto_separation_from': None}, format='json').data['data']['active'], False)
        self.assertTrue(AuditLog.objects.filter(action='separation_settings_updated').exists())

    def test_final_approval_marks_notice(self):
        req = SeparationRequest.objects.create(employee=self.emp, separation_type='resignation', reason='personal_reason',
                                               request_date=TODAY, proposed_last_working_day=_days(30))
        stage = SeparationApprovalStage.objects.create(request=req, stage='hr', sequence=1, approver=self.hr)
        r = self.client_for(self.hr).post(reverse('separation-stage-action', args=[req.pk, stage.pk]),
                                          {'action': 'approve'}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.emp.refresh_from_db()
        self.assertEqual((self.emp.employment_end_date, self.emp.separation_status), (_days(30), User.SEPARATION_NOTICE))
