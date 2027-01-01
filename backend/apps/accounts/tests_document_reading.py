"""
Filling in a record from an identity or bank document, for a new hire and for an employee: consent first, only what is printed, numbers
hidden, nothing written until it is accepted, and a reason for correcting it afterwards. Every document here is made up.
"""
from __future__ import annotations

from unittest import mock

from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import AuditLog, DocumentConsent, DocumentReading, EmployeeProfile, HireAction
from apps.accounts.services_document_fields import find_fields, is_aadhaar
from apps.accounts.services_document_reading import move_to_employee
from apps.accounts.services_draft_secrets import open_draft
from apps.accounts.tests_hire_wizard import _VALID_PNG, HireWizardTestCase
from core.document_ocr import UnreadableDocument

PAN, ACCOUNT, IFSC = 'ABCPE1234F', '123456789012345', 'SBIN0001234'
AADHAAR = next(number for number in (f'23456789012{digit}' for digit in range(10)) if is_aadhaar(number))
PAN_LINES = ['INCOME TAX DEPARTMENT', 'GOVT. OF INDIA', 'Permanent Account Number Card', PAN, 'Name', 'ASHA DEVI RAO', "Father's Name", 'RAVI RAO', 'Date of Birth', '03/02/1998']
CHEQUE_LINES = ['Sample Bank', f'IFSC: {IFSC}', f'A/C No. {ACCOUNT}']
READ_LINES = 'apps.accounts.services_document_reading.read_lines'


class FindFieldsTests(SimpleTestCase):
    def test_a_pan_card(self):
        self.assertEqual(find_fields(PAN_LINES, 'pan_card'), {'pan_number': PAN, 'full_name': 'ASHA DEVI RAO', 'date_of_birth': '1998-02-03'})

    def test_an_aadhaar_card_and_a_misread_digit(self):
        grouped = ' '.join((AADHAAR[:4], AADHAAR[4:8], AADHAAR[8:]))
        lines = ['Government of India', 'Asha Devi Rao', 'DOB: 03/02/1998', 'FEMALE', grouped]
        self.assertEqual(find_fields(lines, 'aadhaar_card'), {
            'aadhaar_number': AADHAAR, 'name_as_per_aadhar': 'Asha Devi Rao', 'date_of_birth': '1998-02-03', 'gender': 'female'})
        wrong = grouped[:-1] + str((int(grouped[-1]) + 1) % 10)
        self.assertNotIn('aadhaar_number', find_fields([*lines[:-1], wrong], 'aadhaar_card'))   # the check digit does not fit

    def test_a_cancelled_cheque_and_a_document_with_nothing_in_it(self):
        self.assertEqual(find_fields(CHEQUE_LINES, 'cancelled_cheque'), {'account_number': ACCOUNT, 'ifsc_code': IFSC})
        self.assertEqual(find_fields(['Hello'], 'pan_card'), {})


def _file(content: bytes = _VALID_PNG, name: str = 'card.png', content_type: str = 'image/png') -> SimpleUploadedFile:
    return SimpleUploadedFile(name, content, content_type=content_type)


class _Reading:
    """Reads and applies through the API; the text of the document is given instead of being recognised."""

    def read(self, base: str, client: APIClient, lines=PAN_LINES, document_type='pan_card', *, has_consent=True, file=None):
        with mock.patch(READ_LINES, return_value=lines):
            return client.post(base, {'file': file or _file(), 'document_type': document_type, 'has_consent': has_consent}, format='multipart')

    def accept(self, base: str, client: APIClient, token: str, *fields: str):
        return client.post(f'{base}apply/', {'token': token, 'fields_to_use': list(fields)}, format='json')

    def client_of(self, user) -> APIClient:
        client = APIClient()
        client.force_authenticate(user=user)
        return client


