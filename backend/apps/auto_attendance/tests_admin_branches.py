"""HR by-branch screen API: the branch list, a branch's employees (including people with no Smart Geo record yet) and the bulk on/off.
Synthetic data only."""
from unittest import mock

from django.test import TestCase
from rest_framework.test import APIClient

from apps.accounts.factories import make_user
from apps.accounts.models import AuditLog, User
from apps.auto_attendance.models import AutoDeviceRegistry, EmployeeAutoEligibility
from apps.auto_attendance.services.eligibility import current_row
from apps.auto_attendance.tests_device_flow import BASE
from apps.auto_attendance.tests_support import CONFIGURED, make_branch, reset_cache
from apps.branch.models import Branch

ADMIN = BASE + 'admin/'


@CONFIGURED
class BranchScreenBase(TestCase):
    def setUp(self):
        reset_cache()
        self.branch = make_branch('KON01')
        self.other = make_branch('MUL01')
        self.boss = make_user('boss-branch@example.com')
        User.objects.filter(pk=self.boss.pk).update(is_superuser=True)
        self.boss.refresh_from_db()
        self.root = APIClient()
        self.root.force_authenticate(self.boss)
        self.staff = [self.person(f'p{index}@example.com', f'Person {index}', self.branch) for index in range(3)]
        self.outsider = self.person('far@example.com', 'Far Away', self.other)

    def person(self, email, name, branch, **extra):
        user = make_user(email, full_name=name, **extra)
        User.objects.filter(pk=user.pk).update(branch_fk=branch)
        user.refresh_from_db()
        return user

    def bulk(self, client, branch, ids, is_enabled=True, reason='Pilot'):
        return client.post(ADMIN + f'branches/{branch.pk}/eligibility/bulk/', {'isEnabled': is_enabled, 'employeeIds': [str(i) for i in ids], 'reason': reason}, format='json')

    def scoped_client(self, branch):
        scoped = make_user('scoped-branch@example.com')
        User.objects.filter(pk=scoped.pk).update(branch_fk=branch)
        scoped.refresh_from_db()
        client = APIClient()
        client.force_authenticate(scoped)
        return client


class BranchListTests(BranchScreenBase):
    def test_lists_branches_with_geofence_and_counts(self):
        Branch.objects.filter(pk=self.other.pk).update(geofencing_enabled=False)
        self.assertEqual(self.bulk(self.root, self.branch, [self.staff[0].pk]).status_code, 200)
        rows = {row['branchId']: row for row in self.root.get(ADMIN + 'branches/').json()['data']['branches']}
        self.assertEqual((rows[self.branch.pk]['employeeCount'], rows[self.branch.pk]['enabledCount'], rows[self.branch.pk]['hasGeofence']), (3, 1, True))
        self.assertEqual((rows[self.other.pk]['employeeCount'], rows[self.other.pk]['hasGeofence']), (1, False))

    def test_an_ordinary_employee_is_refused(self):
        plain = APIClient()
        plain.force_authenticate(self.staff[0])
        self.assertEqual(plain.get(ADMIN + 'branches/').status_code, 403)
        self.assertEqual(plain.get(ADMIN + f'branches/{self.branch.pk}/employees/').status_code, 403)
        self.assertEqual(self.bulk(plain, self.branch, [self.staff[0].pk]).status_code, 403)

    def test_a_branch_limited_manager_sees_only_their_own_branch(self):
        client = self.scoped_client(self.branch)
        with mock.patch('apps.auto_attendance.services.scope._has_perm', side_effect=lambda user, perm: perm == 'auto_attendance.manage'):
            rows = client.get(ADMIN + 'branches/').json()['data']['branches']
            self.assertEqual([row['branchId'] for row in rows], [self.branch.pk])
            self.assertEqual(client.get(ADMIN + f'branches/{self.other.pk}/employees/').status_code, 404)
            self.assertEqual(self.bulk(client, self.other, [self.outsider.pk]).status_code, 404)
        self.assertIsNone(current_row(self.outsider.pk))


