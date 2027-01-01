"""An administrator lets somebody change positions (and org units) directly: who can be given it, what it allows, and where it ends."""
from __future__ import annotations

from unittest import mock

from rest_framework.test import APIClient

from apps.accounts.models import AuditLog, PositionChangeRequest, PositionDirectEditor, User
from apps.accounts.position_change_test_support import BRANCH, HR_KEYS, OTHER_BRANCH, PositionChangeTestCase
from apps.accounts.services_position_editors import directly_changeable, may_change_directly
from apps.accounts.tests_employee_scope import make_branch

URL = '/api/position-changes/settings/editors/'


class EditorTestCase(PositionChangeTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.north, cls.south = make_branch('PE-N', BRANCH), make_branch('PE-S', OTHER_BRANCH)
        super().setUpTestData()

    def give(self, person: User, branch=None, actor: User | None = None):
        body = {'user': str(person.pk), 'branch': str(branch.pk) if branch else None}
        return self.api(actor or self.admin).post(URL, body, format='json')

    def move_directly(self, actor: User, **overrides):
        saved = self.draft(actor, **overrides)
        self.assertEqual(saved.status_code, 201, saved.content)
        change_id = saved.json()['data']['id']
        with self.captureOnCommitCallbacks(execute=True):
            response = self.step(actor, change_id, 'submit')
        return response, PositionChangeRequest.objects.get(pk=change_id)


class GivingTheRightTests(EditorTestCase):
    def test_an_administrator_gives_it_and_takes_it_back_with_a_record_of_both(self):
        given = self.give(self.hr, self.north)
        self.assertEqual(given.status_code, 201, given.content)
        row = PositionDirectEditor.objects.get()
        self.assertEqual((row.user, row.branch, row.granted_by), (self.hr, self.north, self.admin))
        self.assertEqual(self.give(self.hr, self.north).status_code, 409)
        self.assertEqual(self.api(self.admin).delete(f'{URL}{row.pk}/').status_code, 200)
        self.assertFalse(PositionDirectEditor.objects.exists())
        actions = list(AuditLog.objects.filter(module='position_change').order_by('created_at').values_list('action', 'user'))
        self.assertEqual(actions, [('position_editor_added', self.admin.pk), ('position_editor_removed', self.admin.pk)])

    def test_people_are_found_by_name_or_number(self):
        listed = self.api(self.admin).get(URL, {'q': 'hr2'}).json()['data']
        self.assertTrue(listed['is_ready'])
        self.assertEqual([person['id'] for person in listed['eligible']], [str(self.second_hr.pk)])
        listed = self.api(self.admin).get(URL, {'q': self.hr.employee_id}).json()['data']
        self.assertEqual([person['id'] for person in listed['eligible']], [str(self.hr.pk)])

    def test_only_somebody_who_may_edit_employees_can_get_it_and_nobody_gives_it_to_themselves(self):
        self.assertEqual(self.give(self.colleague).status_code, 400)
        both = self.person('hradmin', keys=[*HR_KEYS, 'settings.edit'])
        self.assertEqual(self.give(both, actor=both).status_code, 403)
        self.assertFalse(PositionDirectEditor.objects.exists())

    def test_no_login_and_no_admin_right(self):
        self.assertIn(APIClient().get(URL).status_code, (401, 403))
        for person in (self.hr, self.employee):
            self.assertEqual(self.api(person).get(URL).status_code, 403)
            self.assertEqual(self.give(self.second_hr, actor=person).status_code, 403)


class UsingTheRightTests(EditorTestCase):
    def test_a_change_applies_at_once_and_says_who_did_it(self):
        self.give(self.hr, self.north)
        response, change = self.move_directly(self.hr)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(change.status, PositionChangeRequest.STATUS_APPROVED)
        self.assertEqual(self.current_seat_id(), self.new_seat.pk)
        self.assertTrue(AuditLog.objects.filter(module='position_change', object_id=str(change.pk), user=self.hr).exists())

    def test_without_it_hr_does_not_change_a_position_directly(self):
        self.assertFalse(may_change_directly(self.hr, self.employee))
        saved = self.draft(self.hr)
        if saved.status_code == 201:
            self.step(self.hr, saved.json()['data']['id'], 'submit')
        self.assertEqual(self.current_seat_id(), self.old_seat.pk)

    def test_it_covers_the_chosen_branch_only(self):
        self.give(self.foreign_hr, self.south)
        self.assertFalse(may_change_directly(self.foreign_hr, self.employee))
        self.assertTrue(may_change_directly(self.foreign_hr, self.person('southerner', branch=OTHER_BRANCH)))
        self.assertNotIn(self.employee, User.objects.filter(directly_changeable(self.foreign_hr)))

    def test_all_branches(self):
        self.give(self.foreign_hr)
        self.assertTrue(may_change_directly(self.foreign_hr, self.employee))
        self.assertIn(self.employee, User.objects.filter(directly_changeable(self.foreign_hr)))

    def test_never_for_ones_own_position_and_it_ends_with_the_permission(self):
        self.give(self.hr)
        self.assertFalse(may_change_directly(self.hr, self.hr))
        self.hr.placements.all().delete()
        self.assertFalse(may_change_directly(User.objects.get(pk=self.hr.pk), self.employee))


class WithoutTheTableTests(EditorTestCase):
    """The migration is not applied yet: the screen says so and everything else works as before."""

    def test_the_screen_says_so_and_nothing_can_be_given(self):
        with mock.patch('apps.accounts.views_position_editors.has_table', return_value=False), \
                mock.patch('apps.accounts.services_position_editors.has_table', return_value=False):
            listed = self.api(self.admin).get(URL)
            self.assertEqual(listed.status_code, 200)
            self.assertFalse(listed.json()['data']['is_ready'])
            self.assertIn('database update', listed.json()['data']['waiting_message'])
            self.assertEqual(self.give(self.hr).status_code, 409)
            self.assertFalse(may_change_directly(self.hr, self.employee))
