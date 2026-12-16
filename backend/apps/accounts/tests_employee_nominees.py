"""Nominee details (EmployeeNominee).

Covers validation, the onboarding / My Profile / HR APIs (draft vs final saves,
onboarding lock, required-by-settings, permissions, branch scope, audit without
personal values), preservation through send-back / resubmission / approval with
the HR review payload, and the 0110 settings seed.
"""
from __future__ import annotations

from datetime import date, timedelta
from importlib import import_module
from types import SimpleNamespace

from django.apps import apps as django_apps
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts import nominees
from apps.accounts.factories import make_role, make_user
from apps.accounts.models import AuditLog, EmployeeNominee, OnboardingFieldConfig, User
from apps.accounts.tests import _login
from apps.accounts.tests_onboarding_requirements import Base

SPOUSE = {'full_name': 'Asha Rao', 'relationship': 'spouse', 'date_of_birth': '1990-04-02',
          'gender': 'female', 'phone': '+91 98765 43210', 'address': '12 MG Road',
          'nomination_type': 'pf', 'percentage': '60.5'}
CHILD = {'full_name': 'Ravi Rao', 'relationship': 'son', 'date_of_birth': '2015-01-01',
         'nomination_type': 'gratuity', 'guardian_name': 'Asha Rao'}
KW = {'onboarding_status': 'complete'}


def _setting(*, visible=True, required=False):
    OnboardingFieldConfig.objects.update_or_create(
        field_key=nominees.SETTING_KEY,
        defaults={'step': 3, 'label': 'Nominee Details', 'visible': visible, 'required': required,
                  'is_custom': False, 'field_type': 'text'},
    )
    cache.clear()


class ValidationTests(TestCase):
    def test_only_name_is_required_and_values_are_normalised(self):
        clean, errors = nominees.validate([SPOUSE, {'full_name': '  Only Name  '},
                                           {'full_name': 'X', 'nomination_type': 'pf',
                                            'nomination_type_other': 'ignored'}])
        self.assertEqual(errors, [])
        self.assertEqual(str(clean[0]['percentage']), '60.50')
        self.assertEqual(clean[0]['date_of_birth'], date(1990, 4, 2))
        self.assertEqual(clean[1]['full_name'], 'Only Name')
        self.assertEqual(clean[1]['percentage'], None)
        self.assertEqual(clean[2]['nomination_type_other'], '')     # only kept for type "other"

    def test_same_person_for_different_types_is_allowed(self):
        _, errors = nominees.validate([SPOUSE, {**SPOUSE, 'nomination_type': 'insurance'}])
        self.assertEqual(errors, [])

    def test_invalid_records(self):
        future = (date.today() + timedelta(days=2)).isoformat()
        cases = [
            ([{'relationship': 'spouse'}], 'Full name is required'),
            ([{'full_name': 'A', 'relationship': 'cousin'}], 'Relationship is not a valid option'),
            ([{'full_name': 'A', 'gender': 'x'}], 'Gender is not a valid option'),
            ([{'full_name': 'A', 'nomination_type': 'esop'}], 'Nomination type is not a valid option'),
            ([{'full_name': 'A', 'date_of_birth': '2020-13-01'}], 'valid date'),
            ([{'full_name': 'A', 'date_of_birth': future}], 'cannot be in the future'),
            ([{'full_name': 'A', 'phone': 'call me'}], 'valid contact number'),
            ([{'full_name': 'A', 'guardian_phone': '12'}], 'valid guardian contact number'),
            ([{'full_name': 'A', 'percentage': '0'}], 'greater than 0 and at most 100'),
            ([{'full_name': 'A', 'percentage': '100.01'}], 'greater than 0 and at most 100'),
            ([{'full_name': 'A', 'percentage': '33.333'}], 'at most 2 decimal places'),
            ([{'full_name': 'A', 'percentage': 'half'}], 'must be a number'),
            ([{'full_name': 'A', 'salary': 1}], 'unknown fields'),
            ([{'full_name': 'A' * 151}], 'at most 150'),
            ([SPOUSE, {**SPOUSE, 'full_name': 'ASHA RAO'}], 'already added for this nomination type'),
            ('nope', 'must be a list'),
            ([{'full_name': f'N{i}'} for i in range(11)], 'at most 10'),
        ]
        for records, expected in cases:
            _, errors = nominees.validate(records)
            self.assertTrue(any(expected in e for e in errors), (expected, errors))

    def test_no_total_percentage_rule(self):
        _, errors = nominees.validate([{**SPOUSE, 'percentage': '80'}, {**CHILD, 'percentage': '80'}])
        self.assertEqual(errors, [])

    def test_draft_allows_a_missing_name_only(self):
        _, errors = nominees.validate([{'relationship': 'father'}], draft=True)
        self.assertEqual(errors, [])
        _, errors = nominees.validate([{'percentage': '200'}], draft=True)
        self.assertTrue(errors)

    def test_minor(self):
        today = date(2026, 12, 16)
        self.assertTrue(nominees.is_minor(date(2008, 12, 17), today))
        self.assertFalse(nominees.is_minor(date(2008, 12, 16), today))
        self.assertFalse(nominees.is_minor(None, today))


