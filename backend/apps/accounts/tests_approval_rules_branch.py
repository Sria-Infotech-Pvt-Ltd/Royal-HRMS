"""Settings → Approval Rules: branch rules and a specific employee per level.

An employee's request uses their branch's rule when one is set, else the company
default; on a rule, a level's selected employee approves when set and still
eligible, else the level's role decides as before. Employee overrides still win,
pending requests keep their stored approvers, and a Branch Admin manages only
their own branch's rules (the company default is read-only for them).
"""
from __future__ import annotations

import datetime
from decimal import Decimal

from django.core.cache import cache
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import ApprovalWorkflowRule as Rule
from apps.accounts.models import EmployeeApprovalOverride
from apps.accounts.services_approval import resolve_approval_chain
from apps.accounts.tests_approval_rules_wfh import LEAVE, WFH, Base
from apps.accounts.tests_onboarding_face_gate import _login


class BranchRuleBase(Base):
    def setUp(self):
        super().setUp()
        from apps.branch.models import Branch, City, State
        state = State.objects.create(name='ApState', code='AP9')
        city = City.objects.create(name='ApCity', state=state)
        self.hyd = Branch.objects.create(branch_code='APHYD', branch_name='Hyderabad', state=state, city=city,
                                         status=Branch.STATUS_ACTIVE)
        self.srt = Branch.objects.create(branch_code='APSRT', branch_name='Surat', state=state, city=city,
                                         status=Branch.STATUS_ACTIVE)
        self.set_rule(LEAVE, self.manager_role, self.hr_role)          # company default: role-based
        self.set_rule(WFH, self.manager_role, self.hr_role)
        self.mgr_h = make_user('br.mgr.h@test.com', role=self.manager_role, branch='Hyderabad')
        self.hr_h = make_user('br.hr.h@test.com', role=self.hr_role, branch='Hyderabad')
        self.hr_h2 = make_user('br.hr.h2@test.com', role=self.hr_role, branch='Hyderabad')
        self.mgr_s = make_user('br.mgr.s@test.com', role=self.manager_role, branch='Surat')
        self.hr_s = make_user('br.hr.s@test.com', role=self.hr_role, branch='Surat')
        self.ba_s = make_user('br.ba.s@test.com', role=self.ba_role, branch='Surat')
        self.coo = make_user('br.coo@test.com', role=self.coo_role, branch='')         # company-wide
        self.emp_h = make_user('br.emp.h@test.com', role=None, branch='Hyderabad', employee_id='BRH001',
                               reporting_manager=self.mgr_h, hr=self.hr_h)
        self.emp_s = make_user('br.emp.s@test.com', role=None, branch='Surat',
                               reporting_manager=self.mgr_s, hr=self.hr_s)
        self.url = reverse('approval-workflow-rules')

    def patch(self, client=None, **body):
        return (client or self.admin_client).patch(self.url, body, format='json')

    def branch_admin_client(self, branch='Surat'):
        role = make_role(f'rules_ba_settings_{branch}', permission_codenames=['settings.edit', 'leave.approve'])
        role.can_manage_branch = True
        role.save(update_fields=['can_manage_branch'])
        email = f'br.ba.settings.{branch.lower()}@test.com'
        make_user(email, role=role, branch=branch)
        client = APIClient()
        _login(client, email)
        return client


