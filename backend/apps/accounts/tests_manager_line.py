"""
Who approves what, under the rule "dotted-line manager, then the next manager above": the head of the unit is the reporting manager,
vacant seats are passed over, HR is never L2, and nobody loses their approver while head positions are still empty.
"""
from __future__ import annotations

import datetime

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.factories import make_permission, make_role, make_user
from apps.accounts.models import ApprovalWorkflowRule, OrgUnit, Placement, Position, PositionPermission, User
from apps.accounts.services_approval import follows_org_chart, resolve_approval_chain, workflow_rule
from apps.accounts.services_approval_chain import ADMIN_DECIDES, describe_chain
from apps.accounts.services_manager_line import managers_above, managers_to_inform
from apps.accounts.services_reporting_line import resolve_manager_with_source
from apps.notifications.manager_notices import inform_managers
from apps.notifications.models import Notification
from core.cache_service import ApprovalWorkflowCacheService

BRANCH, LEAVE = 'Line Branch', 'leave'
APPROVE = ['leave.approve', 'leave.view']


class ManagerLineTestCase(TestCase):
    """Company (head) > Division (head) > Department (head) > Team (vacant head seat): the employee sits in the team."""

    def setUp(self):
        cache.clear()
        for workflow in ('leave', 'wfh'):
            ApprovalWorkflowRule.objects.update_or_create(
                workflow_type=workflow, defaults={'l1_approver_kind': 'reporting_manager', 'l2_approver_kind': 'next_manager'})
            ApprovalWorkflowCacheService.invalidate(workflow)
        self.count = 0
        parent, self.heads = None, []
        for name in ('ML Company', 'ML Division', 'ML Department'):
            parent = OrgUnit.objects.create(name=name, parent=parent)
            self.heads.append(self.seated(parent, chief=True))
        self.ceo, self.division_head, self.department_head = self.heads
        self.team = OrgUnit.objects.create(name='ML Team', parent=parent)
        Position.objects.create(org_unit=self.team, title='Team Head', is_chief=True)   # vacant
        self.employee = self.seated(self.team, keys=())
        self.daily = self.seated(self.team)

    def seated(self, unit: OrgUnit, *, chief=False, keys=APPROVE) -> User:
        self.count += 1
        person = make_user(f'ml{self.count}@example.com', employee_id=f'ML{self.count:03d}', branch=BRANCH, full_name=f'Person {self.count}')
        position = Position.objects.create(org_unit=unit, title=f'Seat {self.count}', is_chief=chief)
        for codename in keys:
            PositionPermission.objects.create(position=position, permission=make_permission(codename))
        Placement.objects.create(position=position, employee=person, effective_from=datetime.date(2021, 1, 1))
        return person

    def leave_seat(self, person: User) -> None:
        Placement.objects.filter(employee=person).delete()

    def choose_daily(self) -> None:
        self.employee.dotted_line_manager = self.daily
        self.employee.save(update_fields=['dotted_line_manager'])

    def chain(self, workflow: str = LEAVE) -> tuple:
        return resolve_approval_chain(User.objects.get(pk=self.employee.pk), workflow)


