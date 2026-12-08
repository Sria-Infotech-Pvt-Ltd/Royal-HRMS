"""The Hire wizard's Company code dropdown: whoever may hire (employees.create) can list company codes, names only.

The bug: most people allowed to hire did not hold branches.view, so the list was refused and the dropdown said "No matches"
although company codes existed."""
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.branch.models import Branch, City, State


class BranchPickerAccessTests(TestCase):
    def setUp(self):
        cache.clear()
        state, _ = State.objects.get_or_create(code='TG', defaults={'name': 'Telangana'})
        city, _ = City.objects.get_or_create(name='Hyderabad', state=state)
        for code, name in (('KDP', 'Kondapur Office'), ('PUN', 'Pune Office')):
            Branch.objects.create(branch_code=code, branch_name=name, address='Plot 14', state=state, city=city)
        self.client = APIClient()
        self.url = reverse('branch-list-create')

    def _list(self, user):
        self.client.force_authenticate(user=user)
        return self.client.get(self.url, {'page_size': 50})

    def test_someone_who_may_hire_lists_the_company_codes_as_names_only(self):
        hirer = make_user('picker.hirer@test.com', employee_id='EMPBP001', role=make_role(
            'picker_hirer', permission_codenames=['employees.create', 'settings.edit'],
        ))
        response = self._list(hirer)
        self.assertEqual(response.status_code, 200, response.json())
        rows = response.json()['data']['results']
        self.assertEqual(sorted(row['branch_name'] for row in rows), ['Kondapur Office', 'Pune Office'])
        self.assertEqual(set(rows[0]), {'id', 'branch_code', 'branch_name', 'status'})   # no address, GST, HR or counts

    def test_a_hirer_tied_to_one_branch_still_sees_only_that_one(self):
        hirer = make_user('picker.branch@test.com', employee_id='EMPBP002', branch='Kondapur Office', role=make_role(
            'picker_branch_hirer', permission_codenames=['employees.create'],
        ))
        rows = self._list(hirer).json()['data']['results']
        self.assertEqual([row['branch_name'] for row in rows], ['Kondapur Office'])

    def test_someone_who_may_view_company_codes_still_gets_the_full_record(self):
        viewer = make_user('picker.viewer@test.com', employee_id='EMPBP003', role=make_role(
            'picker_viewer', permission_codenames=['branches.view', 'employees.create', 'settings.edit'],
        ))
        row = self._list(viewer).json()['data']['results'][0]
        self.assertIn('employees_count', row)
        self.assertIn('address', row)

    def test_someone_who_may_do_neither_is_refused(self):
        other = make_user('picker.other@test.com', employee_id='EMPBP004', role=make_role(
            'picker_other', permission_codenames=['leave.approve'],
        ))
        self.assertEqual(self._list(other).status_code, 403)