class BranchRoutingTests(BranchRuleBase):
    def test_two_branches_route_by_their_own_rules_and_others_keep_the_default(self):
        # Warm the cache with the default first: saving a branch rule must take effect at once.
        self.assertEqual(resolve_approval_chain(self.emp_h, LEAVE), (self.mgr_h, self.hr_h))
        r = self.patch(workflow_type=LEAVE, branch=self.hyd.pk, l1_approver_role=self.manager_role.pk,
                       l2_approver_role=self.coo_role.pk, l2_approver_user=str(self.coo.pk))
        self.assertEqual(r.status_code, 200, r.data)
        r = self.patch(workflow_type=LEAVE, branch=self.srt.pk, l1_approver_role=self.ba_role.pk,
                       l1_approver_user=str(self.ba_s.pk), l2_approver_role=self.hr_role.pk)
        self.assertEqual(r.status_code, 200, r.data)

        self.assertEqual(resolve_approval_chain(self.emp_h, LEAVE), (self.mgr_h, self.coo))
        self.assertEqual(resolve_approval_chain(self.emp_s, LEAVE), (self.ba_s, self.hr_s))
        # Other workflows of those branches, and other branches, keep the company default.
        self.assertEqual(resolve_approval_chain(self.emp_h, WFH), (self.mgr_h, self.hr_h))
        emp_x = make_user('br.emp.x@test.com', role=None, branch='Pune', reporting_manager=self.mgr_h, hr=self.hr_h)
        self.assertEqual(resolve_approval_chain(emp_x, LEAVE), (self.mgr_h, self.hr_h))
        default = Rule.objects.get(workflow_type=LEAVE, branch__isnull=True)
        self.assertEqual((default.l1_approver_role_id, default.l2_approver_role_id, default.l2_approver_user_id),
                         (self.manager_role.pk, self.hr_role.pk, None))

    def test_editing_one_branch_does_not_change_another(self):
        self.patch(workflow_type=LEAVE, branch=self.hyd.pk, l1_approver_role=self.manager_role.pk,
                   l2_approver_role=self.coo_role.pk)
        self.patch(workflow_type=LEAVE, branch=self.srt.pk, l1_approver_role=self.hr_role.pk,
                   l2_approver_role=self.coo_role.pk)
        self.patch(workflow_type=LEAVE, branch=self.hyd.pk, l1_approver_role=self.manager_role.pk,
                   l2_approver_role=None)
        srt = Rule.objects.get(workflow_type=LEAVE, branch=self.srt)
        self.assertEqual((srt.l1_approver_role_id, srt.l2_approver_role_id), (self.hr_role.pk, self.coo_role.pk))
        self.assertEqual(Rule.objects.filter(workflow_type=LEAVE).count(), 3)

    def test_specific_employee_among_several_with_the_same_role(self):
        self.patch(workflow_type=LEAVE, branch=self.hyd.pk, l1_approver_role=self.manager_role.pk,
                   l2_approver_role=self.hr_role.pk, l2_approver_user=str(self.hr_h2.pk))
        self.assertEqual(resolve_approval_chain(self.emp_h, LEAVE), (self.mgr_h, self.hr_h2))

    def test_role_only_is_the_existing_routing(self):
        self.patch(workflow_type=LEAVE, branch=self.hyd.pk, l1_approver_role=self.manager_role.pk,
                   l2_approver_role=self.hr_role.pk)
        self.assertEqual(resolve_approval_chain(self.emp_h, LEAVE), (self.mgr_h, self.hr_h))

    def test_inactive_or_self_selected_employee_falls_back_to_the_role(self):
        self.patch(workflow_type=LEAVE, branch=self.hyd.pk, l1_approver_role=self.manager_role.pk,
                   l2_approver_role=self.hr_role.pk, l2_approver_user=str(self.hr_h2.pk))
        self.hr_h2.is_active = False
        self.hr_h2.save(update_fields=['is_active'])
        self.assertEqual(resolve_approval_chain(self.emp_h, LEAVE), (self.mgr_h, self.hr_h))
        # The selected person's own request never goes to themselves.
        self.patch(workflow_type=LEAVE, branch=self.hyd.pk, l1_approver_role=self.hr_role.pk,
                   l1_approver_user=str(self.hr_h.pk), l2_approver_role=None)
        own = make_user('br.self@test.com', role=self.hr_role, branch='Hyderabad', reporting_manager=self.mgr_h,
                        hr=self.hr_h)
        self.assertEqual(resolve_approval_chain(own, LEAVE)[0], self.hr_h)
        self.assertEqual(resolve_approval_chain(self.hr_h, LEAVE)[0], None)   # role-based: own HR (none set)

    def test_employee_override_still_wins(self):
        self.patch(workflow_type=LEAVE, branch=self.hyd.pk, l1_approver_role=self.manager_role.pk,
                   l2_approver_role=self.coo_role.pk, l2_approver_user=str(self.coo.pk))
        EmployeeApprovalOverride.objects.create(employee=self.emp_h, workflow_type=LEAVE, l2_override=self.hr_h2)
        self.assertEqual(resolve_approval_chain(self.emp_h, LEAVE), (None, self.hr_h2))

    def test_pending_requests_keep_their_approvers(self):
        from apps.hrms.models import WorkFromHomeRequest
        today = datetime.date.today()
        pending = WorkFromHomeRequest.objects.create(
            employee=self.emp_h, start_date=today, end_date=today, latitude=Decimal('0'), longitude=Decimal('0'),
            l1_approver=self.mgr_h, l2_approver=self.hr_h,
        )
        self.patch(workflow_type=WFH, branch=self.hyd.pk, l1_approver_role=self.coo_role.pk,
                   l1_approver_user=str(self.coo.pk), l2_approver_role=None)
        pending.refresh_from_db()
        self.assertEqual((pending.l1_approver_id, pending.l2_approver_id), (self.mgr_h.pk, self.hr_h.pk))
        self.assertEqual(resolve_approval_chain(self.emp_h, WFH), (self.coo, None))   # new requests follow

    def test_reset_branch_rule_returns_to_the_default(self):
        self.patch(workflow_type=LEAVE, branch=self.hyd.pk, l1_approver_role=self.coo_role.pk,
                   l1_approver_user=str(self.coo.pk), l2_approver_role=None)
        self.assertEqual(resolve_approval_chain(self.emp_h, LEAVE), (self.coo, None))
        r = self.admin_client.delete(f'{self.url}?workflow_type={LEAVE}&branch={self.hyd.pk}')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(resolve_approval_chain(self.emp_h, LEAVE), (self.mgr_h, self.hr_h))
        r = self.admin_client.delete(f'{self.url}?workflow_type={LEAVE}')
        self.assertEqual(r.status_code, 400)                                   # the default can't be removed

    def test_matrix_shows_the_branch_rule_approver(self):
        self.patch(workflow_type=LEAVE, branch=self.hyd.pk, l1_approver_role=self.manager_role.pk,
                   l2_approver_role=self.hr_role.pk, l2_approver_user=str(self.hr_h2.pk))
        rows = {r['workflow_type']: r for r in
                self.admin_client.get(reverse('employee-approval-matrix', args=['BRH001'])).data['data']}
        self.assertEqual(rows[LEAVE]['l2_approver_id'], str(self.hr_h2.pk))
        self.assertEqual(rows[WFH]['l2_approver_id'], str(self.hr_h.pk))


