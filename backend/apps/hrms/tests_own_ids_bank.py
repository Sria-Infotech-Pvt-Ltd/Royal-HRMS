"""Government IDs and bank details an employee saves on their own record (services_own_ids_bank), and what HR sees and does."""
from __future__ import annotations

from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import AuditLog, EmployeeProfile, User
from apps.accounts.models_document_reading import DocumentReading
from apps.accounts.tests_employee_scope import make_branch
from apps.hrms.models import HRHelpRequest
from apps.hrms.services_profile_change import ProfileChangeError, apply_change
from apps.notifications.models import Notification
from core.encrypted_fields import blind_index

TOLD = 'Bank details changed by the employee'
PAN, NEW_PAN = 'ABCDE1234F', 'PQRSX9876Z'
ACCOUNT, NEW_ACCOUNT = '123456789012', '998877665544'
BANK = {'account_number': ACCOUNT, 'ifsc_code': 'SBIN0001234', 'bank_name': 'Sample Bank', 'bank_branch_name': 'Main', 'account_type': 'savings'}


class OwnDetailsFixtures(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.branch = make_branch('OWN-A', 'Own A').branch_name
        self.other_branch = make_branch('OWN-B', 'Own B').branch_name
        role = make_role('own_emp', permission_codenames=[])
        self.employee = self._person('own-emp@test.com', 'OWN001', role)
        self.colleague = self._person('own-other@test.com', 'OWN002', role)
        self.hr = self._person('own-hr@test.com', 'OWN003', make_role(
            'own_hr', permission_codenames=['employees.view', 'employees.edit', 'employees.view_sensitive', 'hr_help.respond']))
        self.helper = self._person('own-helper@test.com', 'OWN004', make_role('own_helper', permission_codenames=['hr_help.respond']))
        self.url = reverse('my-ids-bank')

    def _person(self, email, code, role, branch=None) -> User:
        return make_user(email, role=role, employee_id=code, full_name=f'Person {code}', branch=branch or self.branch,
                         onboarding_status=User.ONBOARDING_COMPLETE)

    def _have(self, user=None, **values) -> EmployeeProfile:
        profile, _ = EmployeeProfile.objects.get_or_create(user=user or self.employee)
        for key, value in values.items():
            setattr(profile, key, value)
        profile.save()
        return profile

    def _save(self, user=None, **values):
        self.client.force_authenticate(user=user or self.employee)
        return self.client.patch(self.url, values, format='json')

    def _profile(self, user=None) -> EmployeeProfile:
        return EmployeeProfile.objects.get(user=user or self.employee)


class OwnDetailsTests(OwnDetailsFixtures):
    def test_details_are_saved_at_once_without_any_permission(self):
        response = self._save(pan_number='abcde 1234 f', uan_number='1002 0030 0400')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['data'], {'saved': ['pan_number', 'uan_number']})
        profile = self._profile()
        self.assertEqual((profile.pan_number, profile.uan_number), (PAN, '100200300400'))

    def test_a_detail_on_record_is_replaced_at_once(self):
        self._have(pan_number=PAN, **BANK)
        response = self._save(pan_number=NEW_PAN, account_number=NEW_ACCOUNT, ifsc_code='HDFC0004321', bank_name='Another Bank')
        self.assertEqual(response.status_code, 200, response.data)
        profile = self._profile()
        self.assertEqual((profile.pan_number, profile.account_number, profile.ifsc_code, profile.bank_name, profile.bank_change_status),
                         (NEW_PAN, NEW_ACCOUNT, 'HDFC0004321', 'Another Bank', 'none'))
        self.assertFalse(HRHelpRequest.objects.exists())

    def test_hr_and_the_employee_hear_about_a_new_salary_account(self):
        self._have(**BANK)
        self._save(account_number=NEW_ACCOUNT, ifsc_code='HDFC0004321')
        note = Notification.objects.get(user=self.hr, title=TOLD)
        alert = Notification.objects.get(user=self.employee, title='Your bank details were changed')
        for value in (ACCOUNT, NEW_ACCOUNT, 'HDFC0004321'):
            self.assertNotIn(value, note.message + alert.message)
        self.assertFalse(Notification.objects.filter(user=self.colleague).exists())
        self.assertEqual(AuditLog.objects.get(action='bank_details_changed').user, self.employee)

    def test_hr_hears_about_the_first_account_and_not_about_ids(self):
        self._save(pan_number=PAN)
        self.assertFalse(Notification.objects.exists())
        self._save(**BANK)
        self.assertTrue(Notification.objects.filter(user=self.hr, title=TOLD).exists())

    def test_without_the_notice_the_account_is_not_stored(self):
        self._have(**BANK)
        self.client.raise_request_exception = False
        with patch('apps.accounts.services_employee_edit.tell_hr_about_own_account', side_effect=RuntimeError('down')):
            self.assertEqual(self._save(account_number=NEW_ACCOUNT).status_code, 500)
        self.assertEqual(self._profile().account_number, ACCOUNT)

    def test_a_superuser_hears_about_it_when_there_is_no_hr_and_a_missing_reader_is_logged(self):
        User.objects.filter(pk=self.hr.pk).update(login_disabled=True)
        with self.assertLogs('apps.accounts.services_employee_edit', 'ERROR') as logged:
            self.assertEqual(self._save(**BANK).status_code, 200)
        self.assertNotIn(ACCOUNT, str(logged.output))
        boss = self._person('own-boss@test.com', 'OWN013', None)
        User.objects.filter(pk=boss.pk).update(is_superuser=True)
        self._save(account_number=NEW_ACCOUNT)
        self.assertEqual([note.user for note in Notification.objects.filter(title=TOLD)], [boss])

    def test_their_own_hr_partner_hears_about_it_and_nobody_is_told_about_themselves(self):
        partner = self._person('own-partner@test.com', 'OWN012', make_role('own_partner', permission_codenames=['employees.view']))
        User.objects.filter(pk=self.employee.pk).update(hr=partner)
        self._save(user=User.objects.get(pk=self.employee.pk), **BANK)
        self.assertEqual([note.user for note in Notification.objects.filter(title=TOLD)], [partner])
        self._save(user=self.hr, **{**BANK, 'account_number': NEW_ACCOUNT})
        self.assertFalse(Notification.objects.filter(title=TOLD, user=self.hr).exists())

    def test_a_request_that_was_still_waiting_ends(self):
        self._have(**BANK).submit_bank_change({'account_number': '111122223333', 'ifsc_code': 'HDFC0009999'})
        self._save(account_number=NEW_ACCOUNT, ifsc_code='HDFC0004321')
        profile = self._profile()
        self.assertEqual((profile.account_number, profile.bank_change_status, profile.pending_account_number), (NEW_ACCOUNT, 'none', ''))

    def test_another_account_still_waiting_stays_when_only_the_branch_is_corrected(self):
        self._have(**BANK).submit_bank_change({'account_number': '111122223333', 'ifsc_code': 'HDFC0009999'})
        self.assertEqual(self._save(bank_branch_name='Second').status_code, 200)
        profile = self._profile()
        self.assertEqual((profile.bank_branch_name, profile.bank_change_status, profile.pending_account_number), ('Second', 'pending', '111122223333'))
        self.assertFalse(Notification.objects.filter(title=TOLD).exists())

    def test_hr_cannot_apply_a_request_that_ended_while_they_waited(self):
        self._have(**BANK)
        ticket = HRHelpRequest.objects.create(submitted_by=self.employee, topic='profile_correction', message='Please change it.',
                                              change_field='account_number', change_new_value='111122223333')
        self._save(account_number=NEW_ACCOUNT)
        with self.assertRaisesMessage(ProfileChangeError, 'already been decided'):
            apply_change(ticket, self.hr)   # `ticket` is as HR's request read it before the employee saved
        self.assertEqual(self._profile().account_number, NEW_ACCOUNT)

    def test_an_open_hr_help_request_about_the_same_detail_ends(self):
        self._have(**BANK)
        common = {'submitted_by': self.employee, 'topic': 'profile_correction', 'message': 'Please change it.'}
        about_bank = HRHelpRequest.objects.create(change_field='account_number', change_new_value='111122223333', **common)
        about_phone = HRHelpRequest.objects.create(change_field='phone', change_new_value='9000000001', **common)
        self._save(account_number=NEW_ACCOUNT)
        about_bank.refresh_from_db()
        about_phone.refresh_from_db()
        self.assertEqual((about_bank.status, about_bank.change_decision), ('resolved', 'rejected'))
        self.assertNotIn('111122223333', about_bank.change_new_value)
        self.assertEqual(about_phone.change_decision, '')
        self.client.force_authenticate(user=self.hr)
        decided = self.client.post(reverse('hr-help-decide-change', args=[about_bank.pk]), {'decision': 'approve'}, format='json')
        self.assertEqual(decided.status_code, 400)
        self.assertEqual(self._profile().account_number, NEW_ACCOUNT)

    def test_requests_about_the_other_half_of_the_account_and_half_closed_ones_end_too(self):
        self._have(**BANK)
        common = {'submitted_by': self.employee, 'topic': 'profile_correction'}
        ifsc = HRHelpRequest.objects.create(change_field='ifsc_code', change_new_value='HDFC0009999', message='Please change it.', **common)
        by_hand = HRHelpRequest.objects.create(change_field='account_number', change_new_value='111122223333', message='Please change it.',
                                               status='resolved', response='Done by phone', **common)
        older = HRHelpRequest.objects.create(
            message='Section: Bank details. Field to change: Account number. Reason: I have a new account since June.', **common)
        self._save(account_number=NEW_ACCOUNT)
        for ticket in (ifsc, by_hand, older):
            ticket.refresh_from_db()
            self.assertEqual((ticket.status, ticket.change_decision), ('resolved', 'rejected'), ticket.message)
        self.assertEqual(by_hand.response, 'Done by phone')

    def test_hr_of_another_branch_is_not_told(self):
        User.objects.filter(pk=self.hr.pk).update(login_disabled=True)
        self._person('own-hr-far@test.com', 'OWN015', make_role('own_hr_far', permission_codenames=['employees.edit']), branch=self.other_branch)
        boss = self._person('own-boss-2@test.com', 'OWN016', None)
        User.objects.filter(pk=boss.pk).update(is_superuser=True)
        self._save(**BANK)
        self.assertEqual([note.user for note in Notification.objects.filter(title=TOLD)], [boss])

    def test_a_long_name_in_an_indian_script_is_refused_and_not_an_error(self):
        self.assertEqual(self._save(name_as_per_aadhar=chr(0x0C30) * 43).status_code, 400)
        self.assertEqual(self._save(name_as_per_aadhar=chr(0x0C30) * 42).status_code, 200)

    def test_an_account_number_needs_its_ifsc_code(self):
        response = self._save(account_number=ACCOUNT, bank_name='Sample Bank')
        self.assertEqual(response.status_code, 400)
        self.assertIn('ifsc_code', response.data['data'])
        self.assertFalse(EmployeeProfile.objects.filter(user=self.employee).exclude(bank_name='').exists())   # everything or nothing

    def test_a_number_read_from_a_document_is_recorded_as_changed_by_the_employee(self):
        self._have(pan_number=PAN)
        reading = DocumentReading.objects.create(employee=self.employee, document_type='pan', field='pan_number', value_hash=blind_index(PAN), read_at=timezone.now())
        self.assertEqual(self._save(pan_number=NEW_PAN).status_code, 200)
        reading.refresh_from_db()
        self.assertEqual((reading.corrected_by, reading.correction_reason), (self.employee, 'Changed by the employee on their own profile.'))

    def test_names_take_nothing_that_would_break_the_pf_or_bank_file(self):
        for value in ('Person#~#One', 'Person\nTwo', '=1+1', '-5', '<b>Person</b>'):
            with self.subTest(value):
                self.assertEqual(self._save(name_as_per_aadhar=value).status_code, 400)
                self.assertEqual(self._save(account_holder_name=value).status_code, 400)
        for value in ("O'Neil D. Person-One (Jr)", '\u0c30\u0c35\u0c3f \u0c15\u0c41\u0c2e\u0c3e\u0c30\u0c4d'):
            with self.subTest(value):
                EmployeeProfile.objects.update(name_as_per_aadhar='')
                self.assertEqual(self._save(name_as_per_aadhar=value).status_code, 200)

    def test_wrong_numbers_are_refused_field_by_field(self):
        response = self._save(pan_number='NOTAPAN', aadhaar_number='12', account_number='12', ifsc_code='SBIN1')
        self.assertEqual(response.status_code, 400)
        self.assertEqual(set(response.data['data']), {'pan_number', 'aadhaar_number', 'account_number', 'ifsc_code'})

    def test_digits_of_another_script_are_refused(self):
        indian = str.maketrans('0123456789', ''.join(chr(0x0966 + digit) for digit in range(10)))
        for key, value in {**BANK, 'aadhaar_number': '234567890123', 'uan_number': '100200300400', 'esi_number': '1234567890'}.items():
            if value.isdigit():
                with self.subTest(key):
                    response = self._save(**{'ifsc_code': 'SBIN0001234', key: value.translate(indian)})
                    self.assertEqual((response.status_code, list(response.data['data'])), (400, [key]))

    def test_a_body_that_is_no_form_is_refused(self):
        self.client.force_authenticate(user=self.employee)
        for body in ([{}], ['pan_number'], 5, 'pan_number'):
            with self.subTest(body):
                self.assertEqual(self.client.patch(self.url, body, format='json').status_code, 400)

    def test_too_many_tries_in_an_hour_are_refused(self):
        answers = [self._save(pan_number='NOTAPAN').status_code for _ in range(21)]
        self.assertEqual((answers[:20], answers[20]), ([400] * 20, 429))

    def test_the_hidden_form_of_a_number_is_never_stored(self):
        self._have(pan_number=PAN, uan_number='100200300400')
        for key, hidden in (('pan_number', '••••234F'), ('uan_number', '••••0400')):
            with self.subTest(key):
                self.assertEqual(self._save(**{key: hidden}).status_code, 400)

    def test_another_persons_pan_is_refused_without_saying_whose_it_is(self):
        self._have(user=self.colleague, pan_number=PAN)
        response = self._save(pan_number=PAN)
        self.assertEqual(response.status_code, 400)
        self.assertNotIn(self.colleague.full_name, str(response.data))
        self.assertNotIn(self.colleague.employee_id, str(response.data))

    def test_removing_and_changing_nothing_are_refused(self):
        self._have(pan_number=PAN)
        self.assertEqual(self._save(pan_number='').status_code, 400)
        self.assertEqual(self._save(pan_number=PAN.lower()).data['message'], 'Nothing was changed.')
        self.assertEqual(self._save().status_code, 400)
        self.assertEqual(self._profile().pan_number, PAN)

    def test_nothing_but_these_details_can_be_changed(self):
        self._have(pan_number=PAN)
        for extra in ({'employee_id': self.colleague.employee_id}, {'user_id': str(self.colleague.pk)}, {'date_of_birth': '1990-01-01'}):
            with self.subTest(extra):
                self.assertEqual(self._save(esi_number='1234567890', **extra).status_code, 400)
        self.assertFalse(self._profile().esi_number)

    def test_the_audit_entry_names_fields_but_holds_no_values(self):
        self._have(pan_number=PAN)
        self._save(pan_number=NEW_PAN, **BANK)
        entry = AuditLog.objects.get(action='own_ids_bank_changed')
        self.assertEqual((entry.user, entry.changes['fields']), (self.employee, sorted(['pan_number', *BANK])))
        for value in (PAN, NEW_PAN, ACCOUNT, 'SBIN0001234'):
            self.assertNotIn(value, str(entry.changes))

    def test_nobody_reaches_another_persons_details_this_way(self):
        self._have(user=self.colleague, pan_number=PAN)
        self._save(esi_number='1234567890')
        self.assertFalse(self._profile(self.colleague).esi_number)
        self.client.force_authenticate(user=self.employee)
        detail = reverse('employee-detail', args=[self.colleague.employee_id])
        self.assertEqual(self.client.put(detail, {'pan_number': NEW_PAN}, format='json').status_code, 403)
        self.assertEqual(self._profile(self.colleague).pan_number, PAN)

    def test_no_sign_in_and_unfinished_onboarding_are_refused(self):
        self.client.force_authenticate(user=None)
        self.assertEqual(self.client.patch(self.url, {'pan_number': PAN}, format='json').status_code, 401)
        candidate = make_user('own-candidate@test.com', role=make_role('own_candidate', permission_codenames=[]), employee_id='OWN020',
                              requires_self_service_onboarding=True, onboarding_status=User.ONBOARDING_SUBMITTED)
        self.assertEqual(self._save(user=candidate, pan_number=PAN).status_code, 403)


