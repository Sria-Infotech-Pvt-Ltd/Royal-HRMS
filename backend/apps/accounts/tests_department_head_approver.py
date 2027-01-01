"""
Leave approvers under the default rule: L1 is the branch's HR person, L2 the head of the employee's department in the org chart.

Covers who is found (and the message when nobody is), what a new hire is shown before saving, the per-employee choices, managers
no longer skipping the HR stage, and a leave request going HR -> department head. Access: no login, no permission.
"""
from __future__ import annotations

import datetime

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import ApprovalWorkflowRule, EmployeeApprovalOverride, OrgUnit, Placement, Position, User
from apps.accounts.services_approval import resolve_approval_chain
from apps.accounts.services_approval_chain import describe_chain, skips_first_stage
from apps.accounts.services_department_head import department_head
from apps.accounts.services_hr_partner import branch_hr_partner
from apps.accounts.tests_employee_scope import make_branch
from apps.branch.models import Branch
from core.cache_service import ApprovalWorkflowCacheService

BRANCH = 'Dept Head Branch'
LEAVE = 'leave'
APPROVE = ['leave.approve', 'leave.view']


def _client(user) -> APIClient:
    client = APIClient()
    client.force_authenticate(user=user)
    return client


class _OrgChart(TestCase):
    """Company > Delivery (department, headed) > Web Team (no head): the employee sits in the team."""

    def setUp(self):
        cache.clear()
        ApprovalWorkflowRule.objects.update_or_create(workflow_type=LEAVE, defaults={'l1_approver_kind': 'hr', 'l2_approver_kind': 'department_head'})
        ApprovalWorkflowCacheService.invalidate(LEAVE)
        self.company = OrgUnit.objects.create(name='DH Company')
        self.delivery = OrgUnit.objects.create(name='DH Delivery', parent=self.company, is_department_level=True)
        self.team = OrgUnit.objects.create(name='DH Web Team', parent=self.delivery)
        self.hr = self._person('dh-hr@example.com', '31000001', permissions=['employees.view', 'employees.edit', 'employees.create', *APPROVE])
        self.ceo = self._seat(self.company, 'DH CEO', '31000002', chief=True)
        self.head = self._seat(self.delivery, 'DH Delivery Head', '31000003', chief=True)
        self.employee = self._seat(self.team, 'DH Developer', '31000004', permissions=[])
        make_branch('DHB', BRANCH)
        Branch.objects.filter(branch_name=BRANCH).update(hr=self.hr)
        User.objects.filter(pk=self.employee.pk).update(hr=self.hr)
        self.employee.refresh_from_db()

    def _person(self, email, employee_id, permissions=(), **extra) -> User:
        role = make_role(f'dh_{employee_id}', permission_codenames=list(permissions))
        return make_user(email, role=role, employee_id=employee_id, branch=BRANCH, full_name=extra.pop('full_name', f'Person {employee_id[-2:]}'), **extra)

    def _seat(self, unit, title, employee_id, *, chief=False, permissions=APPROVE) -> User:
        """Somebody holding one position in `unit`, with the permissions on that position."""
        from apps.accounts.models import Permission, PositionPermission

        person = make_user(f'dh-{employee_id}@example.com', employee_id=employee_id, branch=BRANCH, full_name=f'Person {employee_id[-2:]}')
        position = Position.objects.create(org_unit=unit, title=title, is_chief=chief, can_manage_team=chief)
        for codename in permissions:
            permission, _ = Permission.objects.get_or_create(codename=codename, defaults={'name': codename})
            PositionPermission.objects.get_or_create(position=position, permission=permission)
        Placement.objects.create(position=position, employee=person, effective_from=datetime.date(2021, 1, 1))
        return person


