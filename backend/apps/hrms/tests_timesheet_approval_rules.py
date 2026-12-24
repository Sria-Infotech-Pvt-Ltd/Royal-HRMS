"""Timesheet in Settings → Approval Rules: L1 required, L2 optional.

Without a Timesheet rule the reporting manager approves alone, as before. With a
rule (branch, else company default) L1 decides first; with an L2 set, L1 approval
moves the timesheet to "approved at L1" (still submitted) and L2 gives the final
approval. Timesheets already submitted keep the approvers stored on them.
"""
from __future__ import annotations

from django.core.cache import cache
from django.urls import reverse

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import ApprovalWorkflowRule, AuditLog
from apps.hrms.models import Timesheet
from apps.hrms.tests_projects import ALL, MONDAY, THU, WED, Base
from apps.notifications.models import Notification

TS = ApprovalWorkflowRule.WORKFLOW_TIMESHEET


class TimesheetRuleBase(Base):
    def setUp(self):
        super().setUp()
        from apps.branch.models import Branch, City, State
        state = State.objects.create(name='TsState', code='TS9')
        city = City.objects.create(name='TsCity', state=state)
        self.north = Branch.objects.create(branch_code='TSN', branch_name='North', state=state, city=city,
                                           status=Branch.STATUS_ACTIVE)
        self.cb = self.project('Career Buddy')
        self.assign(self.cb, self.emp, self.emp2)
        self.ba_role = self.badmin.role
        kw = {'onboarding_status': 'complete', 'date_of_joining': MONDAY}
        self.ba_north = make_user('pj.ba.north@test.com', role=self.ba_role, full_name='BA North', branch='North',
                                  employee_id='JBN', **kw)
        self.admin = make_user('pj.sysadmin@test.com', role=make_role('pj_sysadmin', permission_codenames=['settings.edit']),
                               full_name='Admin', employee_id='JSA', **kw)
        self.mgr_role = self.mgr.role

    def rule(self, *, branch=True, l1_role=None, l1_user=None, l2_role=None, l2_user=None):
        body = {'workflow_type': TS, 'branch': self.north.pk if branch else None,
                'l1_approver_role': (l1_role or self.mgr_role).pk,
                'l1_approver_user': str(l1_user.pk) if l1_user else None,
                'l2_approver_role': l2_role.pk if l2_role else None,
                'l2_approver_user': str(l2_user.pk) if l2_user else None}
        r = self.api(self.admin).patch(reverse('approval-workflow-rules'), body, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        cache.clear()

    def submit(self, user=None, day=WED):
        user = user or self.emp
        t = self.save_day(user, day, [(self.cb, '8')]).data['data']
        r = self.act(user, t['id'], 'submit')
        self.assertEqual(r.status_code, 200, r.data)
        return Timesheet.objects.get(pk=t['id'])

    def approvals(self, user):
        return self.api(user).get(reverse('timesheet-list'), {'view': 'approvals'}).data['data']['results']


class TimesheetRuleTests(TimesheetRuleBase):
    def test_no_rule_keeps_the_reporting_manager(self):
        ts = self.submit()
        self.assertEqual((ts.approver_id, ts.l2_approver_id, ts.approval_level), (self.mgr.pk, None, 1))
        self.assertEqual(self.act(self.mgr, ts.pk, 'approve').data['data']['status'], 'approved')
        self.assertFalse(ApprovalWorkflowRule.objects.filter(workflow_type=TS).exists())   # never auto-created

    def test_l1_only_rule_approves_after_l1(self):
        self.rule(l1_user=None)                                                   # Manager role → reporting manager
        ts = self.submit()
        self.assertEqual((ts.approver_id, ts.l2_approver_id), (self.mgr.pk, None))
        self.assertEqual(self.act(self.mgr, ts.pk, 'approve').data['data']['status'], 'approved')

    def test_l1_then_l2(self):
        self.rule(l2_role=self.ba_role, l2_user=self.ba_north)
        ts = self.submit()
        self.assertEqual((ts.approver_id, ts.l2_approver_id), (self.mgr.pk, self.ba_north.pk))
        self.assertEqual(self.approvals(self.ba_north), [])                          # not yet at L2
        self.assertEqual(self.act(self.ba_north, ts.pk, 'approve').status_code, 403)
        r = self.act(self.mgr, ts.pk, 'approve')
        self.assertEqual(r.status_code, 200, r.data)
        d = r.data['data']
        self.assertEqual((d['status'], d['approval_level'], d['l1_approved_by']['id']), ('submitted', 2, str(self.mgr.pk)))
        self.assertIn('L2', r.data['message'])
        self.assertEqual(self.act(self.mgr, ts.pk, 'approve').status_code, 403)       # L1 is done
        self.assertEqual(self.save_day(self.emp, WED, [(self.cb, '7')]).status_code, 409)   # still locked
        self.assertEqual([x['id'] for x in self.approvals(self.ba_north)], [str(ts.pk)])
        self.assertTrue(Notification.objects.filter(user=self.ba_north, notification_type='timesheet_l1_approved').exists())
        self.assertEqual(self.act(self.ba_north, ts.pk, 'approve').data['data']['status'], 'approved')
        actions = list(AuditLog.objects.filter(object_id=str(ts.pk)).order_by('created_at').values_list('action', flat=True))
        self.assertEqual([a for a in actions if a.startswith('timesheet_')],
                         ['timesheet_submitted', 'timesheet_l1_approved', 'timesheet_approved'])
        hist = self.api(self.ba_north).get(reverse('timesheet-history', args=[ts.pk])).data['data']
        self.assertIn('Approved at L1 — waiting for L2', [h['label'] for h in hist])

    def test_l2_return_and_resubmit_starts_again_at_l1(self):
        self.rule(l2_role=self.ba_role, l2_user=self.ba_north)
        ts = self.submit()
        self.act(self.mgr, ts.pk, 'approve')
        self.assertEqual(self.act(self.ba_north, ts.pk, 'return', 'Split the hours').data['data']['status'], 'returned')
        self.act(self.emp, ts.pk, 'submit')
        ts.refresh_from_db()
        self.assertEqual((ts.status, ts.approval_level, ts.l1_approved_by_id), ('submitted', 1, None))
        self.assertEqual(self.act(self.ba_north, ts.pk, 'reject', 'No').status_code, 403)   # back at L1

    def test_branch_admin_as_specific_l1(self):
        self.rule(l1_role=self.ba_role, l1_user=self.ba_north)
        ts = self.submit()
        self.assertEqual(ts.approver_id, self.ba_north.pk)
        self.assertEqual([x['id'] for x in self.approvals(self.ba_north)], [str(ts.pk)])
        self.assertEqual(self.act(self.mgr, ts.pk, 'approve').status_code, 403)
        self.assertEqual(self.act(self.ba_north, ts.pk, 'approve').data['data']['status'], 'approved')

    def test_rule_of_another_branch_and_company_default(self):
        self.rule(l1_role=self.ba_role, l1_user=self.ba_north)               # North only
        south_mgr = make_user('pj.south.mgr@test.com', role=self.mgr_role, full_name='South Mgr', branch='South',
                              employee_id='JSM', onboarding_status='complete')
        self.south.reporting_manager = south_mgr
        self.south.save(update_fields=['reporting_manager'])
        self.assign(self.cb, self.south)
        ts = self.submit(user=self.south)
        self.assertEqual(ts.approver_id, south_mgr.pk)                          # no South rule, no default
        self.rule(branch=False, l1_role=self.mgr_role)                         # company default: manager → L1 only
        ts2 = self.submit(day=THU)                                              # North rule still wins for North
        self.assertEqual(ts2.approver_id, self.ba_north.pk)

    def test_pending_timesheets_keep_their_approvers(self):
        ts = self.submit()
        self.rule(l1_role=self.ba_role, l1_user=self.ba_north, l2_role=self.ba_role)
        ts.refresh_from_db()
        self.assertEqual((ts.approver_id, ts.l2_approver_id), (self.mgr.pk, None))
        self.assertEqual(self.act(self.mgr, ts.pk, 'approve').data['data']['status'], 'approved')

    def test_inactive_l2_falls_back_to_hr_in_scope(self):
        self.rule(l2_role=self.ba_role, l2_user=self.ba_north)
        ts = self.submit()
        self.act(self.mgr, ts.pk, 'approve')
        self.ba_north.is_active = False
        self.ba_north.save(update_fields=['is_active'])
        self.assertEqual(self.act(self.hr, ts.pk, 'approve').data['data']['status'], 'approved')


class TimesheetRuleSettingsTests(TimesheetRuleBase):
    def rows(self, user, branch=None):
        url = reverse('approval-workflow-rules') + (f'?branch={branch}' if branch else '')
        return {r['workflow_type']: r for r in self.api(user).get(url).data['data']}

    def test_listed_as_not_configured_and_can_be_removed(self):
        row = self.rows(self.admin)[TS]
        self.assertEqual((row['configured'], row['workflow_label']), (False, 'Timesheet'))
        self.rule(branch=False, l2_role=self.ba_role)
        self.assertTrue(self.rows(self.admin)[TS]['configured'])
        r = self.api(self.admin).delete(reverse('approval-workflow-rules') + f'?workflow_type={TS}')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertFalse(ApprovalWorkflowRule.objects.filter(workflow_type=TS).exists())

    def test_branch_admin_own_branch_only(self):
        ba_settings = make_role('pj_ba_settings', permission_codenames=ALL + ['settings.edit'])
        ba_settings.can_manage_branch = True
        ba_settings.save(update_fields=['can_manage_branch'])
        ba = make_user('pj.ba.settings@test.com', role=ba_settings, full_name='BA S', branch='North',
                       employee_id='JBS', onboarding_status='complete')
        body = {'workflow_type': TS, 'l1_approver_role': self.ba_role.pk, 'l1_approver_user': str(self.ba_north.pk)}
        url = reverse('approval-workflow-rules')
        self.assertEqual(self.api(ba).patch(url, body, format='json').status_code, 403)            # company default
        self.assertEqual(self.api(ba).delete(url + f'?workflow_type={TS}').status_code, 403)
        r = self.api(ba).patch(url, {**body, 'branch': self.north.pk}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        # A Branch Admin of another branch can't be named on the North rule.
        r = self.api(self.admin).patch(url, {**body, 'branch': self.north.pk,
                                             'l1_approver_user': str(self.badmin.pk)}, format='json')
        self.assertEqual(r.status_code, 400)