class BranchRuleApiTests(BranchRuleBase):
    def test_get_branch_shows_inherited_rows_until_set(self):
        rows = {r['workflow_type']: r for r in self.admin_client.get(f'{self.url}?branch={self.hyd.pk}').data['data']}
        self.assertTrue(rows[LEAVE]['inherited'])
        self.patch(workflow_type=LEAVE, branch=self.hyd.pk, l1_approver_role=self.manager_role.pk,
                   l2_approver_role=self.coo_role.pk, l2_approver_user=str(self.coo.pk))
        rows = {r['workflow_type']: r for r in self.admin_client.get(f'{self.url}?branch={self.hyd.pk}').data['data']}
        self.assertFalse(rows[LEAVE]['inherited'])
        self.assertEqual((rows[LEAVE]['branch'], rows[LEAVE]['l2_approver_user']), (self.hyd.pk, str(self.coo.pk)))
        self.assertTrue(rows[WFH]['inherited'])
        default = {r['workflow_type']: r for r in self.admin_client.get(self.url).data['data']}
        self.assertEqual(default[LEAVE]['l2_approver_role'], self.hr_role.pk)   # default untouched

    def test_selected_employee_is_validated(self):
        base = dict(workflow_type=LEAVE, branch=self.hyd.pk, l1_approver_role=self.manager_role.pk)
        r = self.patch(**base, l1_approver_user=str(self.hr_h.pk))                       # wrong role
        self.assertEqual(r.status_code, 400)
        r = self.patch(**base, l1_approver_user=str(self.mgr_s.pk))                      # other branch
        self.assertEqual(r.status_code, 400)
        r = self.patch(**base, l2_approver_user=str(self.coo.pk))                         # no L2 role
        self.assertEqual(r.status_code, 400)
        r = self.patch(**{**base, 'l1_approver_role': self.coo_role.pk}, l1_approver_user=str(self.coo.pk))
        self.assertEqual(r.status_code, 200, r.data)                                       # no branch = allowed
        self.assertFalse(Rule.objects.filter(l1_approver_user=self.mgr_s).exists())

    def test_approvers_list_by_role_branch_and_status(self):
        gone = make_user('br.hr.gone@test.com', role=self.hr_role, branch='Hyderabad')
        gone.is_active = False
        gone.save(update_fields=['is_active'])
        nobranch = make_user('br.hr.nob@test.com', role=self.hr_role, branch='')
        r = self.admin_client.get(reverse('approval-rule-approvers'),
                                  {'role': self.hr_role.pk, 'branch': self.hyd.pk})
        self.assertEqual(r.status_code, 200, r.data)
        ids = {p['id'] for p in r.data['data']}
        self.assertEqual(ids, {str(self.hr_h.pk), str(self.hr_h2.pk), str(nobranch.pk)})
        all_ids = {p['id'] for p in self.admin_client.get(reverse('approval-rule-approvers'),
                                                          {'role': self.hr_role.pk}).data['data']}
        self.assertIn(str(self.hr_s.pk), all_ids)
        self.assertNotIn(str(gone.pk), all_ids)