class BranchEmployeesTests(BranchScreenBase):
    def test_shows_everyone_in_the_branch_including_people_with_no_smart_geo_record(self):
        self.assertFalse(EmployeeAutoEligibility.objects.exists())
        data = self.root.get(ADMIN + f'branches/{self.branch.pk}/employees/').json()['data']
        self.assertEqual(data['count'], 3)
        row = data['results'][0]
        self.assertEqual((row['isEnabled'], row['mode'], row['deviceState']), (False, None, 'none'))
        self.assertNotIn(str(self.outsider.pk), [item['employeeId'] for item in data['results']])

    def test_state_columns_follow_the_real_records_and_inactive_people_are_left_out(self):
        self.bulk(self.root, self.branch, [self.staff[0].pk])
        AutoDeviceRegistry.objects.update_or_create(employee=self.staff[0], defaults={'state': 'active'})
        User.objects.filter(pk=self.staff[2].pk).update(is_active=False)
        rows = {row['name']: row for row in self.root.get(ADMIN + f'branches/{self.branch.pk}/employees/').json()['data']['results']}
        self.assertEqual(sorted(rows), ['Person 0', 'Person 1'])
        self.assertEqual((rows['Person 0']['isEnabled'], rows['Person 0']['mode'], rows['Person 0']['deviceState']), (True, 'shadow', 'active'))
        self.assertEqual((rows['Person 1']['isEnabled'], rows['Person 1']['deviceState']), (False, 'none'))

    def test_search_by_name_or_employee_code(self):
        User.objects.filter(pk=self.staff[1].pk).update(employee_id='KD0042')
        by_name = self.root.get(ADMIN + f'branches/{self.branch.pk}/employees/?search=person 2').json()['data']
        by_code = self.root.get(ADMIN + f'branches/{self.branch.pk}/employees/?search=kd0042').json()['data']
        self.assertEqual([r['name'] for r in by_name['results']], ['Person 2'])
        self.assertEqual([r['name'] for r in by_code['results']], ['Person 1'])

    def test_the_list_is_paged(self):
        data = self.root.get(ADMIN + f'branches/{self.branch.pk}/employees/?page_size=2').json()['data']
        self.assertEqual((data['count'], len(data['results']), data['total_pages']), (3, 2, 2))

    def test_the_list_does_not_run_a_query_per_person(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        url = ADMIN + f'branches/{self.branch.pk}/employees/?page_size=100'
        with CaptureQueriesContext(connection) as few:
            self.root.get(url)
        for index in range(10):
            self.person(f'more{index}@example.com', f'More {index}', self.branch)
        with CaptureQueriesContext(connection) as many:
            self.root.get(url)
        self.assertEqual(len(few), len(many))


class BulkSwitchTests(BranchScreenBase):
    def test_switches_the_chosen_people_on_each_audited(self):
        response = self.bulk(self.root, self.branch, [self.staff[0].pk, self.staff[1].pk])
        data = response.json()['data']
        self.assertEqual((data['updated'], data['unchanged'], data['failed']), (2, 0, 0))
        for person in self.staff[:2]:
            row = current_row(person.pk)
            self.assertEqual((row.is_enabled, row.monitoring_branch_id, row.mode), (True, self.branch.pk, 'shadow'))
        self.assertIsNone(current_row(self.staff[2].pk))
        self.assertEqual(AuditLog.objects.filter(action='auto_attendance_eligibility_set').count(), 2)
        summary = AuditLog.objects.get(action='auto_attendance_eligibility_bulk')
        self.assertEqual((summary.changes['updated'], summary.changes['requested'], summary.changes['reason']), (2, 2, 'Pilot'))

    def test_doing_it_twice_changes_nothing_the_second_time(self):
        self.bulk(self.root, self.branch, [self.staff[0].pk])
        second = self.bulk(self.root, self.branch, [self.staff[0].pk]).json()['data']
        self.assertEqual((second['updated'], second['unchanged']), (0, 1))
        self.assertEqual(EmployeeAutoEligibility.objects.filter(employee=self.staff[0]).count(), 1)

    def test_someone_from_another_branch_fails_alone_and_the_rest_still_work(self):
        data = self.bulk(self.root, self.branch, [self.staff[0].pk, self.outsider.pk, self.staff[1].pk]).json()['data']
        self.assertEqual((data['updated'], data['failed']), (2, 1))
        failed = [item for item in data['results'] if item['outcome'] == 'failed']
        self.assertEqual((failed[0]['employeeId'], failed[0]['code']), (str(self.outsider.pk), 'NOT_IN_BRANCH'))
        self.assertIsNone(current_row(self.outsider.pk))

    def test_a_branch_without_a_geofence_fails_everyone_with_the_reason(self):
        Branch.objects.filter(pk=self.branch.pk).update(geofencing_enabled=False)
        data = self.bulk(self.root, self.branch, [person.pk for person in self.staff]).json()['data']
        self.assertEqual((data['updated'], data['failed']), (0, 3))
        self.assertEqual({item['code'] for item in data['results']}, {'BRANCH_GEOFENCE_NOT_CONFIGURED'})
        self.assertFalse(EmployeeAutoEligibility.objects.exists())

    def test_switching_off_keeps_the_branch_each_person_is_watched_at(self):
        self.bulk(self.root, self.branch, [self.staff[0].pk])
        off = self.bulk(self.root, self.branch, [self.staff[0].pk], is_enabled=False, reason='Pilot over').json()['data']
        self.assertEqual(off['updated'], 1)
        row = current_row(self.staff[0].pk)
        self.assertEqual((row.is_enabled, row.monitoring_branch_id), (False, self.branch.pk))
        self.assertEqual(EmployeeAutoEligibility.objects.filter(employee=self.staff[0]).count(), 2)  # history kept, never rewritten

    def test_bad_requests_are_refused(self):
        url = ADMIN + f'branches/{self.branch.pk}/eligibility/bulk/'
        good = {'isEnabled': True, 'employeeIds': [str(self.staff[0].pk)], 'reason': 'Pilot'}
        for body in ({**good, 'employeeIds': []}, {**good, 'reason': 'x'}, {**good, 'mode': 'live'}, {**good, 'employeeIds': ['not-an-id']},
                     {**good, 'employeeIds': [str(self.staff[0].pk)] * 201}):
            self.assertEqual(self.root.post(url, body, format='json').status_code, 400, body)
        self.assertFalse(EmployeeAutoEligibility.objects.exists())
        self.assertEqual(self.root.post(ADMIN + 'branches/999999/eligibility/bulk/', good, format='json').status_code, 404)

    def test_the_same_person_listed_twice_is_handled_once(self):
        data = self.bulk(self.root, self.branch, [self.staff[0].pk, self.staff[0].pk]).json()['data']
        self.assertEqual((data['updated'], len(data['results'])), (1, 1))
