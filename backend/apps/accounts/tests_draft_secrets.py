"""Identity and account numbers in unfinished forms: stored encrypted, shown hidden, and a hidden form never becomes the number."""
from __future__ import annotations

import datetime
from importlib import import_module

from django.apps import apps as project_apps
from django.core.cache import cache
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import EmployeeEditDraft, EmployeeProfile, HireAction, OrgUnit, Position
from apps.accounts.services_draft_secrets import drop_hidden_numbers, open_draft, seal_draft, shown_draft
from core.masking import is_masked, mask_aadhaar, mask_last_four

PAN, AADHAAR = 'ABCDE1234F', '123456789012'


class MaskingTests(SimpleTestCase):
    def test_only_the_last_four_characters_stay_readable(self):
        self.assertEqual((mask_last_four(PAN), mask_aadhaar(AADHAAR)), ('••••234F', 'XXXX XXXX 9012'))
        self.assertEqual((mask_last_four('1234'), mask_last_four(''), mask_aadhaar('')), ('••••', '', ''))
        self.assertEqual([is_masked(text) for text in ('••••234F', '****9012', 'XXXX XXXX 9012', PAN, '', None)], [True, True, True, False, False, False])

    def test_a_draft_is_sealed_opened_and_shown_hidden(self):
        sealed = seal_draft({'pan_number': PAN, 'first_name': 'Asha', 'uan_number': ''})
        self.assertNotIn(PAN, str(sealed))
        self.assertEqual(open_draft(sealed), {'pan_number': PAN, 'first_name': 'Asha', 'uan_number': ''})
        self.assertEqual(open_draft({'pan_number': PAN}), {'pan_number': PAN})   # from before the encryption
        shown = shown_draft(seal_draft({'pan_number': PAN, 'aadhaar_number': '1234'}))
        self.assertEqual((shown['pan_number'], shown['aadhaar_number']), ('••••234F', ''))   # an unfinished number is not shown

    def test_a_hidden_number_sent_back_means_unchanged_and_any_other_hidden_text_is_refused(self):
        stored = seal_draft({'pan_number': PAN})
        self.assertEqual(drop_hidden_numbers({'pan_number': '••••234F', 'first_name': 'Asha'}, stored), ({'first_name': 'Asha'}, {}))
        kept, refused = drop_hidden_numbers({'pan_number': '••••999K'}, stored)
        self.assertEqual((kept, list(refused)), ({}, ['pan_number']))


class EditFormTests(TestCase):
    def setUp(self):
        cache.clear()
        keys = ['employees.view', 'employees.edit']
        self.hr = make_user('ds.hr@example.com', employee_id='DS001', branch='North Branch', role=make_role('ds_hr', permission_codenames=keys))
        self.far_hr = make_user('ds.far@example.com', employee_id='DS002', branch='South Branch', role=make_role('ds_far', permission_codenames=keys))
        self.employee = make_user('ds.emp@example.com', employee_id='DS003', branch='North Branch')
        EmployeeProfile.objects.update_or_create(user=self.employee, defaults={'pan_number': PAN, 'aadhaar_number': AADHAAR, 'pf_covered': True})
        self.draft_url = reverse('employee-edit-draft', args=['DS003'])

    def client_of(self, user) -> APIClient:
        client = APIClient()
        client.force_authenticate(user=user)
        return client

    def put(self, body):
        return self.client_of(self.hr).put(reverse('employee-detail', args=['DS003']), body, format='json')

    def profile(self) -> EmployeeProfile:
        return EmployeeProfile.objects.get(user=self.employee)

    def test_the_hidden_form_never_overwrites_the_number_in_the_record(self):
        for body in ({'pan_number': '••••234F'}, {'aadhaar_number': 'XXXX XXXX 9012'}, {'pan_number': 'ABCDE****F'}):
            self.put(body)
            self.assertEqual((self.profile().pan_number, self.profile().aadhaar_number), (PAN, AADHAAR), body)

    def test_the_record_is_sent_with_hidden_numbers_only(self):
        for user in (self.hr, self.employee):
            body = self.client_of(user).get(reverse('employee-detail', args=['DS003'])).content.decode()
            self.assertNotIn(PAN, body)
            self.assertNotIn(AADHAAR, body)

    def test_pf_and_esi_cover_are_saved_in_both_directions(self):
        for is_covered in (False, True):
            self.assertEqual(self.put({'pf_covered': is_covered, 'esi_covered': not is_covered}).status_code, 200)
            self.assertEqual((self.profile().pf_covered, self.profile().esi_covered), (is_covered, not is_covered))
        self.put({'work_mode': 'office'})   # a save about something else leaves both as they are
        self.assertEqual((self.profile().pf_covered, self.profile().esi_covered), (True, False))

    def test_a_saved_draft_holds_the_numbers_encrypted_and_only_its_owner_gets_them_back(self):
        body = {'data': {'statutory': {'pan_number': 'PQRST6789K', 'esi_number': '5'}, 'personal': {'gender': 'female'}}, 'last_step': 2}
        saved = self.client_of(self.hr).post(self.draft_url, body, format='json')
        self.assertEqual(saved.status_code, 200, saved.content)
        self.assertNotIn('PQRST6789K', saved.content.decode())
        self.assertNotIn('PQRST6789K', str(EmployeeEditDraft.objects.get().data))
        self.assertNotIn('PQRST6789K', self.client_of(self.hr).get(self.draft_url).content.decode())
        resumed = self.client_of(self.hr).post(reverse('employee-edit-draft-resume', args=['DS003']))
        self.assertEqual(resumed.json()['data']['draft']['data'], body['data'])

    def test_a_draft_needs_the_permission_and_the_right_branch(self):
        self.assertIn(APIClient().get(self.draft_url).status_code, (401, 403))
        self.assertEqual(self.client_of(self.employee).get(self.draft_url).status_code, 403)
        for url in (self.draft_url, reverse('employee-edit-draft-resume', args=['DS003'])):
            self.assertEqual(self.client_of(self.far_hr).post(url, {'data': {}}, format='json').status_code, 404)

    def test_the_migration_encrypts_what_was_saved_before_and_can_run_again(self):
        seat = Position.objects.create(org_unit=OrgUnit.objects.create(name='DS Unit'), title='DS Seat', grade='L2')
        action = HireAction.objects.create(created_by=self.hr, position=seat, effective_from=datetime.date(2026, 12, 1),
                                           draft_data={'pan_number': PAN, 'first_name': 'Asha', 'uan_number': ''})
        draft = EmployeeEditDraft.objects.create(employee=self.employee, created_by=self.hr, data={'statutory': {'account_number': '123456789'}})
        migration = import_module('apps.accounts.migrations.0258_encrypt_numbers_in_drafts')
        for _repeat in range(2):
            migration.encrypt_numbers(project_apps, None)
            action.refresh_from_db()
            draft.refresh_from_db()
            self.assertNotIn(PAN, str(action.draft_data))
            self.assertEqual(open_draft(action.draft_data), {'pan_number': PAN, 'first_name': 'Asha', 'uan_number': ''})
            self.assertEqual(open_draft(draft.data['statutory']), {'account_number': '123456789'})
