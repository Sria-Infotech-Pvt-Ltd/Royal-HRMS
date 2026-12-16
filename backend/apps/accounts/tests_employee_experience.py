"""Multiple previous-experience records (EmployeeExperience).

Covers validation, the onboarding / My Profile / HR APIs (permissions,
branch scope, onboarding lock, audit), the mirror into EmployeeProfile's
single fields (so onboarding required/fresher rules are unchanged), the sync
from those fields written by older paths, and the two data migrations
(0107 backfill, 0108 employees.view_all).
"""
from __future__ import annotations

from datetime import date, timedelta
from importlib import import_module

from django.apps import apps as django_apps
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts import experience
from apps.accounts.factories import make_role, make_user
from apps.accounts.models import (
    AuditLog, EmployeeExperience, EmployeeProfile, Permission, Role, RolePermission, User,
)
from apps.accounts.tests import _login
from apps.accounts.tests_onboarding_requirements import Base, _field_config

REC_A = {'employer': 'Acme Ltd', 'designation': 'Analyst', 'from_date': '2018-01-01',
         'to_date': '2020-06-30', 'leaving_reason': 'Growth'}
REC_B = {'employer': 'Beta Corp', 'designation': 'Lead', 'from_date': '2020-07-01',
         'to_date': None, 'leaving_reason': ''}
KW = {'onboarding_status': 'complete'}


class ValidationTests(TestCase):
    def test_valid_records(self):
        clean, errors = experience.validate([REC_A, {'employer': '  X  '}])
        self.assertEqual(errors, [])
        self.assertEqual(clean[0]['from_date'], date(2018, 1, 1))
        self.assertEqual(clean[1], {'employer': 'X', 'designation': '', 'from_date': None,
                                    'to_date': None, 'leaving_reason': ''})

    def test_invalid_records(self):
        future = (date.today() + timedelta(days=2)).isoformat()
        cases = [
            ([{'designation': 'Dev'}], 'Employer is required'),
            ([{'employer': 'A', 'from_date': '2020-13-01'}], 'valid date'),
            ([{'employer': 'A', 'to_date': future}], 'cannot be in the future'),
            ([{'employer': 'A', 'from_date': '2021-01-01', 'to_date': '2020-01-01'}], 'on or before'),
            ([{'employer': 'A', 'salary': 1}], 'unknown fields'),
            ([{'employer': 'A' * 201}], 'at most 200'),
            ([{'employer': 1}], 'must be text'),
            ('nope', 'must be a list'),
            ([{'employer': 'A'}] * 21, 'at most 20'),
        ]
        for records, expected in cases:
            _, errors = experience.validate(records)
            self.assertTrue(any(expected in e for e in errors), (records if records == 'nope' else expected, errors))


class OnboardingExperienceTests(Base):
    url = reverse('onboarding-experiences')

    def put(self, records):
        return self.client.put(self.url, {'experiences': records}, format='json')

    def test_save_multiple_and_mirror_first_into_profile(self):
        resp = self.put([REC_A, REC_B])
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual([r['employer'] for r in resp.data['data']['experiences']], ['Acme Ltd', 'Beta Corp'])
        self.profile.refresh_from_db()
        self.assertEqual((self.profile.previous_employer, self.profile.previous_designation,
                          self.profile.leaving_reason), ('Acme Ltd', 'Analyst', 'Growth'))
        self.assertEqual(len(self.client.get(self.url).data['data']['experiences']), 2)

    def test_required_previous_employer_is_satisfied_by_a_record(self):
        _field_config('previous_employer', required=True)
        self.attach_required_documents()
        self.put([])                                               # no experience at all
        blocked = self.submit()
        self.assertNotEqual(blocked.status_code, 200)
        self.assertIn('Previous Employer', str(blocked.data))
        self.put([REC_A])
        resp = self.submit()
        self.assertEqual(resp.status_code, 200, resp.data)

    def test_reorder_and_remove(self):
        self.put([REC_A, REC_B])
        self.put([REC_B])
        self.assertEqual(list(EmployeeExperience.objects.filter(user=self.user).values_list('employer', flat=True)),
                         ['Beta Corp'])
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.previous_employer, 'Beta Corp')
        self.put([])
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.previous_employer, '')

    def test_invalid_body_is_rejected_and_nothing_changes(self):
        self.put([REC_A])
        for body in ({'experiences': [{'designation': 'x'}]}, {'records': []}, {'experiences': [REC_A], 'x': 1}):
            resp = self.client.put(self.url, body, format='json')
            self.assertEqual(resp.status_code, 422, body)
        self.assertEqual(EmployeeExperience.objects.filter(user=self.user).count(), 1)

    def test_locked_after_submission_and_completion(self):
        self.put([REC_A])
        self.attach_required_documents()
        self.assertEqual(self.submit().status_code, 200)
        self.assertEqual(self.put([REC_B]).status_code, 403)
        User.objects.filter(pk=self.user.pk).update(onboarding_status=User.ONBOARDING_COMPLETE)
        self.assertEqual(self.put([REC_B]).status_code, 403)
        self.assertEqual(EmployeeExperience.objects.get(user=self.user).employer, 'Acme Ltd')