class ApprovalLevelTests(ManagerLineTestCase):
    def test_without_a_dotted_line_manager_the_reporting_manager_then_the_next_one_up(self):
        self.assertTrue(follows_org_chart(workflow_rule(LEAVE)))
        self.assertEqual(managers_above(self.employee), [self.department_head, self.division_head, self.ceo])
        self.assertEqual(self.chain(), (self.department_head, self.division_head))

    def test_the_dotted_line_manager_decides_first_and_then_the_manager_above_the_reporting_manager(self):
        self.choose_daily()
        self.assertEqual(self.chain(), (self.daily, self.division_head))

    def test_a_vacant_seat_is_passed_over(self):
        self.leave_seat(self.division_head)
        self.assertEqual(self.chain(), (self.department_head, self.ceo))
        self.leave_seat(self.department_head)
        self.assertEqual(self.chain(), (self.ceo, None))   # nobody further up: one approval is enough

    def test_with_nobody_further_up_the_reporting_manager_confirms_what_the_dotted_line_manager_decided(self):
        self.leave_seat(self.division_head)
        self.leave_seat(self.ceo)
        self.choose_daily()
        self.assertEqual(self.chain(), (self.daily, self.department_head))

    def test_somebody_without_the_permission_for_this_kind_of_request_is_passed_over(self):
        self.assertEqual(self.chain('wfh'), (None, None))   # nobody here holds wfh.approve
        PositionPermission.objects.create(position=Placement.objects.get(employee=self.ceo).position, permission=make_permission('wfh.approve'))
        self.assertEqual(self.chain('wfh'), (self.ceo, None))

    def test_hr_is_never_the_second_level(self):
        hr = make_user('ml-hr@example.com', employee_id='ML900', branch=BRANCH, role=make_role('ml_hr', permission_codenames=[*APPROVE, 'employees.edit']))
        self.employee.hr = hr
        self.employee.save(update_fields=['hr'])
        for person in self.heads:
            self.leave_seat(person)
        self.assertEqual(self.chain(), (None, None))
        description = describe_chain(User.objects.get(pk=self.employee.pk), LEAVE)
        self.assertTrue(description['can_submit'])   # a leave approver of the branch decides until the heads are placed
        self.assertEqual([stage['user'] for stage in description['stages']], [None, None])

    def test_with_no_approver_in_the_branch_a_company_admin_decides(self):
        Placement.objects.exclude(employee=self.employee).delete()
        self.assertFalse(describe_chain(self.employee, LEAVE)['can_submit'])
        admin = make_user('ml-admin@example.com', employee_id='ML901', branch='Head Office', role=make_role('ml_admin', permission_codenames=['settings.edit', *APPROVE]))
        self.assertEqual(self.chain(), (None, admin))
        description = describe_chain(self.employee, LEAVE)
        self.assertTrue(description['can_submit'])
        self.assertEqual((description['stages'][0]['note'], description['stages'][1]['approver_role']), (ADMIN_DECIDES, ''))


class ReportingManagerTests(ManagerLineTestCase):
    def test_the_dotted_line_manager_acts_only_while_nobody_is_placed_above(self):
        self.choose_daily()
        self.assertEqual(resolve_manager_with_source(self.employee).reporting_manager, self.department_head)
        for person in self.heads:
            self.leave_seat(person)
        resolution = resolve_manager_with_source(User.objects.get(pk=self.employee.pk))
        self.assertEqual((resolution.user, resolution.is_acting, resolution.reporting_manager), (self.daily, True, None))

    def test_both_managers_are_informed_once_and_the_one_who_decides_is_not_told_twice(self):
        self.choose_daily()
        self.assertEqual(managers_to_inform(self.employee), [self.department_head, self.daily])
        inform_managers(self.employee, 'Title', 'Text', 'leave_applied', 'leave', told=(self.daily,))
        self.assertEqual(list(Notification.objects.filter(title='Title').values_list('user', flat=True)), [self.department_head.pk])

    def test_a_notice_that_cannot_be_sent_never_stops_the_request(self):
        from unittest import mock
        with mock.patch('apps.accounts.services_manager_line.managers_to_inform', side_effect=RuntimeError('boom')), self.assertLogs('apps.notifications', 'ERROR'):
            inform_managers(self.employee, 'Title', 'Text', 'leave_applied', 'leave')


class PreviewForAHireTests(ManagerLineTestCase):
    def preview(self, user: User, **extra):
        client = APIClient()
        client.force_authenticate(user=user)
        position = Position.objects.create(org_unit=self.team, title='New Developer')
        return client.get(reverse('approver-preview'), {'position': str(position.pk), 'branch': '', **extra})

    def test_a_new_hire_is_shown_who_will_approve(self):
        recruiter = make_user('ml-rec@example.com', employee_id='ML902', branch=BRANCH, role=make_role('ml_rec', permission_codenames=['employees.create']))
        data = self.preview(recruiter, dotted_line=str(self.daily.pk)).json()['data']
        people = [data[level]['user']['employee_id'] for level in ('reporting_manager', 'l1', 'l2')]
        self.assertEqual(people, [self.department_head.employee_id, self.daily.employee_id, self.division_head.employee_id])
        self.assertEqual(self.preview(self.employee).status_code, 403)
        self.assertIn(APIClient().get(reverse('approver-preview')).status_code, (401, 403))