class BranchAdminAccessTests(BranchRuleBase):
    def test_branch_admin_manages_only_their_own_branch(self):
        ba = self.branch_admin_client('Surat')
        opts = ba.get(reverse('approval-rule-options')).data['data']
        self.assertFalse(opts['manages_default'])
        self.assertEqual([b['id'] for b in opts['branches']], [self.srt.pk])

        default_rows = ba.get(self.url).data['data']
        self.assertTrue(all(not r['can_edit'] for r in default_rows))
        body = dict(workflow_type=LEAVE, l1_approver_role=self.ba_role.pk, l2_approver_role=None)
        self.assertEqual(self.patch(ba, **body).status_code, 403)                     # company default
        self.assertEqual(self.patch(ba, **body, branch=self.hyd.pk).status_code, 403)  # other branch
        self.assertEqual(ba.get(f'{self.url}?branch={self.hyd.pk}').status_code, 403)
        self.assertEqual(ba.get(reverse('approval-rule-approvers'),
                                {'role': self.hr_role.pk, 'branch': self.hyd.pk}).status_code, 403)
        self.assertEqual(ba.delete(f'{self.url}?workflow_type={LEAVE}&branch={self.hyd.pk}').status_code, 403)

        r = self.patch(ba, **body, branch=self.srt.pk, l1_approver_user=str(self.ba_s.pk))
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(resolve_approval_chain(self.emp_s, LEAVE), (self.ba_s, None))
        self.assertEqual(resolve_approval_chain(self.emp_h, LEAVE), (self.mgr_h, self.hr_h))
        rows = {r['workflow_type']: r for r in ba.get(f'{self.url}?branch={self.srt.pk}').data['data']}
        self.assertTrue(rows[LEAVE]['can_edit'])
        default = Rule.objects.get(workflow_type=LEAVE, branch__isnull=True)
        self.assertEqual(default.l1_approver_role_id, self.manager_role.pk)
        cache.clear()