class DepartmentHeadTests(_OrgChart):
    def test_the_head_of_the_department_not_of_the_team_is_used(self):
        lead = self._seat(self.team, 'DH Team Lead', '31000005', chief=True)
        self.assertEqual(department_head(self.employee).user, self.head)
        self.assertNotEqual(department_head(self.employee).user, lead)

    def test_a_vacant_department_seat_hands_over_to_the_unit_above(self):
        Placement.objects.filter(employee=self.head).update(effective_to=datetime.date.today() - datetime.timedelta(days=1))
        found = department_head(self.employee)
        self.assertEqual((found.user, found.headed_unit, found.is_inherited), (self.ceo, 'DH Company', True))

    def test_an_inactive_head_is_nobody_and_the_head_is_never_their_own_head(self):
        self.assertEqual(department_head(self.head).user, self.ceo)
        User.objects.filter(pk__in=[self.head.pk, self.ceo.pk]).update(is_active=False)
        self.assertIsNone(department_head(self.employee).user)

    def test_hr_comes_from_the_branch_configuration_and_is_never_guessed(self):
        self.assertEqual(branch_hr_partner(BRANCH), self.hr)
        self.assertIsNone(branch_hr_partner(BRANCH, employee=self.hr))
        Branch.objects.filter(branch_name=BRANCH).update(hr=None)
        self.assertEqual(branch_hr_partner(BRANCH), self.hr)   # the only HR person there
        self._person('dh-hr2@example.com', '31000006', permissions=['employees.edit', *APPROVE])
        self.assertIsNone(branch_hr_partner(BRANCH))           # two of them: choosing one would be a guess


class ChainTests(_OrgChart):
    def test_l1_is_hr_and_l2_is_the_department_head(self):
        self.assertEqual(resolve_approval_chain(self.employee, LEAVE), (self.hr, self.head))
        labels = [stage['label'] for stage in describe_chain(self.employee, LEAVE)['stages']]
        self.assertEqual(labels, ['L1 HR approver', 'L2 approver (department head)'])

    def test_somebody_chosen_by_hand_replaces_the_department_head(self):
        EmployeeApprovalOverride.objects.create(employee=self.employee, workflow_type=LEAVE, l2_override=self.ceo)
        self.assertEqual(resolve_approval_chain(self.employee, LEAVE), (self.hr, self.ceo))

    def test_without_any_head_the_reporting_manager_decides_and_the_reason_is_shown(self):
        manager = self._person('dh-manager@example.com', '31000007', permissions=APPROVE)
        User.objects.filter(pk__in=[self.head.pk, self.ceo.pk]).update(is_active=False)
        User.objects.filter(pk=self.employee.pk).update(reporting_manager=manager, reporting_manager_from_org_chart=False)
        self.employee.refresh_from_db()
        self.assertEqual(resolve_approval_chain(self.employee, LEAVE), (self.hr, manager))
        chain = describe_chain(self.employee, LEAVE)
        self.assertIn('No department head is assigned for DH Delivery', chain['stages'][1]['note'])
        self.assertTrue(chain['can_submit'])
        self.assertEqual(chain['warnings'], [])

    def test_managers_do_not_skip_a_first_stage_that_belongs_to_hr(self):
        self.assertFalse(skips_first_stage(self.head, LEAVE))
        ApprovalWorkflowRule.objects.filter(workflow_type=LEAVE).update(l1_approver_kind='reporting_manager')
        ApprovalWorkflowCacheService.invalidate(LEAVE)
        self.assertTrue(skips_first_stage(self.head, LEAVE))

    def test_one_person_never_decides_both_stages(self):
        Branch.objects.filter(branch_name=BRANCH).update(hr=self.head)
        User.objects.filter(pk=self.employee.pk).update(hr=self.head)
        self.employee.refresh_from_db()
        l1, l2 = resolve_approval_chain(self.employee, LEAVE)
        self.assertEqual((l1, l2), (self.head, self.ceo))


class PreviewTests(_OrgChart):
    def _preview(self, user=None, **params):
        client = _client(user) if user else APIClient()
        return client.get(reverse('approver-preview'), params)

    def test_a_new_hire_is_shown_the_hr_person_and_the_department_head(self):
        seat = Position.objects.create(org_unit=self.team, title='DH New Seat')
        data = self._preview(self.hr, position=str(seat.pk), branch=BRANCH).json()['data']
        self.assertEqual(data['l1']['user']['employee_id'], self.hr.employee_id)
        self.assertEqual(data['l2']['user']['employee_id'], self.head.employee_id)
        self.assertEqual((data['l1']['message'], data['l2']['message']), ('', ''))

    def test_a_missing_approver_comes_with_a_message(self):
        User.objects.filter(pk__in=[self.head.pk, self.ceo.pk]).update(is_active=False)
        seat = Position.objects.create(org_unit=self.team, title='DH New Seat 2')
        data = self._preview(self.hr, position=str(seat.pk), branch='A Branch Without HR').json()['data']
        self.assertIsNone(data['l1']['user'])
        self.assertIn('No HR approver is set for A Branch Without HR', data['l1']['message'])
        self.assertIsNone(data['l2']['user'])
        self.assertIn('No department head is assigned for DH Delivery', data['l2']['message'])

    def test_access(self):
        seat = Position.objects.create(org_unit=self.team, title='DH New Seat 3')
        self.assertEqual(self._preview(position=str(seat.pk)).status_code, 401)
        self.assertEqual(self._preview(self.employee, position=str(seat.pk)).status_code, 403)
        self.assertEqual(self._preview(self.hr, position='not-an-id').status_code, 404)