class OnboardingNomineeTests(Base):
    url = reverse('onboarding-nominees')

    def put(self, records, **extra):
        return self.client.put(self.url, {'nominees': records, **extra}, format='json')

    def test_save_list_and_read_back(self):
        resp = self.put([SPOUSE, CHILD])
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual([r['full_name'] for r in resp.data['data']['nominees']], ['Asha Rao', 'Ravi Rao'])
        self.assertEqual(resp.data['data']['nominees'][0]['percentage'], '60.50')
        self.assertEqual(len(self.client.get(self.url).data['data']['nominees']), 2)

    def test_draft_keeps_unnamed_nominee_but_final_save_and_submit_refuse(self):
        self.assertEqual(self.put([{'relationship': 'father'}]).status_code, 422)        # Save & Next
        self.assertEqual(self.put([{'relationship': 'father'}], draft=True).status_code, 200)
        self.attach_required_documents()
        blocked = self.submit()
        self.assertNotEqual(blocked.status_code, 200)
        self.assertIn('full name of every nominee', str(blocked.data))
        self.assertEqual(self.put([{'relationship': 'father', 'full_name': 'Dad'}]).status_code, 200)
        self.assertEqual(self.submit().status_code, 200)

    def test_optional_by_default_submit_without_nominees(self):
        _setting(visible=True, required=False)
        self.attach_required_documents()
        self.assertEqual(self.submit().status_code, 200)

    def test_required_setting_blocks_step_and_submit_until_one_is_added(self):
        _setting(required=True)
        self.attach_required_documents()
        blocked = self.submit()
        self.assertNotEqual(blocked.status_code, 200)
        self.assertIn('Nominee Details', str(blocked.data))           # the settings row's label
        self.assertNotIn(3, self.state()['completed_steps'])          # step saves are partial; not complete
        self.put([SPOUSE])
        self.assertIn(3, self.state()['completed_steps'])
        self.assertEqual(self.submit().status_code, 200)

    def test_hidden_required_setting_does_not_block(self):
        _setting(visible=False, required=True)
        self.attach_required_documents()
        self.assertEqual(self.submit().status_code, 200)

    def test_setting_row_is_not_a_profile_field(self):
        """The step PATCH ignores the key and the step reset doesn't touch it."""
        _setting()
        self.put([SPOUSE])
        resp = self.client.patch(reverse('onboarding-step', args=[3]), {'nominee_details': 'x'}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(EmployeeNominee.objects.filter(user=self.user).count(), 1)

    def test_locked_after_submission_and_completion(self):
        self.put([SPOUSE])
        self.attach_required_documents()
        self.assertEqual(self.submit().status_code, 200)
        self.assertEqual(self.put([CHILD]).status_code, 403)
        User.objects.filter(pk=self.user.pk).update(onboarding_status=User.ONBOARDING_COMPLETE)
        self.assertEqual(self.put([CHILD]).status_code, 403)
        self.assertEqual(EmployeeNominee.objects.get(user=self.user).full_name, 'Asha Rao')

    def test_invalid_body_is_rejected_and_nothing_changes(self):
        self.put([SPOUSE])
        for body in ({'nominees': [{'full_name': 'A', 'percentage': '0'}]}, {'records': []},
                     {'nominees': [SPOUSE], 'x': 1}):
            self.assertEqual(self.client.put(self.url, body, format='json').status_code, 422, body)
        self.assertEqual(EmployeeNominee.objects.filter(user=self.user).count(), 1)

    def test_kept_through_send_back_resubmission_and_approval(self):
        self.put([SPOUSE, CHILD])
        self.attach_required_documents()
        self.assertEqual(self.submit().status_code, 200)
        hr = APIClient()
        make_user('nom.hr@test.com', role=make_role('nom_hr', permission_codenames=['onboarding.approve']))
        _login(hr, 'nom.hr@test.com')
        url = reverse('onboarding-approve', args=[self.user.pk])
        self.assertEqual(hr.post(url, {'decision': 'reject', 'remarks': 'Fix it.'}, format='json').status_code, 200)
        self.assertEqual(len(self.client.get(self.url).data['data']['nominees']), 2)
        self.assertEqual(self.put([CHILD]).status_code, 200)            # correction after send-back
        self.assertEqual(self.submit().status_code, 200)
        review = hr.get(reverse('onboarding-approvals')).data['data']
        rows = review['results'] if isinstance(review, dict) and 'results' in review else review
        mine = next(r for r in rows if str(r['id']) == str(self.user.pk))
        self.assertEqual([n['full_name'] for n in mine['nominees']], ['Ravi Rao'])   # HR review drawer
        resp = hr.post(url, {'decision': 'approve', 'designation': 'Engineer', 'department': 'Ops'}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(list(EmployeeNominee.objects.filter(user=self.user).values_list('full_name', flat=True)),
                         ['Ravi Rao'])


class EmployeeNomineeApiTests(TestCase):
    def setUp(self):
        cache.clear()
        hr = make_role('nm_hr', permission_codenames=['employees.view', 'employees.edit'])
        viewer = make_role('nm_viewer', permission_codenames=['employees.view'])
        plain = make_role('nm_plain', permission_codenames=['attendance.view'])
        self.hr = make_user('nm.hr@test.com', role=hr, branch='Alpha', employee_id='NH1', **KW)
        self.viewer = make_user('nm.viewer@test.com', role=viewer, branch='Alpha', employee_id='NV1', **KW)
        self.emp = make_user('nm.emp@test.com', role=plain, branch='Alpha', employee_id='NE1', **KW)
        self.other = make_user('nm.other@test.com', role=plain, branch='Beta', employee_id='NO1', **KW)

    def client_for(self, user):
        c = APIClient()
        _login(c, user.email)
        return c

    def url(self, emp_id):
        return reverse('employee-nominees', args=[emp_id])

    def test_hr_adds_edits_removes_for_existing_employee_with_audit_without_values(self):
        c = self.client_for(self.hr)
        self.assertEqual(c.get(self.url('NE1')).data['data']['nominees'], [])
        added = c.put(self.url('NE1'), {'nominees': [SPOUSE]}, format='json')
        self.assertEqual(added.status_code, 200, added.data)
        kept = {**added.data['data']['nominees'][0], 'phone': '+91 90000 00000'}
        resp = c.put(self.url('NE1'), {'nominees': [kept, CHILD]}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        log = AuditLog.objects.filter(action='employee_nominees_updated').latest('id')
        self.assertEqual(log.changes, {'nominees_before': 1, 'nominees_after': 2, 'added': 1, 'removed': 0,
                                       'changed_fields': ['phone']})
        for secret in ('Asha', 'Ravi', '98765', '90000', 'MG Road', '1990'):
            self.assertNotIn(secret, str(log.changes))
        self.assertEqual(c.put(self.url('NE1'), {'nominees': []}, format='json').status_code, 200)
        self.assertFalse(EmployeeNominee.objects.filter(user=self.emp).exists())

    def test_hr_save_requires_names(self):
        c = self.client_for(self.hr)
        resp = c.put(self.url('NE1'), {'nominees': [{'relationship': 'father'}], 'draft': True}, format='json')
        self.assertEqual(resp.status_code, 422)                           # no drafts for HR

    def test_view_only_can_read_not_write(self):
        c = self.client_for(self.viewer)
        self.assertEqual(c.get(self.url('NE1')).status_code, 200)
        self.assertEqual(c.put(self.url('NE1'), {'nominees': []}, format='json').status_code, 403)

    def test_employee_is_refused_but_sees_own_read_only(self):
        nominees.replace_records(self.emp, nominees.validate([SPOUSE])[0])
        c = self.client_for(self.emp)
        self.assertEqual(c.get(self.url('NE1')).status_code, 403)
        self.assertEqual(c.put(self.url('NE1'), {'nominees': []}, format='json').status_code, 403)
        self.assertEqual(c.get(reverse('my-nominees')).data['data']['nominees'][0]['full_name'], 'Asha Rao')
        self.assertEqual(c.put(reverse('my-nominees'), {'nominees': []}, format='json').status_code, 405)

    def test_other_branch_is_not_found(self):
        c = self.client_for(self.hr)
        self.assertEqual(c.get(self.url('NO1')).status_code, 404)
        self.assertEqual(c.put(self.url('NO1'), {'nominees': [SPOUSE]}, format='json').status_code, 404)
        self.assertFalse(EmployeeNominee.objects.filter(user=self.other).exists())


class MigrationTests(TestCase):
    def test_seed_adds_a_visible_optional_row_once_and_keeps_existing_settings(self):
        mod = import_module('apps.accounts.migrations.0110_employee_nominees')
        OnboardingFieldConfig.objects.filter(field_key=nominees.SETTING_KEY).delete()
        editor = SimpleNamespace(connection=SimpleNamespace(schema_name='tenant_test'))
        mod.seed_nominee_setting(django_apps, editor)
        row = OnboardingFieldConfig.objects.get(field_key=nominees.SETTING_KEY)
        self.assertEqual((row.step, row.visible, row.required, row.is_custom), (3, True, False, False))
        OnboardingFieldConfig.objects.filter(pk=row.pk).update(required=True, visible=False)
        mod.seed_nominee_setting(django_apps, editor)                    # re-run keeps the company's choice
        row.refresh_from_db()
        self.assertEqual((row.visible, row.required), (False, True))
        self.assertEqual(OnboardingFieldConfig.objects.filter(field_key=nominees.SETTING_KEY).count(), 1)
