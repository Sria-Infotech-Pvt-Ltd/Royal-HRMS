"""The list of people somebody may raise a position change for ("My team" on the Position Changes page)."""
from __future__ import annotations

from django.db import connection
from django.test.utils import CaptureQueriesContext

from apps.accounts.models import PositionChangeSettings, User
from apps.accounts.position_change_test_support import PositionChangeTestCase
from apps.accounts.services_placement import assign_position
from apps.accounts.services_position_change_access import raise_access

URL = '/api/position-changes/team/'


class TeamListTests(PositionChangeTestCase):
    def team(self, user, query=''):
        response = self.api(user).get(URL + query)
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()['data']

    def codes(self, user, query=''):
        return [row['employee_id'] for row in self.team(user, query)['results']]

    def test_a_manager_sees_their_own_people_with_the_position_they_hold(self):
        data = self.team(self.manager)
        self.assertEqual(data['count'], 1)
        self.assertEqual(data['results'][0], {
            'id': str(self.employee.pk), 'employee_id': self.employee.employee_id, 'name': self.employee.full_name,
            'current_position': 'Software Engineer', 'department': 'Delivery Unit', 'open_request': None, 'has_draft': False,
        })

    def test_nobody_else_sees_them(self):
        for person in (self.other_manager, self.hr, self.admin, self.colleague, self.employee):
            self.assertEqual(self.codes(person), [], person.email)
        self.assertEqual(self.client.get(URL).status_code, 401)

    def test_the_row_says_what_is_already_under_way(self):
        change_id = self.draft().json()['data']['id']
        self.assertTrue(self.team(self.manager)['results'][0]['has_draft'])
        self.step(self.manager, change_id, 'submit')
        row = self.team(self.manager)['results'][0]
        self.assertEqual((row['has_draft'], row['open_request']['id'], row['open_request']['status']), (False, change_id, 'pending_hr'))

    def test_the_list_and_the_button_always_agree(self):
        """Managers found in every way: stored, stored but inactive, the chief of the org unit, the reporting approver, HR Admin."""
        chief = self.person('chief')
        assign_position(chief, self.seat(self.new_unit, 'Unit Head', is_chief=True, can_manage_team=True), effective_from=self.since)
        by_chart = self.person('bychart')
        assign_position(by_chart, self.new_seat, effective_from=self.since)
        by_approver = self.person('byapprover', reporting_approver=self.other_manager)
        gone = self.person('gone', team=True, is_active=False)
        self.person('leftbehind', reporting_manager=gone)
        self.person('inactive', reporting_manager=self.manager, is_active=False)
        self.assertEqual(self.codes(chief), [by_chart.employee_id])
        self.assertEqual(self.codes(self.other_manager), [by_approver.employee_id])
        PositionChangeSettings.objects.update_or_create(is_singleton=True, defaults={'can_admin_raise': True})
        for actor in User.objects.filter(is_active=True):
            allowed = {person.employee_id for person in User.objects.all() if raise_access(actor, person).is_allowed}
            self.assertEqual(set(self.codes(actor, '?page_size=100')), allowed, actor.email)

    def test_search_pages_and_a_steady_number_of_queries(self):
        api = self.api(self.manager)
        api.get(URL)   # fills the permission cache
        before = self._queries(api)
        for number in range(5):
            self.person(f'extra{number}', reporting_manager=self.manager)
            self.person(f'unmapped{number}')
        self.assertEqual(self._queries(api), before)
        self.assertEqual(self.codes(self.manager, '?search=extra3%20'), [User.objects.get(email='extra3@example.com').employee_id])
        self.assertEqual(self.codes(self.manager, f'?search={self.employee.employee_id}'), [self.employee.employee_id])
        self.assertEqual(self.codes(self.manager, '?search=unmapped'), [])
        page = self.team(self.manager, '?page=2&page_size=4')
        self.assertEqual((page['count'], page['total_pages'], len(page['results'])), (6, 2, 2))

    def _queries(self, api) -> int:
        with CaptureQueriesContext(connection) as captured:
            api.get(URL)
        return len(captured)
