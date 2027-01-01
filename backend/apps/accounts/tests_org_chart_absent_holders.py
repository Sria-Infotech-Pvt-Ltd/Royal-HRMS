"""The organisation chart leaves out people who left and people whose account is disabled (services_org_chart_holders)."""
from __future__ import annotations

import datetime

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import OrgUnit, Placement, Position
from apps.accounts.services_org_chart_holders import absent_holders
from apps.hrms.models import SEP_APPROVED, SeparationRequest

LONG_AGO = datetime.date(2026, 1, 5)


def leave_on(employee, last_day: datetime.date) -> SeparationRequest:
    return SeparationRequest.objects.create(
        employee=employee, separation_type='resignation', request_date=last_day - datetime.timedelta(days=30),
        proposed_last_working_day=last_day, status=SEP_APPROVED,
    )


class AbsentHoldersTests(TestCase):
    def setUp(self):
        self.today = timezone.localdate()
        self.client = APIClient()
        self.viewer = make_user('chart-view@test.com', role=make_role('absent_view', permission_codenames=['org_chart.view']))
        self.unit = OrgUnit.objects.create(name='Absent Unit')
        self.working = self._seat('Working seat', 'absent-working@test.com', 'ABS001')
        self.left = self._seat('Left seat', 'absent-left@test.com', 'ABS002')
        self.disabled = self._seat('Disabled seat', 'absent-disabled@test.com', 'ABS003', login_disabled=True)
        self.inactive = self._seat('Inactive seat', 'absent-inactive@test.com', 'ABS004', is_active=False)
        leave_on(self.left, self.today - datetime.timedelta(days=1))

    def _seat(self, title, email, code, *, is_chief=False, **extra):
        holder = make_user(email, employee_id=code, full_name=title.replace(' seat', ' Person'), date_of_joining=LONG_AGO, **extra)
        position = Position.objects.create(org_unit=self.unit, title=title, is_chief=is_chief)
        Placement.objects.create(position=position, employee=holder, effective_from=LONG_AGO)
        return holder

    def _rows(self, user=None, **params) -> dict:
        self.client.force_authenticate(user=user or self.viewer)
        response = self.client.get(reverse('position-list'), {'page_size': 1000, **params})
        self.assertEqual(response.status_code, 200, response.data)
        data = response.data['data']
        return {row['title']: row for row in data['results'] if str(row['org_unit']) == str(self.unit.pk)}

    def test_who_is_absent_and_whether_they_left(self):
        self.assertEqual(absent_holders(), {self.left.pk: True, self.disabled.pk: False, self.inactive.pk: True})

    def test_only_the_person_who_works_here_is_shown(self):
        rows = self._rows()
        self.assertEqual(rows['Working seat']['holder_employee_id'], 'ABS001')
        for title in ('Left seat', 'Disabled seat', 'Inactive seat'):
            with self.subTest(title):
                row = rows[title]
                self.assertIsNone(row['holder'])
                self.assertFalse(row['holder_name'])
                self.assertFalse(row['holder_employee_id'])
                self.assertIsNone(row['holder_photo_url'])

    def test_only_a_disabled_account_keeps_its_seat(self):
        kept = {title: row['is_seat_kept'] for title, row in self._rows().items()}
        self.assertEqual(kept, {'Working seat': False, 'Left seat': False, 'Disabled seat': True, 'Inactive seat': False})

    def test_an_enabled_account_is_shown_again(self):
        self.disabled.login_disabled = False
        self.disabled.save()
        row = self._rows()['Disabled seat']
        self.assertEqual((row['holder_employee_id'], row['is_seat_kept']), ('ABS003', False))

    def test_somebody_on_their_last_day_is_still_shown(self):
        leaver = self._seat('Last day seat', 'absent-lastday@test.com', 'ABS005')
        leave_on(leaver, self.today)
        self.assertEqual(self._rows()['Last day seat']['holder_employee_id'], 'ABS005')

    def test_the_chart_of_a_past_day_shows_who_held_the_seats_then(self):
        rows = self._rows(asOf=(self.today - datetime.timedelta(days=5)).isoformat())
        self.assertEqual({row['holder_employee_id'] for row in rows.values()}, {'ABS001', 'ABS002', 'ABS003', 'ABS004'})

    def test_the_list_needs_one_query_for_absent_people_however_many_rows(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        self._rows()
        with CaptureQueriesContext(connection) as few:
            self._rows()
        for number in range(4):
            self._seat(f'More seat {number}', f'absent-more{number}@test.com', f'ABS1{number}')
        with CaptureQueriesContext(connection) as many:
            self._rows()
        self.assertEqual(len(many), len(few))

    def test_the_overview_counts_the_hidden_seats_as_vacant(self):
        self.client.force_authenticate(user=self.viewer)
        data = self.client.get(reverse('org-overview')).data['data']
        row = next(row for row in data['headcount_by_unit'] if row['name'] == 'Absent Unit')
        self.assertEqual(row['headcount'], 1)

    def test_the_history_of_a_seat_leaves_out_the_hidden_holder_but_keeps_their_past(self):
        position = Position.objects.get(title='Disabled seat')
        self.client.force_authenticate(user=self.viewer)
        url = reverse('position-placement-list', args=[position.pk])
        self.assertEqual(self.client.get(url).data['data'], [])
        Placement.objects.filter(position=position).update(effective_to=self.today - datetime.timedelta(days=10))
        self.assertEqual(len(self.client.get(url).data['data']), 1)

    def test_a_seat_a_disabled_person_is_still_to_start_in_is_kept(self):
        position = Position.objects.get(title='Disabled seat')
        Placement.objects.filter(position=position).update(effective_from=self.today + datetime.timedelta(days=5))
        row = self._rows()['Disabled seat']
        self.assertEqual((row['holder'], row['scheduled'], row['is_seat_kept']), (None, None, True))

    def _newcomer(self):
        return make_user('absent-new@test.com', employee_id='ABS020', full_name='New Person', date_of_joining=self.today)

    def test_the_seat_of_somebody_who_left_is_free_everywhere(self):
        from apps.accounts.services_placement import occupied_seat_refusal
        from apps.accounts.services_position_change_rules import vacant_positions
        from apps.accounts.services_position_guard import seat_in_use

        newcomer = self._newcomer()
        free = {position.title for position in vacant_positions(newcomer, self.today)}
        for title, is_free in (('Left seat', True), ('Working seat', False), ('Disabled seat', False)):
            with self.subTest(title):
                position = Position.objects.get(title=title)
                self.assertEqual(seat_in_use(position) is None, is_free)
                self.assertEqual(occupied_seat_refusal(newcomer, position) is None, is_free)
                self.assertEqual(title in free, is_free)

    def test_renaming_or_closing_that_seat_does_not_touch_whoever_left(self):
        editor = make_user('absent-editor@test.com', role=make_role('absent_edit', permission_codenames=['org_chart.view', 'org_structure.edit']))
        self.left.designation, self.left.designation_synced_from_position = 'Left seat', True
        self.left.save()
        position = Position.objects.get(title='Left seat')
        self.client.force_authenticate(user=editor)
        response = self.client.patch(reverse('position-detail', args=[position.pk]), {'title': 'Renamed seat'}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.left.refresh_from_db()
        self.assertEqual(self.left.designation, 'Left seat')
        self.assertEqual(Placement.objects.get(position=position).effective_to, self.today - datetime.timedelta(days=1))
        self.assertEqual(self.client.post(reverse('position-deactivate', args=[position.pk])).status_code, 200)
        kept = Position.objects.get(title='Disabled seat')
        self.assertEqual(self.client.post(reverse('position-deactivate', args=[kept.pk])).status_code, 409)

    def test_a_seat_left_today_is_free_from_tomorrow_and_says_so(self):
        from apps.accounts.services_placement import assign_position
        from apps.accounts.services_position_guard import PositionChangeRequired

        position, newcomer = Position.objects.get(title='Inactive seat'), self._newcomer()
        Placement.objects.filter(position=position).update(effective_to=self.today)
        tomorrow = self.today + datetime.timedelta(days=1)
        with self.assertRaises(PositionChangeRequired) as refused:
            assign_position(newcomer, position, effective_from=self.today)
        self.assertIn(tomorrow.strftime('%d-%m-%Y'), str(refused.exception.detail))
        self.assertEqual(assign_position(newcomer, position, effective_from=tomorrow).employee, newcomer)

    def test_without_sign_in_nothing_is_shown(self):
        self.client.force_authenticate(user=None)
        for name in ('position-list', 'org-overview'):
            self.assertEqual(self.client.get(reverse(name)).status_code, 401)
