"""Work From Home in Settings → Approval Rules and the employee Approval Matrix.

The WFH rule is listed and editable like Leave; existing rules are never
changed by listing them; a company missing the WFH rule gets a copy of its
Leave rule; pending requests keep the approvers stored on them.
Also documents how a Branch Admin role chosen as an approver resolves.
"""
from __future__ import annotations

import datetime
from decimal import Decimal

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import ApprovalWorkflowRule as Rule
from apps.accounts.models import EmployeeApprovalOverride
from apps.accounts.services_approval import resolve_approval_chain
from apps.accounts.tests_onboarding_face_gate import _login

WFH = Rule.WORKFLOW_WFH
LEAVE = Rule.WORKFLOW_LEAVE


class Base(TestCase):
    def setUp(self):
        cache.clear()
        self.manager_role = make_role('rules_manager', permission_codenames=['leave.approve', 'wfh.approve'],
                                      can_manage_team=True)
        self.hr_role = make_role('rules_hr', permission_codenames=['leave.approve', 'wfh.approve', 'employees.view',
                                                                   'employees.edit'])
        self.coo_role = make_role('rules_coo', permission_codenames=['leave.approve', 'wfh.approve'])
        self.ba_role = make_role('rules_branch_admin', permission_codenames=['leave.approve', 'wfh.approve',
                                                                             'employees.view', 'employees.edit'])
        self.ba_role.can_manage_branch = True
        self.ba_role.save(update_fields=['can_manage_branch'])
        self.admin = make_user('rules.admin@test.com', role=make_role('rules_sysadmin', permission_codenames=['settings.edit']))
        self.admin_client = APIClient()
        _login(self.admin_client, 'rules.admin@test.com')

    def set_rule(self, wf, l1, l2):
        Rule.objects.update_or_create(workflow_type=wf, defaults={'l1_approver_role': l1, 'l2_approver_role': l2})
        cache.clear()

    def rules(self):
        resp = self.admin_client.get(reverse('approval-workflow-rules'))
        self.assertEqual(resp.status_code, 200, resp.data)
        return {r['workflow_type']: r for r in resp.data['data']}


