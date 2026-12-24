"""Phase 2 remediation ACC-001: a non-admin with no branch must not see every branch's employees and candidates.

Before the fix `_employee_out_of_branch_scope` and `_can_access_candidate` both fell through to "in scope" for a user whose
own profile had no branch, so a branch-less HR account could read and edit any branch (confirmed live in QA).
"""
from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.tests_employee_scope import make_branch
from apps.accounts.views.shared import _employee_out_of_branch_scope
from apps.recruitment.models import Candidate
from apps.recruitment.views.shared import _can_access_candidate

HR_PERMISSIONS = ['employees.view', 'employees.edit', 'leave.approve', 'recruitment.view', 'recruitment.edit',
                  'recruitment.delete', 'attendance.view']


class BranchlessScopeTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cache.clear()
        cls.hyd = make_branch('P2B-HYD', 'P2 Branchless Hyderabad')
        cls.blr = make_branch('P2B-BLR', 'P2 Branchless Bengaluru')
        hr_role = make_role('p2_branchless_hr', permission_codenames=HR_PERMISSIONS)
        admin_role = make_role('p2_branchless_admin', permission_codenames=HR_PERMISSIONS + ['settings.edit'])
        cls.nobranch_hr = make_user('p2b-nobranch@example.com', hr_role, employee_id='P2B1', branch='')
        cls.hyd_hr = make_user('p2b-hyd-hr@example.com', hr_role, employee_id='P2B2', branch=cls.hyd.branch_name)
        cls.admin = make_user('p2b-admin@example.com', admin_role, employee_id='P2B3', branch='')
        cls.blr_employee = make_user('p2b-blr-emp@example.com', employee_id='P2B4', branch=cls.blr.branch_name)
        cls.hyd_employee = make_user('p2b-hyd-emp@example.com', employee_id='P2B5', branch=cls.hyd.branch_name)
        cls.blr_candidate = Candidate.objects.create(
            name='P2 Blr Candidate', email='p2b-cand@example.com', position_applied='Tester', branch=cls.blr)

    def api(self, user):
        client = APIClient()
        client.force_authenticate(user=user)
        return client

    # --- the helpers themselves
    def test_employee_helper_refuses_a_branchless_non_admin(self):
        self.assertTrue(_employee_out_of_branch_scope(self.nobranch_hr, self.blr_employee))
        self.assertTrue(_employee_out_of_branch_scope(self.nobranch_hr, self.hyd_employee))

    def test_employee_helper_keeps_the_own_record_and_the_admin_bypass(self):
        self.assertFalse(_employee_out_of_branch_scope(self.nobranch_hr, self.nobranch_hr))
        self.assertFalse(_employee_out_of_branch_scope(self.admin, self.blr_employee))

    def test_employee_helper_unchanged_for_a_user_with_a_branch(self):
        self.assertFalse(_employee_out_of_branch_scope(self.hyd_hr, self.hyd_employee))
        self.assertTrue(_employee_out_of_branch_scope(self.hyd_hr, self.blr_employee))

    def test_candidate_helper_refuses_a_branchless_non_admin(self):
        self.assertFalse(_can_access_candidate(self.nobranch_hr, self.blr_candidate))
        self.assertTrue(_can_access_candidate(self.admin, self.blr_candidate))
        self.assertFalse(_can_access_candidate(self.hyd_hr, self.blr_candidate))

    # --- through the API
    def test_branchless_hr_cannot_read_or_edit_any_employee(self):
        client = self.api(self.nobranch_hr)
        self.assertIn(client.get(f'/api/employees/{self.blr_employee.employee_id}/').status_code, (403, 404))
        self.assertIn(client.get(f'/api/employees/{self.hyd_employee.employee_id}/').status_code, (403, 404))
        response = client.patch(f'/api/employees/{self.blr_employee.employee_id}/',
                                {'full_name': 'Changed By Branchless'}, format='json')
        self.assertIn(response.status_code, (403, 404))
        self.blr_employee.refresh_from_db()
        self.assertNotEqual(self.blr_employee.full_name, 'Changed By Branchless')

    def test_branchless_hr_cannot_see_any_candidate(self):
        client = self.api(self.nobranch_hr)
        self.assertIn(client.get(f'/api/recruitment/candidates/{self.blr_candidate.pk}/').status_code, (403, 404))
        listing = client.get('/api/recruitment/candidates/')
        self.assertEqual(listing.status_code, 200, listing.data)
        self.assertEqual(listing.data['data']['count'] if 'count' in listing.data['data'] else len(listing.data['data'].get('results', [])), 0)

    def test_branchless_hr_cannot_delete_or_email_a_candidate(self):
        client = self.api(self.nobranch_hr)
        client.delete('/api/recruitment/candidates/', {'ids': [self.blr_candidate.pk]}, format='json')
        self.assertTrue(Candidate.objects.filter(pk=self.blr_candidate.pk).exists())
        response = client.post(f'/api/recruitment/candidates/{self.blr_candidate.pk}/send-email/',
                               {'template_name': 'welcome_employee'}, format='json')
        self.assertEqual(response.status_code, 404)

    def test_branchless_hr_can_still_reach_their_own_record(self):
        response = self.api(self.nobranch_hr).get(f'/api/employees/{self.nobranch_hr.employee_id}/')
        self.assertEqual(response.status_code, 200, response.data)

    def test_branch_hr_still_works_inside_their_branch_only(self):
        client = self.api(self.hyd_hr)
        self.assertEqual(client.get(f'/api/employees/{self.hyd_employee.employee_id}/').status_code, 200)
        self.assertIn(client.get(f'/api/employees/{self.blr_employee.employee_id}/').status_code, (403, 404))

    def test_admin_without_a_branch_keeps_full_access(self):
        client = self.api(self.admin)
        self.assertEqual(client.get(f'/api/employees/{self.blr_employee.employee_id}/').status_code, 200)
        self.assertEqual(client.get(f'/api/recruitment/candidates/{self.blr_candidate.pk}/').status_code, 200)
        listing = client.get('/api/recruitment/candidates/')
        self.assertEqual(listing.status_code, 200)
