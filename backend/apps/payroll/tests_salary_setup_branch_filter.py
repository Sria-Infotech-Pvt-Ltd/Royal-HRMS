"""Salary Setup branch filter: ?branch= narrows the list and the KPI summary to one branch, the summary lists the branches
in the caller's scope for the dropdown, and a branch outside a branch user's scope shows nobody (it never widens access)."""
from __future__ import annotations

from apps.accounts.factories import make_role, make_user
from apps.payroll.tests_salary_setup import SalarySetupBase, _api


class SalarySetupBranchFilterTests(SalarySetupBase):
    def setUp(self):
        super().setUp()
        self.employee(1, ctc=500000, branch='Alpha Office')
        self.employee(2, branch='Alpha Office')            # no salary record: CTC missing
        self.employee(3, ctc=500000, branch='Beta Office')
        self.employee(4, ctc=500000, branch='')            # no branch on the record

    def ids(self, **params):
        resp = self.get('salary-setup-list', **params)
        self.assertEqual(resp.status_code, 200, resp.data)
        return sorted(row['employee_id'] for row in resp.data['data']['results'])

    def test_the_list_shows_only_the_chosen_branch(self):
        self.assertEqual(self.ids(branch='Alpha Office'), ['SS001', 'SS002'])
        self.assertEqual(self.ids(branch='Beta Office'), ['SS003'])
        self.assertEqual(self.ids(), ['SS001', 'SS002', 'SS003', 'SS004'])

    def test_the_branch_filter_combines_with_status_and_search(self):
        self.assertEqual(self.ids(branch='Alpha Office', status='missing'), ['SS002'])
        self.assertEqual(self.ids(branch='Alpha Office', search='Employee 001'), ['SS001'])

    def test_the_summary_counts_the_chosen_branch_and_lists_every_branch_in_scope(self):
        data = self.get('salary-setup-summary', branch='Alpha Office').data['data']
        self.assertEqual((data['total'], data['configured'], data['missing']), (2, 1, 1))
        self.assertEqual(data['branches'], ['Alpha Office', 'Beta Office'])   # blank branch names are not offered
        everyone = self.summary()
        self.assertEqual(everyone['total'], 4)
        self.assertEqual(everyone['branches'], ['Alpha Office', 'Beta Office'])

    def test_a_branch_user_cannot_reach_another_branch_through_the_filter(self):
        viewer = make_user('ss-branch-filter@test.com', role=make_role('ss_branch_filter', permission_codenames=['payroll.view']),
                           branch='Alpha Office')
        self.client = _api(viewer)
        self.assertEqual(self.ids(branch='Beta Office'), [])
        data = self.get('salary-setup-summary', branch='Beta Office').data['data']
        self.assertEqual(data['total'], 0)
        self.assertEqual(data['branches'], ['Alpha Office'])