class HireDraftReadingTests(_Reading, HireWizardTestCase):
    def setUp(self):
        super().setUp()
        self.draft = self._create_draft()
        self._patch(self.draft, {'branch': 'Kondapur Office', 'first_name': 'Asha'})
        self.base = reverse('hire-document-reading', args=[self.draft.pk])

    def test_consent_comes_first_and_is_kept(self):
        refused = self.read(self.base, self.client, has_consent=False)
        self.assertEqual(refused.status_code, 400)
        self.assertIn('consent', refused.json()['message'])
        self.assertFalse(DocumentConsent.objects.exists())
        self.assertEqual(self.read(self.base, self.client).status_code, 200)
        consent = DocumentConsent.objects.get()
        self.assertEqual((consent.action, consent.recorded_by, consent.hire_action_id), ('given', self.hr_user, self.draft.pk))
        self.assertEqual(self.read(self.base, self.client, has_consent=False).status_code, 200)   # not asked again
        withdrawn = self.client.post(f'{self.base}consent/', {'action': 'withdrawn'}, format='json')
        self.assertFalse(withdrawn.json()['data']['has_consent'])
        self.assertEqual(self.read(self.base, self.client, has_consent=False).status_code, 400)

    def test_nothing_is_written_until_it_is_accepted_and_numbers_stay_hidden(self):
        read = self.read(self.base, self.client)
        self.assertNotIn(PAN, read.content.decode())
        found = {row['field']: row for row in read.json()['data']['fields']}
        self.assertEqual((found['pan_number']['value'], found['pan_number']['current']), ('••••234F', ''))
        self.draft.refresh_from_db()
        self.assertNotIn('pan_number', self.draft.draft_data)

        applied = self.accept(self.base, self.client, read.json()['data']['token'], 'pan_number', 'full_name')
        self.assertEqual(applied.status_code, 200, applied.content)
        self.assertNotIn(PAN, applied.content.decode())
        self.draft.refresh_from_db()
        self.assertNotIn(PAN, str(self.draft.draft_data))   # stored encrypted
        values = open_draft(self.draft.draft_data)
        self.assertEqual([values[field] for field in ('pan_number', 'first_name', 'middle_name', 'last_name')], [PAN, 'Asha', 'Devi', 'Rao'])
        self.assertNotIn('date_of_birth', values)   # was not accepted
        self.assertNotIn(PAN, str(list(AuditLog.objects.values_list('changes', flat=True))))

    def test_a_field_from_a_document_needs_a_reason_to_be_corrected(self):
        token = self.read(self.base, self.client).json()['data']['token']
        state = self.accept(self.base, self.client, token, 'pan_number').json()['data']['reading']
        self.assertEqual([(row['field'], row['is_locked']) for row in state['readings']], [('pan_number', True)])
        self.assertEqual(self._patch(self.draft, {'pan_number': 'PQRPS6789K'}).status_code, 400)
        self.draft.refresh_from_db()
        self.assertEqual(open_draft(self.draft.draft_data)['pan_number'], PAN)
        corrected = self._patch(self.draft, {'pan_number': 'PQRPS6789K', 'correction_reasons': {'pan_number': 'Printed wrongly'}})
        self.assertEqual(corrected.status_code, 200, corrected.content)
        self.assertEqual(DocumentReading.objects.get().correction_reason, 'Printed wrongly')
        self.assertTrue(AuditLog.objects.filter(action='document_value_corrected').exists())
        self.assertFalse(self.client.get(self.base).json()['data']['readings'][0]['is_locked'])

    def test_a_reading_belongs_to_one_person_and_one_record_and_is_used_once(self):
        token = self.read(self.base, self.client).json()['data']['token']
        colleague = make_user('hr.two@test.com', role=make_role('hr_two', permission_codenames=['employees.create']), branch='Kondapur Office')
        self.assertEqual(self.accept(self.base, self.client_of(colleague), token, 'pan_number').status_code, 400)
        other = reverse('hire-document-reading', args=[self._create_draft().pk])
        self.assertEqual(self.accept(other, self.client, token, 'pan_number').status_code, 400)
        self.assertEqual(self.accept(self.base, self.client, token, 'pan_number').status_code, 200)
        self.assertEqual(self.accept(self.base, self.client, token, 'pan_number').status_code, 400)

    def test_wrong_files_are_refused(self):
        cases = {
            'a text file': _file(b'hello' * 1000, 'card.txt', 'text/plain'), 'a program called png': _file(b'MZ' + b'\x00' * 4000),
            'more than 5 MB': _file(_VALID_PNG + b'\x00' * (5 * 1024 * 1024)),
        }
        for label, file in cases.items():
            self.assertEqual(self.read(self.base, self.client, file=file).status_code, 400, label)
        with mock.patch(READ_LINES, side_effect=UnreadableDocument('Not readable.')):
            response = self.client.post(self.base, {'file': _file(), 'has_consent': True}, format='multipart')
        self.assertEqual((response.status_code, response.json()['message']), (400, 'Not readable.'))

    def test_no_login_wrong_role_and_another_branch(self):
        self.assertIn(APIClient().get(self.base).status_code, (401, 403))
        self.assertEqual(self.client_of(make_user('plain@test.com')).get(self.base).status_code, 403)
        elsewhere = make_user('hr.far@test.com', role=make_role('hr_far', permission_codenames=['employees.create', 'employees.view_sensitive']), branch='Far Office')
        self.assertEqual(self.client_of(elsewhere).get(self.base).status_code, 404)
        self.assertEqual(self.read(self.base, self.client_of(elsewhere)).status_code, 404)
        reveal = reverse('hire-reveal-sensitive', args=[self.draft.pk])
        self.assertEqual(self.client_of(elsewhere).post(reveal, {'fields': ['pan_number']}, format='json').status_code, 404)

    def test_one_number_is_shown_in_full_only_with_the_right_and_every_time_recorded(self):
        self._patch(self.draft, {'pan_number': PAN})
        url = reverse('hire-reveal-sensitive', args=[self.draft.pk])
        self.assertEqual(self.client.post(url, {'fields': ['pan_number']}, format='json').status_code, 403)   # employees.create is not enough
        viewer = make_user('hr.see@test.com', branch='Kondapur Office', role=make_role('hr_see', permission_codenames=['employees.create', 'employees.view_sensitive']))
        shown = self.client_of(viewer).post(url, {'fields': ['pan_number', 'email']}, format='json')
        self.assertEqual((shown.json()['data'], shown['Cache-Control']), ({'pan_number': PAN}, 'no-store'))
        entry = AuditLog.objects.get(action='sensitive_reveal')
        self.assertEqual((entry.user, entry.changes['fields']), (viewer, ['pan_number']))
        self.assertNotIn(PAN, str(entry.changes))

    def test_consent_and_readings_follow_the_person_after_the_hire(self):
        self.accept(self.base, self.client, self.read(self.base, self.client).json()['data']['token'], 'pan_number')
        employee = make_user('hired@test.com', employee_id='DR001', branch='Kondapur Office')
        move_to_employee(HireAction.objects.get(pk=self.draft.pk), employee)
        self.assertEqual((DocumentConsent.objects.get().employee, DocumentReading.objects.get().employee), (employee, employee))

    def test_while_the_tables_are_missing_reading_works_and_consent_is_in_the_audit_log(self):
        missing = [mock.patch(f'apps.accounts.{module}.has_table', return_value=False) for module in ('services_document_reading', 'services_document_corrections', 'views_document_reading')]
        for patcher in missing:
            patcher.start()
            self.addCleanup(patcher.stop)
        read = self.read(self.base, self.client)
        self.assertEqual(read.status_code, 200, read.content)
        applied = self.accept(self.base, self.client, read.json()['data']['token'], 'pan_number')
        self.assertEqual(applied.status_code, 200, applied.content)
        self.assertFalse(applied.json()['data']['reading']['is_ready'])
        self.assertTrue(AuditLog.objects.filter(action='document_consent_given').exists())
        self.assertFalse(DocumentConsent.objects.exists())
        self.assertEqual(self._patch(self.draft, {'pan_number': 'PQRPS6789K'}).status_code, 200)   # stays editable


