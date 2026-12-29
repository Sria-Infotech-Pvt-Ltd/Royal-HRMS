"""Saved views of the Employee Directory: private to their owner, checked when saved and again when read."""
from __future__ import annotations

import uuid

from apps.accounts.models import EmployeeDirectoryView, Permission, User
from apps.accounts.services_directory_views import MAX_VIEWS
from apps.accounts.tests_employee_directory import DirectoryTestCase

URL = '/api/employees/directory/views/'
EMAIL_LIST = {
    'columns': ['work_email', 'phone'], 'filters': [{'field': 'work_email', 'op': 'contains', 'value': 'example'}],
    'sort': {'field': 'full_name', 'direction': 'desc'}, 'toolbar': {'employee_type': 'Permanent'},
}


class DirectoryViewTests(DirectoryTestCase):
    def save(self, user, name='Email List', expected=201, config=None, **extra):
        response = self.api(user).post(URL, {'name': name, 'config': EMAIL_LIST if config is None else config, **extra}, format='json')
        self.assertEqual(response.status_code, expected, response.data)
        return response.data.get('data')

    def views(self, user) -> list[dict]:
        return self.api(user).get(URL).data['data']

    def test_a_view_is_still_there_in_a_new_session(self):
        self.save(self.hr, is_default=True)
        [view] = self.views(User.objects.get(pk=self.hr.pk))
        self.assertEqual((view['name'], view['is_default'], view['config'], view['has_removed_parts']), ('Email List', True, EMAIL_LIST, False))

    def test_rename_change_default_and_delete(self):
        first, second = self.save(self.hr, is_default=True), self.save(self.hr, 'Second')
        self.api(self.hr).patch(f"{URL}{second['id']}/", {'is_default': True}, format='json')
        self.assertEqual({view['name']: view['is_default'] for view in self.views(self.hr)}, {'Email List': False, 'Second': True})
        renamed = self.api(self.hr).patch(f"{URL}{first['id']}/", {'name': '  Mail   list '}, format='json').data['data']
        self.assertEqual((renamed['name'], renamed['config']), ('Mail list', EMAIL_LIST))
        self.assertEqual(self.api(self.hr).delete(f"{URL}{second['id']}/").status_code, 200)
        self.assertEqual([view['name'] for view in self.views(self.hr)], ['Mail list'])

    def test_nobody_else_can_read_change_or_delete_it(self):
        view = self.save(self.hr)
        self.assertEqual(self.views(self.full), [])
        for method in ('patch', 'delete'):
            self.assertEqual(getattr(self.api(self.full), method)(f"{URL}{view['id']}/", {'name': 'Mine'}, format='json').status_code, 404)
        self.assertEqual(self.api(self.hr).delete(f'{URL}{uuid.uuid4()}/').status_code, 404)
        self.assertEqual(EmployeeDirectoryView.objects.get().name, 'Email List')
        self.save(self.full)      # the same name is free for someone else

    def test_a_view_cannot_hold_a_field_its_owner_may_not_see(self):
        for config in ({'columns': ['pan_number']}, {'columns': [], 'filters': [{'field': 'annual_ctc', 'op': 'greater_than', 'value': 1}]},
                       {'columns': [], 'sort': {'field': 'date_of_birth'}}):
            self.save(self.viewer, expected=400, config=config)

    def test_a_permission_taken_away_removes_its_fields_from_the_view(self):
        self.save(self.full, config={'columns': ['work_email', 'annual_ctc'], 'filters': [{'field': 'annual_ctc', 'op': 'greater_than', 'value': 1}],
                                     'sort': {'field': 'annual_ctc', 'direction': 'desc'}, 'toolbar': {}})
        pay = Permission.objects.get(codename='payroll.view')
        self.assertTrue(self.full.placements.get().position.position_permissions.filter(permission=pay).delete()[0])
        [view] = self.views(User.objects.get(pk=self.full.pk))
        self.assertEqual(view['config'], {'columns': ['work_email'], 'filters': [], 'sort': None, 'toolbar': {}})
        self.assertTrue(view['has_removed_parts'])

    def test_names_limits_and_shapes(self):
        self.save(self.hr)
        for name in ('email list', '', '   ', 'x' * 61, None, 5):
            self.save(self.hr, name, expected=400)
        for config in ('x', {}, {'columns': ['work_email'], 'toolbar': {'x': 'y'}}):
            self.save(self.hr, 'Other', expected=400, config=config)
        self.save(self.hr, 'Other', expected=400, is_default='yes')
        EmployeeDirectoryView.objects.bulk_create([EmployeeDirectoryView(user=self.hr, name=f'View {n}') for n in range(MAX_VIEWS - 1)])
        self.save(self.hr, 'One too many', expected=400)

    def test_a_search_is_not_kept(self):
        view = self.save(self.hr, config={**EMAIL_LIST, 'toolbar': {'search': 'asha', 'status': 'active'}})
        self.assertEqual(view['config']['toolbar'], {'status': 'active'})