class AssignmentTests(_OrgChart):
    def test_l2_cannot_be_chosen_and_the_automatic_people_are_listed(self):
        url = reverse('employee-approver-assignments', args=[self.employee.employee_id])
        client = _client(self.hr)
        refused = client.put(url, {'l2_approver_id': str(self.ceo.pk)}, format='json')
        self.assertEqual(refused.status_code, 400, refused.content)
        self.assertIn('organisation chart', refused.json()['data']['l2_approver_id'])
        data = client.get(url).json()['data']
        self.assertEqual(data['automatic']['l2']['user']['employee_id'], self.head.employee_id)
        self.assertEqual(data['automatic']['l1']['user']['employee_id'], self.hr.employee_id)
        self.assertFalse(EmployeeApprovalOverride.objects.filter(employee=self.employee).exists())


class LeaveJourneyTests(_OrgChart):
    def test_a_request_goes_to_hr_first_and_the_department_head_second(self):
        from apps.hrms.models import REQ_APPROVED, REQ_L2_PENDING, REQ_PENDING, LeaveBalance, LeavePolicy, LeaveRequest
        from apps.notifications.models import Notification

        LeavePolicy.objects.update_or_create(leave_type='casual', defaults={
            'annual_days': 8, 'is_active': True, 'minimum_notice_period': 0, 'maximum_consecutive_days': 0,
            'minimum_service_period': 0, 'applicable_gender': 'all', 'allow_probation_leave': True})
        day = datetime.date.today() + datetime.timedelta(days=1)
        while day.weekday() >= 5:
            day += datetime.timedelta(days=1)
        LeaveBalance.objects.update_or_create(employee=self.employee, leave_type='casual', year=day.year, defaults={'total_days': 8, 'used_days': 0})
        created = _client(self.employee).post(reverse('leave-request-list'), {
            'leave_type': 'casual', 'duration': 'full_day', 'start_date': day.isoformat(), 'end_date': day.isoformat(), 'reason': 'Family function'}, format='json')
        self.assertEqual(created.status_code, 201, created.json())
        leave = LeaveRequest.objects.get(pk=created.json()['data']['id'])
        self.assertEqual((leave.status, leave.l1_approver, leave.l2_approver), (REQ_PENDING, self.hr, self.head))

        url = reverse('leave-request-approve', args=[leave.pk])
        self.assertEqual(_client(self.head).post(url, {'action': 'approve'}, format='json').status_code, 403)   # not yet their turn
        self.assertEqual(_client(self.hr).post(url, {'action': 'approve'}, format='json').status_code, 200)
        leave.refresh_from_db()
        self.assertEqual(leave.status, REQ_L2_PENDING)
        self.assertEqual(_client(self.head).post(url, {'action': 'approve'}, format='json').status_code, 200)
        leave.refresh_from_db()
        self.assertEqual(leave.status, REQ_APPROVED)
        texts = ' '.join(Notification.objects.filter(user=self.employee).values_list('message', flat=True))
        self.assertIn('(Department Head)', texts)
        self.assertNotIn('forwarded to HR', texts)


class LeaveRuleUpdateTests(TestCase):
    """Update 0255 moves the shipped leave rule only, never one an administrator saved."""

    def _rule_after_the_update(self, updated_by: User | None) -> tuple[str, str]:
        from importlib import import_module

        from django.apps import apps
        ApprovalWorkflowRule.objects.update_or_create(workflow_type=LEAVE, defaults={
            'l1_approver_kind': 'reporting_manager', 'l2_approver_kind': 'hr', 'updated_by': updated_by,
        })
        import_module('apps.accounts.migrations.0255_department_head_approver').use_hr_then_department_head(apps, None)
        rule = ApprovalWorkflowRule.objects.get(workflow_type=LEAVE)
        return rule.l1_approver_kind, rule.l2_approver_kind

    def test_the_shipped_rule_moves_and_a_saved_one_stays(self):
        self.assertEqual(self._rule_after_the_update(None), ('hr', 'department_head'))
        self.assertEqual(self._rule_after_the_update(make_user('rule-admin@example.com', is_superuser=True)), ('reporting_manager', 'hr'))
