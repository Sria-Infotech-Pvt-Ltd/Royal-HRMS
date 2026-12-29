"""Giving several employees a first position at once: what cannot be done is skipped with a reason, and somebody who already has a position is never
moved here (that takes an approved position change request)."""
from __future__ import annotations

from datetime import timedelta

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user, TEST_BRANCH_NAME
from apps.accounts.models import AuditLog, OrgUnit, Placement, Position
from apps.accounts.services_placement import assign_position, current_placement
from apps.accounts.services_position_guard import DIRECT_CHANGE_MESSAGE

START = timezone.localdate() - timedelta(days=60)


class BulkMoveOrgUnitTests(TestCase):
    def setUp(self):
        cache.clear()
        self.new_unit = OrgUnit.objects.create(name='New Unit')
        self.hr = make_user('hr-move@test.com', role=make_role('hr_move', permission_codenames=['employees.edit', 'employees.view']), branch=TEST_BRANCH_NAME)
        self.viewer = make_user('viewer-move@test.com', role=make_role('viewer_move', permission_codenames=['employees.view']), branch=TEST_BRANCH_NAME)
        self.people, self.new_seats = [], []
        for number in range(3):
            person = make_user(f'mover{number}@test.com', employee_id=f'3000000{number}', full_name=f'Mover {number}', branch=TEST_BRANCH_NAME)
            self.people.append(person)
            self.new_seats.append(Position.objects.create(org_unit=self.new_unit, title=f'Analyst {number}', grade='L3'))

    def _held_seat(self, person):
        seat = Position.objects.create(org_unit=OrgUnit.objects.create(name='Old Unit'), title='Analyst', grade='L3')
        assign_position(person, seat, effective_from=START)
        return seat

    def _post(self, moves, actor=None, **extra):
        client = APIClient()
        client.force_authenticate(user=actor or self.hr)
        return client.post(reverse('employee-bulk-move-org-unit'), {'moves': moves, **extra}, format='json')

    def _moves(self, count=3):
        return [{'employee_id': self.people[i].employee_id, 'position_id': str(self.new_seats[i].pk)} for i in range(count)]

    def test_everyone_without_a_position_gets_the_chosen_one(self):
        response = self._post(self._moves(), reason='Team restructure')
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(len(response.json()['data']['moved']), 3)
        today = timezone.localdate()
        for i in range(3):
            self.assertEqual(current_placement(self.new_seats[i], today).employee_id, self.people[i].pk)
        self.assertEqual(AuditLog.objects.filter(changes__via='bulk_move_org_unit').count(), 3)

    def test_somebody_who_has_a_position_is_skipped_and_stays_there(self):
        seat = self._held_seat(self.people[0])
        data = self._post(self._moves()).json()['data']
        self.assertEqual([row['employee_id'] for row in data['moved']], [person.employee_id for person in self.people[1:]])
        self.assertEqual(data['skipped'][0]['reason'], DIRECT_CHANGE_MESSAGE)
        self.assertEqual(current_placement(seat, timezone.localdate()).employee_id, self.people[0].pk)
        self.assertIsNone(current_placement(self.new_seats[0], timezone.localdate()))

    def test_a_taken_seat_a_duplicate_seat_and_an_unknown_employee_are_skipped_the_rest_still_move(self):
        other = make_user('occupant@test.com', employee_id='30000099', branch=TEST_BRANCH_NAME)
        assign_position(other, self.new_seats[0], effective_from=START)
        moves = self._moves()
        moves[2]['position_id'] = str(self.new_seats[1].pk)   # the same seat twice in one request
        moves.append({'employee_id': 'NOPE', 'position_id': str(self.new_seats[2].pk)})
        data = self._post(moves).json()['data']
        reasons = {row['employee_id']: row['reason'] for row in data['skipped']}
        self.assertEqual([row['employee_id'] for row in data['moved']], [self.people[1].employee_id])
        self.assertIn('is held by', reasons[self.people[0].employee_id])
        self.assertIn('already taken', reasons[self.people[2].employee_id])
        self.assertEqual(reasons['NOPE'], 'Employee not found.')
        self.assertFalse(Placement.objects.filter(employee__in=[self.people[0], self.people[2]]).exists())   # skipped people get nothing

    def test_moving_into_the_seat_already_held_is_skipped(self):
        seat = self._held_seat(self.people[0])
        data = self._post([{'employee_id': self.people[0].employee_id, 'position_id': str(seat.pk)}]).json()['data']
        self.assertEqual(data['skipped'][0]['reason'], 'Already in this position.')

    def test_a_future_date_starts_the_position_on_that_day(self):
        tomorrow = timezone.localdate() + timedelta(days=1)
        self.assertEqual(self._post(self._moves(1), effective_date=tomorrow.isoformat()).status_code, 200)
        self.assertIsNone(current_placement(self.new_seats[0], timezone.localdate()))
        self.assertEqual(current_placement(self.new_seats[0], tomorrow).employee_id, self.people[0].pk)

    def test_bad_requests_are_refused(self):
        self.assertEqual(self._post([]).status_code, 400)
        self.assertEqual(self._post(self._moves(1), effective_date='not-a-date').status_code, 400)
        yesterday = (timezone.localdate() - timedelta(days=1)).isoformat()
        self.assertEqual(self._post(self._moves(1), effective_date=yesterday).status_code, 400)
        self.assertEqual(self._post(self._moves(1), actor=self.viewer).status_code, 403)
        self.assertIsNone(current_placement(self.new_seats[0], timezone.localdate()))

    def test_a_long_reason_is_cut_to_the_placement_note_length_and_everyone_still_moves(self):
        data = self._post(self._moves(), reason='x' * 400).json()['data']
        self.assertEqual(len(data['moved']), 3, data)
        self.assertEqual(len(Placement.objects.get(employee=self.people[0], position=self.new_seats[0]).note), 255)

    def test_an_inactive_employee_is_not_given_a_seat(self):
        self.people[0].is_active = False
        self.people[0].save(update_fields=['is_active'])
        data = self._post(self._moves(1)).json()['data']
        self.assertEqual(data['skipped'][0]['reason'], 'Employee not found.')
        self.assertIsNone(current_placement(self.new_seats[0], timezone.localdate()))

    def test_a_seat_with_a_holder_starting_later_is_not_vacant(self):
        newcomer = make_user('newcomer@test.com', employee_id='30000098', branch=TEST_BRANCH_NAME)
        assign_position(newcomer, self.new_seats[0], effective_from=timezone.localdate() + timedelta(days=30))
        data = self._post(self._moves(1)).json()['data']
        self.assertIn('is taken by', data['skipped'][0]['reason'])
        self.assertFalse(Placement.objects.filter(employee=self.people[0]).exists())

    def test_the_same_employee_twice_moves_once_and_the_repeat_is_skipped(self):
        moves = [
            {'employee_id': self.people[0].employee_id, 'position_id': str(self.new_seats[0].pk)},
            {'employee_id': self.people[0].employee_id, 'position_id': str(self.new_seats[1].pk)},
        ]
        data = self._post(moves).json()['data']
        self.assertEqual(len(data['moved']), 1)
        self.assertEqual(data['skipped'][0]['reason'], 'This employee is already being moved in this request.')
        self.assertEqual(current_placement(self.new_seats[0], timezone.localdate()).employee_id, self.people[0].pk)
        self.assertIsNone(current_placement(self.new_seats[1], timezone.localdate()))
        self.assertEqual(AuditLog.objects.filter(changes__via='bulk_move_org_unit').count(), 1)