class EmployeeReadingTests(_Reading, HireWizardTestCase):
    def setUp(self):
        super().setUp()
        cache.clear()
        keys = ['employees.view', 'employees.edit']
        self.hr = make_user('dr.hr@test.com', employee_id='DR010', branch='Kondapur Office', role=make_role('dr_hr', permission_codenames=keys))
        self.far_hr = make_user('dr.far@test.com', employee_id='DR011', branch='Far Office', role=make_role('dr_far', permission_codenames=keys))
        self.employee = make_user('dr.emp@test.com', employee_id='DR012', branch='Kondapur Office')
        EmployeeProfile.objects.update_or_create(user=self.employee, defaults={'pan_number': 'PQRPS6789K'})
        self.base = reverse('employee-document-reading', args=[self.employee.employee_id])

    def test_bank_details_are_filled_in_and_locked(self):
        client = self.client_of(self.hr)
        read = self.read(self.base, client, CHEQUE_LINES, 'cancelled_cheque')
        self.assertEqual(read.status_code, 200, read.content)
        applied = self.accept(self.base, client, read.json()['data']['token'], 'account_number', 'ifsc_code')
        self.assertEqual(applied.status_code, 200, applied.content)
        self.assertNotIn(ACCOUNT, applied.content.decode())
        profile = EmployeeProfile.objects.get(user=self.employee)
        self.assertEqual((profile.account_number, profile.ifsc_code, profile.pan_number), (ACCOUNT, IFSC, 'PQRPS6789K'))
        detail = reverse('employee-detail', args=[self.employee.employee_id])
        self.assertEqual(client.put(detail, {'account_number': '999999999999'}, format='json').status_code, 400)
        fixed = client.put(detail, {'account_number': '999999999999', 'correction_reasons': {'account_number': 'New account'}}, format='json')
        self.assertEqual(fixed.status_code, 200, fixed.content)

    def test_name_and_birth_date_of_an_employee_are_not_offered(self):
        read = self.read(self.base, self.client_of(self.hr))
        self.assertEqual([row['field'] for row in read.json()['data']['fields']], ['pan_number'])
        self.assertEqual(read.json()['data']['fields'][0]['current'], '••••789K')

    def test_no_login_wrong_role_and_another_branch(self):
        self.assertIn(APIClient().get(self.base).status_code, (401, 403))
        self.assertEqual(self.client_of(self.employee).get(self.base).status_code, 403)
        for action in (self.client_of(self.far_hr).get(self.base), self.read(self.base, self.client_of(self.far_hr))):
            self.assertEqual(action.status_code, 404)
