"""Perform Action > Org assignment no longer moves anybody to another position: that takes a position change request. It can still give
somebody their first one, applied directly by HR or raised by the reporting manager. A seat someone else holds is never taken."""
from __future__ import annotations

import datetime

from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import EmploymentAction, OrgUnit, Position
from apps.accounts.models_personnel_action import PersonnelActionRequest as PAR
from apps.accounts.services_placement import assign_position, current_placement
from apps.accounts.services_position_guard import DIRECT_CHANGE_MESSAGE

TODAY = datetime.date.today()
BRANCH = 'Move Branch'


def _api(user):
    client = APIClient()
    client.force_authenticate(user=user)
    return client


class OrgAssignmentMoveTests(TestCase):
    def setUp(self):
        cache.clear()
        self.hr = make_user('oam_hr@test.com', full_name='HR', employee_id='OH1', branch=BRANCH, role=make_role(
            'oam_hr', permission_codenames=['employees.view', 'employees.edit', 'employees.approve']))
        self.manager = make_user('oam_mgr@test.com', full_name='Mgr', employee_id='OM1', branch=BRANCH, role=make_role(
            'oam_mgr', can_manage_team=True, permission_codenames=['employees.view', 'employees.raise_action']))
        self.employee = make_user('oam_emp@test.com', full_name='Emp', employee_id='OE1', branch=BRANCH, reporting_manager=self.manager)
        self.newcomer = make_user('oam_new@test.com', full_name='New', employee_id='ON1', branch=BRANCH, reporting_manager=self.manager)
        old_unit, self.new_unit = OrgUnit.objects.create(name='Old Unit'), OrgUnit.objects.create(name='New Unit')
        self.old_seat = Position.objects.create(org_unit=old_unit, title='Analyst', grade='L3')
        self.new_seat = Position.objects.create(org_unit=self.new_unit, title='Analyst', grade='L3')
        self.taken_seat = Position.objects.create(org_unit=self.new_unit, title='Lead', grade='L4')
        assign_position(self.employee, self.old_seat, effective_from=TODAY - datetime.timedelta(days=30))
        assign_position(make_user('oam_other@test.com', employee_id='OX1', branch=BRANCH), self.taken_seat, effective_from=TODAY - datetime.timedelta(days=30))

    def _raise(self, employee, seat):
        return _api(self.manager).post(f'/api/employees/{employee.employee_id}/action-requests/', {
            'action_type': 'org_assignment', 'reason': 'restructuring', 'effective_from': TODAY.isoformat(), 'position': str(seat.pk),
        }, format='json')

    def _direct(self, employee, seat):
        return _api(self.hr).put(f'/api/employees/{employee.employee_id}/', {
            'position': str(seat.pk), 'position_must_be_vacant': True, 'effective_date': TODAY.isoformat(), 'reason': 'restructuring',
        }, format='json')

    def test_nobody_is_moved_to_another_position_directly_or_by_this_request(self):
        for response in (self._direct(self.employee, self.new_seat), self._raise(self.employee, self.new_seat)):
            self.assertEqual(response.status_code, 409, response.content)
            self.assertEqual(response.json()['message'], DIRECT_CHANGE_MESSAGE)
        self.assertEqual(current_placement(self.old_seat, TODAY).employee_id, self.employee.pk)
        self.assertIsNone(current_placement(self.new_seat, TODAY))
        self.assertFalse(PAR.objects.exists())

    def test_hr_gives_a_first_position_directly(self):
        self.assertEqual(self._direct(self.newcomer, self.new_seat).status_code, 200)
        self.assertEqual(current_placement(self.new_seat, TODAY).employee_id, self.newcomer.pk)

    def test_a_seat_someone_else_holds_is_refused_and_nothing_changes(self):
        response = self._direct(self.newcomer, self.taken_seat)
        self.assertEqual(response.status_code, 400)
        self.assertIn('Choose a vacant position', response.json()['message'])
        self.assertFalse(self.newcomer.placements.exists())

    def test_a_manager_raises_a_first_position_and_hr_approval_applies_it(self):
        response = self._raise(self.newcomer, self.new_seat)
        self.assertEqual(response.status_code, 201, response.content)
        self.assertIsNone(current_placement(self.new_seat, TODAY))   # nothing changes before approval
        request_id = response.json()['data']['id']
        self.assertEqual(_api(self.hr).post(f'/api/action-requests/{request_id}/approve/', {}, format='json').status_code, 200)
        self.assertEqual(PAR.objects.get(pk=request_id).status, PAR.STATUS_APPLIED)
        self.assertEqual(current_placement(self.new_seat, TODAY).employee_id, self.newcomer.pk)

    def test_a_work_location_is_changed_with_any_reason_a_request_may_have(self):
        for reason, stored, note in (('restructuring', 'other', 'Restructuring'), ('location_transfer', 'location_transfer', '')):
            raised = _api(self.manager).post(f'/api/employees/{self.employee.employee_id}/action-requests/', {
                'action_type': 'org_assignment', 'reason': reason, 'effective_from': TODAY.isoformat(), 'work_location': f'Site {reason}',
            }, format='json')
            self.assertEqual(raised.status_code, 201, raised.content)
            request_id = raised.json()['data']['id']
            self.assertEqual(_api(self.hr).post(f'/api/action-requests/{request_id}/approve/', {}, format='json').status_code, 200)
            self.assertEqual(PAR.objects.get(pk=request_id).status, PAR.STATUS_APPLIED)
            self.employee.refresh_from_db()
            self.assertEqual(self.employee.work_location, f'Site {reason}')
            change = EmploymentAction.objects.filter(employee=self.employee, action_type__code='ORG_ASSIGNMENT_CHANGE').latest('created_at')
            self.assertEqual((change.reason, change.payload['note']), (stored, note))

    def test_a_move_raised_before_the_rule_can_only_be_rejected(self):
        request_id = self._raise(self.newcomer, self.new_seat).json()['data']['id']
        assign_position(self.newcomer, Position.objects.create(org_unit=self.new_unit, title='Trainee', grade='L1'), effective_from=TODAY)
        self.assertEqual(_api(self.hr).post(f'/api/action-requests/{request_id}/approve/', {}, format='json').status_code, 409)
        self.assertEqual(PAR.objects.get(pk=request_id).status, PAR.STATUS_PENDING)
        rejected = _api(self.hr).post(f'/api/action-requests/{request_id}/reject/', {'note': 'Use Change Position'}, format='json')
        self.assertEqual(rejected.status_code, 200)
        self.assertIsNone(current_placement(self.new_seat, TODAY))

    def test_raising_a_move_into_a_taken_seat_is_refused(self):
        response = self._raise(self.newcomer, self.taken_seat)
        self.assertEqual(response.status_code, 400)
        self.assertIn('Choose a vacant position', response.json()['message'])