class EmployeeExperienceApiTests(TestCase):
    def setUp(self):
        cache.clear()
        hr = make_role('xp_hr', permission_codenames=['employees.view', 'employees.edit'])
        viewer = make_role('xp_viewer', permission_codenames=['employees.view'])
        plain = make_role('xp_plain', permission_codenames=['attendance.view'])
        self.hr = make_user('xp.hr@test.com', role=hr, branch='Alpha', employee_id='XH1', **KW)
        self.viewer = make_user('xp.viewer@test.com', role=viewer, branch='Alpha', employee_id='XV1', **KW)
        self.emp = make_user('xp.emp@test.com', role=plain, branch='Alpha', employee_id='XE1', **KW)
        self.other = make_user('xp.other@test.com', role=plain, branch='Beta', employee_id='XO1', **KW)
        experience.replace_records(self.emp, experience.validate([REC_A])[0])

    def client_for(self, user):
        c = APIClient()
        _login(c, user.email)
        return c

    def url(self, emp_id):
        return reverse('employee-experiences', args=[emp_id])

    def test_hr_reads_and_replaces_with_audit(self):
        c = self.client_for(self.hr)
        self.assertEqual(c.get(self.url('XE1')).data['data']['experiences'][0]['employer'], 'Acme Ltd')
        resp = c.put(self.url('XE1'), {'experiences': [REC_B, REC_A]}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual([r['employer'] for r in resp.data['data']['experiences']], ['Beta Corp', 'Acme Ltd'])
        log = AuditLog.objects.get(action='employee_experience_updated')
        self.assertEqual(log.changes, {'records_before': 1, 'records_after': 2})
        self.assertNotIn('Acme', str(log.changes))

    def test_view_only_can_read_not_write(self):
        c = self.client_for(self.viewer)
        self.assertEqual(c.get(self.url('XE1')).status_code, 200)
        self.assertEqual(c.put(self.url('XE1'), {'experiences': []}, format='json').status_code, 403)

    def test_employee_without_permissions_is_refused_but_sees_own(self):
        c = self.client_for(self.emp)
        self.assertEqual(c.get(self.url('XE1')).status_code, 403)
        self.assertEqual(c.put(self.url('XE1'), {'experiences': []}, format='json').status_code, 403)
        mine = c.get(reverse('my-experiences'))
        self.assertEqual(mine.data['data']['experiences'][0]['employer'], 'Acme Ltd')

    def test_other_branch_is_not_found(self):
        c = self.client_for(self.hr)
        self.assertEqual(c.get(self.url('XO1')).status_code, 404)
        self.assertEqual(c.put(self.url('XO1'), {'experiences': [REC_A]}, format='json').status_code, 404)
        self.assertFalse(EmployeeExperience.objects.filter(user=self.other).exists())


class ProfileSyncTests(TestCase):
    """Older paths that write the single profile fields keep record 1 in step."""

    def setUp(self):
        self.user = make_user('sync@test.com', role=None, employee_id='SY1', **KW)
        self.profile = EmployeeProfile.objects.create(user=self.user)

    def records(self):
        return list(EmployeeExperience.objects.filter(user=self.user).values_list('employer', 'designation'))

    def test_profile_write_creates_then_updates_first_record(self):
        self.profile.previous_employer, self.profile.previous_designation = 'Old Co', 'Clerk'
        self.profile.save()
        self.assertEqual(self.records(), [('Old Co', 'Clerk')])
        self.profile.previous_designation = 'Senior Clerk'
        self.profile.save()
        self.assertEqual(self.records(), [('Old Co', 'Senior Clerk')])

    def test_profile_write_touches_only_the_first_of_several(self):
        experience.replace_records(self.user, experience.validate([REC_A, REC_B])[0])
        self.profile.refresh_from_db()
        self.profile.previous_designation = 'Principal'
        self.profile.save()
        self.assertEqual(self.records(), [('Acme Ltd', 'Principal'), ('Beta Corp', 'Lead')])

    def test_clearing_profile_fields_never_wipes_a_multi_record_history(self):
        experience.replace_records(self.user, experience.validate([REC_A, REC_B])[0])
        self.profile.refresh_from_db()
        self.profile.previous_employer = self.profile.previous_designation = self.profile.leaving_reason = ''
        self.profile.save()
        self.assertEqual(len(self.records()), 2)

    def test_clearing_a_single_record_through_the_profile_removes_it(self):
        self.profile.previous_employer = 'Old Co'
        self.profile.save()
        self.profile.previous_employer = ''
        self.profile.save()
        self.assertEqual(self.records(), [])

    def test_unrelated_profile_saves_change_nothing(self):
        experience.replace_records(self.user, experience.validate([REC_A, REC_B])[0])
        self.profile.refresh_from_db()
        self.profile.blood_group = 'O+'
        self.profile.save()
        self.assertEqual(self.records(), [('Acme Ltd', 'Analyst'), ('Beta Corp', 'Lead')])


class MigrationTests(TestCase):
    def test_backfill_copies_existing_single_fields_once(self):
        backfill = import_module('apps.accounts.migrations.0107_backfill_employee_experience').backfill
        with_exp = make_user('bf1@test.com', role=None, employee_id='BF1', **KW)
        without = make_user('bf2@test.com', role=None, employee_id='BF2', **KW)
        EmployeeProfile.objects.create(user=with_exp, previous_employer='Legacy Co',
                                       previous_designation='Dev', leaving_reason='Relocated')
        EmployeeProfile.objects.create(user=without)
        EmployeeExperience.objects.all().delete()            # as before the migration ran
        backfill(django_apps, None)
        backfill(django_apps, None)                          # re-run is a no-op
        rows = list(EmployeeExperience.objects.values_list('user_id', 'employer', 'designation', 'leaving_reason'))
        self.assertEqual(rows, [(with_exp.id, 'Legacy Co', 'Dev', 'Relocated')])
        profile = EmployeeProfile.objects.get(user=with_exp)
        self.assertEqual(profile.previous_employer, 'Legacy Co')            # profile data untouched
        self.assertFalse(EmployeeExperience.objects.filter(user=without).exists())

    def test_view_all_is_granted_only_where_it_preserves_existing_access(self):
        """0108 grants nothing new and takes nothing away: only roles that have
        a branchless user with today's implicit company-wide employee access
        get employees.view_all — never by role name alone."""
        seed = import_module('apps.accounts.migrations.0108_seed_employees_view_all_permission').seed_forward
        kept = make_role('xp_branchless_hr', permission_codenames=['employees.view'])
        exporter = make_role('xp_branchless_exporter', permission_codenames=['employees.export'])
        branch_only = make_role('xp_branch_hr', permission_codenames=['employees.view'])
        named_hr = Role.objects.get_or_create(name='hr', defaults={'display_name': 'HR'})[0]
        team = make_role('xp_team_lead', permission_codenames=['employees.view'], can_manage_team=True)
        branch_admin = make_role('xp_branch_admin', permission_codenames=['employees.view'])
        branch_admin.can_manage_branch = True
        branch_admin.save()
        company = make_role('xp_company_admin', permission_codenames=['employees.view', 'settings.edit'])
        no_data = make_role('xp_no_employee_data')
        for i, role in enumerate((kept, exporter, team, branch_admin, company, no_data)):
            make_user(f'vb{i}@test.com', role=role, employee_id=f'VB{i}', branch='', **KW)
        make_user('vb.branch@test.com', role=branch_only, employee_id='VBB', branch='Alpha', **KW)
        make_user('vb.hr@test.com', role=named_hr, employee_id='VBH', branch='Alpha', **KW)

        seed(django_apps, None)
        seed(django_apps, None)                              # idempotent
        perm = Permission.objects.get(codename='employees.view_all')
        self.assertEqual((perm.module, perm.action), ('employees', 'view_all'))
        granted = set(RolePermission.objects.filter(permission=perm).values_list('role__name', flat=True))
        self.assertEqual(granted & {kept.name, exporter.name}, {kept.name, exporter.name})
        for role in (branch_only, named_hr, team, branch_admin, company, no_data):
            self.assertNotIn(role.name, granted, role.name)
        self.assertEqual(RolePermission.objects.filter(permission=perm, role=kept).count(), 1)
