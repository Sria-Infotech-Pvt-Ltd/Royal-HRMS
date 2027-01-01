"""Saving the Edit form for a manager: a blank reporting_manager_id is accepted, and nobody is named as their manager by hand."""
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user, TEST_BRANCH_NAME


class ManagerEditFormSaveTests(TestCase):
    def setUp(self):
        cache.clear()
        self.admin = make_user('admin-mgr-edit@test.com', role=make_role('admin_mgr_edit', permission_codenames=['employees.edit', 'employees.view']), branch=TEST_BRANCH_NAME)
        self.other = make_user('other-mgr-edit@test.com', employee_id='20000002', branch=TEST_BRANCH_NAME)
        self.subject = make_user('subject-mgr-edit@test.com', role=make_role('subject_mgr_edit', can_manage_team=True), employee_id='20000001', full_name='Manager Subject', branch=TEST_BRANCH_NAME)
        self.client = APIClient()
        self.client.force_authenticate(user=self.admin)
        self.url = reverse('employee-detail', args=[self.subject.employee_id])

    def test_a_blank_reporting_manager_in_a_manager_save_is_accepted(self):
        for blank in (None, ''):
            response = self.client.put(self.url, {'full_name': 'Manager Subject', 'reporting_manager_id': blank}, format='json')
            self.assertEqual(response.status_code, 200, response.content)

    def test_choosing_a_reporting_manager_for_a_manager_is_still_refused(self):
        response = self.client.put(self.url, {'reporting_manager_id': str(self.other.pk)}, format='json')
        self.assertEqual(response.status_code, 400)
        self.assertIn('organisation chart', response.json()['message'])
        self.subject.refresh_from_db()
        self.assertIsNone(self.subject.reporting_manager)
