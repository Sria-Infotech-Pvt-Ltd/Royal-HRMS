"""Roll-out counts on the Smart Geo screen: switched on, phones registered, code emails sent. Synthetic data only."""
from unittest import mock

from apps.accounts.models import User
from apps.auto_attendance.models import AutoDeviceRegistry
from apps.auto_attendance.tests_admin_branches import ADMIN, BranchScreenBase

SEND = 'apps.auto_attendance.services.enrollment_email.send_template_email'


class EnrollmentSummaryTests(BranchScreenBase):
    def summary(self, branch=None, client=None):
        url = ADMIN + (f'branches/{branch.pk}/summary/' if branch else 'branches/summary/')
        return (client or self.root).get(url)

    def test_counts_start_at_zero_for_a_branch_nobody_is_on_in(self):
        data = self.summary(self.branch).json()['data']
        self.assertEqual((data['people'], data['switchedOn'], data['switchedOff']), (3, 0, 3))
        self.assertEqual(data['phone'], {'registered': 0, 'suspended': 0, 'codeWaiting': 0, 'noPhone': 0})

    def test_emailed_failed_and_no_address_are_counted_separately(self):
        User.objects.filter(pk=self.staff[2].pk).update(email='')
        self.staff[2].refresh_from_db()
        ids = [person.pk for person in self.staff]
        with mock.patch(SEND, side_effect=[None, RuntimeError('down')]):
            self.root.post(ADMIN + f'branches/{self.branch.pk}/eligibility/bulk/',
                           {'isEnabled': True, 'employeeIds': [str(i) for i in ids], 'reason': 'Pilot', 'sendCodes': True}, format='json')
        data = self.summary(self.branch).json()['data']
        self.assertEqual(data['switchedOn'], 3)
        self.assertEqual(data['codeEmail'], {'emailed': 1, 'failed': 1, 'noAddress': 1, 'notEmailed': 0})
        self.assertEqual(data['phone']['codeWaiting'], 3)   # a code is made before the email goes, so it waits even if the email failed
        self.assertEqual(data['phone']['noPhone'], 0)

    def test_people_switched_on_without_an_email_are_listed_as_not_emailed(self):
        self.bulk(self.root, self.branch, [self.staff[0].pk])
        data = self.summary(self.branch).json()['data']
        self.assertEqual((data['switchedOn'], data['codeEmail']['notEmailed']), (1, 1))

    def test_a_registered_phone_is_counted_and_needs_no_email(self):
        self.bulk(self.root, self.branch, [self.staff[0].pk])
        AutoDeviceRegistry.objects.update_or_create(employee=self.staff[0], defaults={'state': AutoDeviceRegistry.STATE_ACTIVE})
        data = self.summary(self.branch).json()['data']
        self.assertEqual(data['phone']['registered'], 1)
        self.assertEqual(sum(data['codeEmail'].values()), 0)

    def test_the_company_total_covers_every_branch(self):
        self.bulk(self.root, self.branch, [self.staff[0].pk])
        data = self.summary().json()['data']
        self.assertEqual(data['people'], 4)
        self.assertEqual(data['switchedOn'], 1)

    def test_a_scoped_manager_cannot_read_another_branch(self):
        client = self.scoped_client(self.branch)
        with mock.patch('apps.auto_attendance.services.scope._has_perm', side_effect=lambda user, perm: perm == 'auto_attendance.manage'):
            self.assertEqual(self.summary(self.other, client).status_code, 404)

    def test_employee_rows_show_each_persons_email_state(self):
        with mock.patch(SEND):
            self.root.post(ADMIN + f'branches/{self.branch.pk}/eligibility/bulk/',
                           {'isEnabled': True, 'employeeIds': [str(self.staff[0].pk)], 'reason': 'Pilot', 'sendCodes': True}, format='json')
        rows = self.root.get(ADMIN + f'branches/{self.branch.pk}/employees/').json()['data']['results']
        by_id = {row['employeeId']: row for row in rows}
        self.assertEqual(by_id[str(self.staff[0].pk)]['codeEmail']['status'], 'sent')
        self.assertTrue(by_id[str(self.staff[0].pk)]['codePending'])
        self.assertEqual(by_id[str(self.staff[1].pk)]['codeEmail']['status'], 'not_emailed')

    def test_the_company_summary_lists_every_branch_with_its_own_counts(self):
        self.bulk(self.root, self.branch, [self.staff[0].pk])
        by_branch = {item['branchId']: item for item in self.summary().json()['data']['byBranch']}
        self.assertEqual(by_branch[self.branch.pk]['switchedOn'], 1)
        self.assertEqual(by_branch[self.branch.pk]['people'], 3)
        self.assertEqual(by_branch[self.other.pk]['switchedOn'], 0)
        self.assertIn('hasGeofence', by_branch[self.branch.pk])

    def test_the_employee_list_can_be_filtered_by_roll_out_status(self):
        with mock.patch(SEND, side_effect=RuntimeError('down')):
            self.root.post(ADMIN + f'branches/{self.branch.pk}/eligibility/bulk/',
                           {'isEnabled': True, 'employeeIds': [str(self.staff[0].pk)], 'reason': 'Pilot', 'sendCodes': True}, format='json')

        def names(status):
            rows = self.root.get(ADMIN + f'branches/{self.branch.pk}/employees/?status={status}').json()['data']['results']
            return {row['employeeId'] for row in rows}

        first, others = str(self.staff[0].pk), {str(person.pk) for person in self.staff[1:]}
        self.assertEqual(names('on'), {first})
        self.assertEqual(names('off'), others)
        self.assertEqual(names('needs_phone'), {first})
        self.assertEqual(names('email_problem'), {first})
        self.assertEqual(names('registered'), set())
        self.assertEqual(len(names('')), 3)
        self.assertEqual(len(names('nonsense')), 3)

    def test_the_all_branches_list_covers_every_branch_and_names_each_persons_branch(self):
        rows = self.root.get(ADMIN + 'branches/all/employees/').json()['data']['results']
        self.assertEqual(len(rows), 4)
        by_id = {row['employeeId']: row for row in rows}
        self.assertEqual(by_id[str(self.outsider.pk)]['branchId'], self.other.pk)
        self.assertEqual(by_id[str(self.staff[0].pk)]['branchId'], self.branch.pk)

    def test_the_all_branches_list_respects_a_scoped_managers_branch(self):
        client = self.scoped_client(self.branch)
        with mock.patch('apps.auto_attendance.services.scope._has_perm', side_effect=lambda user, perm: perm == 'auto_attendance.manage'):
            rows = client.get(ADMIN + 'branches/all/employees/').json()['data']['results']
        self.assertNotIn(str(self.outsider.pk), {row['employeeId'] for row in rows})