class PendingBankDetailsTests(OwnDetailsFixtures):
    """A change that still goes to HR: the one sent with the onboarding forms after the bank details were filled in once."""

    def setUp(self):
        super().setUp()
        self._have(**BANK).submit_bank_change({'account_number': NEW_ACCOUNT, 'ifsc_code': 'HDFC0004321'})
        self.detail = reverse('employee-detail', args=[self.employee.employee_id])
        self.reveal = reverse('employee-reveal-sensitive', args=[self.employee.employee_id])

    def _detail(self, user):
        self.client.force_authenticate(user=user)
        return self.client.get(self.detail)

    def test_hr_sees_what_they_approve_with_the_numbers_hidden(self):
        pending = self._detail(self.hr).data['data']['profile']['pending_bank']
        self.assertEqual(pending['account_number_masked'], '••••5544')
        self.assertEqual(pending['ifsc_code_masked'], '••••4321')
        self.assertNotIn(NEW_ACCOUNT, str(self._detail(self.hr).data))

    def test_the_employee_sees_it_too_and_other_viewers_do_not(self):
        self.assertIsNotNone(self._detail(self.employee).data['data']['profile']['pending_bank'])
        viewer = self._person('own-view@test.com', 'OWN009', make_role('own_view', permission_codenames=['employees.view']))
        response = self._detail(viewer)
        if response.status_code == 200:
            self.assertNotIn('pending_bank', response.data['data'].get('profile') or {})

    def test_nothing_is_shown_once_it_is_decided(self):
        self.client.force_authenticate(user=self.hr)
        self.client.post(reverse('employee-bank-change-review', args=[self.employee.employee_id, 'approve']))
        self.assertIsNone(self._detail(self.hr).data['data']['profile']['pending_bank'])
        self.assertEqual(self._profile().account_number, NEW_ACCOUNT)

    def test_the_full_waiting_number_is_an_audited_reveal(self):
        self.client.force_authenticate(user=self.hr)
        response = self.client.post(self.reveal, {'fields': ['pending_account_number']}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertIn(NEW_ACCOUNT, str(response.data))
        self.assertTrue(AuditLog.objects.filter(user=self.hr, object_id=str(self.employee.pk), action='sensitive_reveal').exists())

    def test_nobody_else_can_reveal_it(self):
        other_hr = self._person('own-hr-b@test.com', 'OWN010', make_role(
            'own_hr_b', permission_codenames=['employees.view', 'employees.view_sensitive', 'employees.edit']), branch=self.other_branch)
        for user in (self.colleague, self.helper, other_hr):
            with self.subTest(user.email):
                self.client.force_authenticate(user=user)
                response = self.client.post(self.reveal, {'fields': ['pending_account_number']}, format='json')
                self.assertIn(response.status_code, (403, 404), response.data)
                self.assertNotIn(NEW_ACCOUNT, str(response.data))

    def test_hr_decides_before_changing_the_bank_details_directly(self):
        self.client.force_authenticate(user=self.hr)
        response = self.client.put(self.detail, {'account_number': '555566667777'}, format='json')
        self.assertEqual(response.status_code, 409, response.data)
        self.assertEqual(self._profile().account_number, ACCOUNT)
        self.assertEqual(self.client.put(self.detail, {'bank_name': BANK['bank_name'], 'esi_number': '1234567890'}, format='json').status_code, 200)

    def test_a_decision_about_an_earlier_request_is_refused(self):
        seen = self._detail(self.hr).data['data']['profile']['pending_bank']['requested_at']
        url = reverse('employee-bank-change-review', args=[self.employee.employee_id, 'approve'])
        self._profile().reject_bank_change()
        self._profile().submit_bank_change({'account_number': '111122223333', 'ifsc_code': 'HDFC0004321'})
        self.client.force_authenticate(user=self.hr)
        self.assertEqual(self.client.post(url, {'requested_at': seen}, format='json').status_code, 409)
        self.assertEqual(self._profile().account_number, ACCOUNT)
        seen = self._detail(self.hr).data['data']['profile']['pending_bank']['requested_at']
        self.assertEqual(self.client.post(url, {'requested_at': seen}, format='json').status_code, 200)


class DirectEditByHrTests(OwnDetailsFixtures):
    """PUT /employees/<id>/, which HR's form and "Edit full record" use."""

    def _put(self, employee, **values):
        self.client.force_authenticate(user=self.hr)
        return self.client.put(reverse('employee-detail', args=[employee.employee_id]), values, format='json')

    def test_hr_changes_the_details_of_somebody_else(self):
        self._have(**BANK, pan_number=PAN)
        self.assertEqual(self._put(self.employee, account_number=NEW_ACCOUNT, pan_number=NEW_PAN).status_code, 200)
        self.assertEqual((self._profile().account_number, self._profile().pan_number), (NEW_ACCOUNT, NEW_PAN))

    def test_hr_changes_their_own_too(self):
        self._have(user=self.hr, **BANK, pan_number=PAN)
        self.assertEqual(self._put(self.hr, account_number=NEW_ACCOUNT, pan_number=NEW_PAN).status_code, 200)
        self.assertEqual((self._profile(self.hr).account_number, self._profile(self.hr).pan_number), (NEW_ACCOUNT, NEW_PAN))

    def test_the_other_hr_people_hear_when_one_of_them_changes_their_own_account(self):
        second = self._person('own-hr-2@test.com', 'OWN014', make_role('own_hr_2', permission_codenames=['employees.view', 'employees.edit']))
        self._have(user=self.hr, **BANK)
        self._put(self.hr, account_number=NEW_ACCOUNT)
        self.assertEqual([note.user for note in Notification.objects.filter(title=TOLD)], [second])
        self._profile(self.hr).submit_bank_change({'account_number': '111122223333', 'ifsc_code': 'HDFC0009999'})
        self.client.post(reverse('employee-bank-change-review', args=[self.hr.employee_id, 'approve']))
        self.assertEqual(self._profile(self.hr).account_number, '111122223333')
        self.assertEqual(Notification.objects.filter(title=TOLD, user=second).count(), 2)
        self._put(self.employee, account_number=NEW_ACCOUNT, ifsc_code='SBIN0001234')   # HR's work on somebody else's record is no such case
        self.assertEqual(Notification.objects.filter(title=TOLD).count(), 2)