class ApprovalRulesScreenTests(Base):
    def test_wfh_is_listed_with_its_existing_roles_and_nothing_is_changed(self):
        # Like tenant_ris: Leave customised, WFH still the original copy.
        self.set_rule(LEAVE, self.ba_role, self.coo_role)
        self.set_rule(WFH, self.manager_role, self.hr_role)
        rows = self.rules()
        self.assertEqual(list(rows), ['leave', 'expense', 'attendance_correction', 'wfh', 'timesheet'])
        self.assertEqual(rows['wfh']['workflow_label'], 'Work From Home Request')
        self.assertEqual(rows['wfh']['l1_approver_role'], self.manager_role.pk)
        self.assertEqual(rows['wfh']['l2_approver_role'], self.hr_role.pk)
        # Listing never rewrites a company's existing rules.
        leave = Rule.objects.get(workflow_type=LEAVE)
        self.assertEqual((leave.l1_approver_role_id, leave.l2_approver_role_id), (self.ba_role.pk, self.coo_role.pk))
        wfh = Rule.objects.get(workflow_type=WFH)
        self.assertEqual((wfh.l1_approver_role_id, wfh.l2_approver_role_id), (self.manager_role.pk, self.hr_role.pk))

    def test_missing_wfh_rule_is_created_as_a_copy_of_leave(self):
        self.set_rule(LEAVE, self.ba_role, self.coo_role)
        Rule.objects.filter(workflow_type=WFH).delete()
        cache.clear()
        rows = self.rules()
        self.assertEqual(rows['wfh']['l1_approver_role'], self.ba_role.pk)
        self.assertEqual(rows['wfh']['l2_approver_role'], self.coo_role.pk)
        self.assertEqual(Rule.objects.filter(workflow_type=WFH).count(), 1)

    def test_wfh_rule_can_be_edited_and_new_requests_follow_it(self):
        self.set_rule(WFH, self.manager_role, self.hr_role)
        resp = self.admin_client.patch(reverse('approval-workflow-rules'),
                                       {'workflow_type': 'wfh', 'l1_approver_role': self.manager_role.pk,
                                        'l2_approver_role': None}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertIsNone(Rule.objects.get(workflow_type=WFH).l2_approver_role)
        self.assertEqual(self.rules()['wfh']['l2_approver_role'], None)

        manager = make_user('rules.mgr@test.com', role=self.manager_role)
        hr = make_user('rules.hrperson@test.com', role=self.hr_role)
        emp = make_user('rules.emp@test.com', role=make_role('rules_emp', permission_codenames=['wfh.create']),
                        reporting_manager=manager, hr=hr)
        self.assertEqual(resolve_approval_chain(emp, 'wfh'), (manager, None))   # single level now

    def test_editing_the_rule_does_not_change_pending_requests(self):
        from apps.hrms.models import WorkFromHomeRequest
        manager = make_user('rules.mgr2@test.com', role=self.manager_role)
        hr = make_user('rules.hr2@test.com', role=self.hr_role)
        emp = make_user('rules.emp2@test.com', role=None, reporting_manager=manager, hr=hr)
        today = datetime.date.today()
        pending = WorkFromHomeRequest.objects.create(
            employee=emp, start_date=today, end_date=today, latitude=Decimal('0'), longitude=Decimal('0'),
            l1_approver=manager, l2_approver=hr,
        )
        self.admin_client.patch(reverse('approval-workflow-rules'),
                                {'workflow_type': 'wfh', 'l1_approver_role': self.coo_role.pk,
                                 'l2_approver_role': None}, format='json')
        pending.refresh_from_db()
        self.assertEqual((pending.l1_approver_id, pending.l2_approver_id), (manager.pk, hr.pk))

    def test_only_settings_editors_can_view_or_change_rules(self):
        make_user('rules.hruser@test.com', role=self.hr_role)
        hr_client = APIClient()
        _login(hr_client, 'rules.hruser@test.com')
        self.assertEqual(hr_client.get(reverse('approval-workflow-rules')).status_code, 403)
        resp = hr_client.patch(reverse('approval-workflow-rules'),
                               {'workflow_type': 'wfh', 'l1_approver_role': self.hr_role.pk}, format='json')
        self.assertEqual(resp.status_code, 403)


class ApprovalMatrixWfhTests(Base):
    def setUp(self):
        super().setUp()
        self.set_rule(LEAVE, self.manager_role, self.hr_role)
        self.set_rule(WFH, self.manager_role, self.hr_role)
        self.manager = make_user('matrix.mgr@test.com', role=self.manager_role)
        self.hr = make_user('matrix.hr@test.com', role=self.hr_role)
        self.other = make_user('matrix.other@test.com', role=self.coo_role)
        self.emp = make_user('matrix.emp@test.com', role=None, employee_id='MTX001',
                             reporting_manager=self.manager, hr=self.hr)
        self.url = reverse('employee-approval-matrix', args=['MTX001'])

    def test_matrix_lists_wfh_with_the_resolved_approvers(self):
        rows = {r['workflow_type']: r for r in self.admin_client.get(self.url).data['data']}
        self.assertIn('wfh', rows)
        self.assertEqual(rows['wfh']['l1_approver_id'], str(self.manager.pk))
        self.assertEqual(rows['wfh']['l2_approver_id'], str(self.hr.pk))

    def test_wfh_can_be_overridden_for_one_employee_without_touching_leave(self):
        resp = self.admin_client.put(self.url, {'workflow_type': 'wfh', 'l1_override_id': None,
                                                'l2_override_id': str(self.other.pk)}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertTrue(EmployeeApprovalOverride.objects.filter(employee=self.emp, workflow_type='wfh').exists())
        self.assertFalse(EmployeeApprovalOverride.objects.filter(employee=self.emp, workflow_type='leave').exists())
        self.assertEqual(resolve_approval_chain(self.emp, 'wfh'), (None, self.other))
        self.assertEqual(resolve_approval_chain(self.emp, 'leave'), (self.manager, self.hr))


class BranchAdminAsApproverTests(Base):
    """Verification asked for: a Branch Admin role chosen as L2 does NOT route
    to the employee's Branch Admin — a role without "manage team" resolves to
    the employee's assigned HR. Branch Admins can still act on their own
    branch's requests at any stage through their own Branch Admin access."""

    def test_branch_admin_as_l2_resolves_to_the_assigned_hr(self):
        self.set_rule(WFH, self.manager_role, self.ba_role)
        manager = make_user('ba.mgr@test.com', role=self.manager_role, branch='North')
        hr = make_user('ba.hr@test.com', role=self.hr_role, branch='North')
        branch_admin = make_user('ba.admin@test.com', role=self.ba_role, branch='North')
        emp = make_user('ba.emp@test.com', role=None, branch='North', reporting_manager=manager, hr=hr)
        l1, l2 = resolve_approval_chain(emp, 'wfh')
        self.assertEqual(l1, manager)
        self.assertEqual(l2, hr)
        self.assertNotEqual(l2, branch_admin)

    def test_no_assigned_hr_means_no_named_l2(self):
        self.set_rule(WFH, self.manager_role, self.ba_role)
        emp = make_user('ba.emp2@test.com', role=None, branch='North')
        self.assertEqual(resolve_approval_chain(emp, 'wfh'), (None, None))

    def test_same_branch_admin_can_still_act_other_branch_admin_cannot(self):
        from apps.hrms.models import WorkFromHomeRequest
        from apps.hrms.views.workfromhome import _can_approve_at_stage
        hr = make_user('ba.hr3@test.com', role=self.hr_role, branch='North')
        emp = make_user('ba.emp3@test.com', role=None, branch='North', hr=hr)
        own = make_user('ba.own@test.com', role=self.ba_role, branch='North')
        other = make_user('ba.other@test.com', role=self.ba_role, branch='South')
        today = datetime.date.today()
        req = WorkFromHomeRequest.objects.create(
            employee=emp, start_date=today, end_date=today, latitude=Decimal('0'), longitude=Decimal('0'),
            l2_approver=hr, status='l2_pending',
        )
        self.assertTrue(_can_approve_at_stage(own, req, 'l2'))
        self.assertFalse(_can_approve_at_stage(other, req, 'l2'))
