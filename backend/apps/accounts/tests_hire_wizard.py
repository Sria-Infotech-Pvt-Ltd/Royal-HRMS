"""
Permanent regression suite for the two-stage Hire flow (HireAction ->
HireActionCompleteView). Written after a manual QA pass this session found
4 real bugs in this flow (see git history around "Fix 4 bugs found in Hire
wizard QA pass") — this suite exists so none of those regress silently as
the wizard keeps changing, and so any *new* field/step added later has an
obvious place to add its own required-field test.

Run with: python manage.py test apps.accounts.tests_hire_wizard
"""
from __future__ import annotations

import datetime
import io
from unittest.mock import patch

from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.models import PositionPermission
from apps.accounts.factories import make_permission, make_role, make_user
from apps.accounts.models import (
    DocumentTypeConfig, EmployeeCodeSeries, EPFNominee, HireAction, HireActionDocument, OrgUnit, Position,
)
from core.storage import ImageKitStorage

# A real, minimal, valid PNG — used everywhere a file upload needs to pass
# the format/content-sniffing check. Padded past the 2KB minimum-size floor
# with trailing zero bytes (harmless after the PNG's own IEND chunk).
_VALID_PNG = bytes.fromhex(
    '89504e470d0a1a0a0000000d49484452000000010000000108020000009077'
    '53de0000000c4944415478da6360000002000155a5d4a80000000049454e44ae426082'
) + b'\x00' * 3000


def _png_file(name: str, content: bytes = _VALID_PNG) -> SimpleUploadedFile:
    return SimpleUploadedFile(name, content, content_type='image/png')


def _tomorrow_iso() -> str:
    # Always a real future date relative to whenever the suite actually
    # runs — a hardcoded literal date here would silently become "the
    # past" (and start failing every create for an unrelated reason) the
    # moment the calendar caught up to it.
    return (datetime.date.today() + datetime.timedelta(days=1)).isoformat()


def _in_memory_save(storage, name, content):
    """Stands in for ImageKitStorage._save: keeps the upload local instead of calling the ImageKit API."""
    content.seek(0)
    content.read()
    return name.replace('\\', '/')


_TWO_PARENTS = [{'id': 'f1', 'name': 'Ravi Mehta', 'relationship': 'father'}, {'id': 'f2', 'name': 'Sita Mehta', 'relationship': 'mother'}]


class HireWizardTestCase(TestCase):
    """Shared fixtures: an HR user with employees.create, a Position to hire
    into, and the URL helpers every test below reuses."""

    def setUp(self):
        # The wizard uploads hire documents. Without this, every upload is a real request to ImageKit (a 403 with the
        # dummy keys used for local runs, a real upload with real ones). Only the two network calls are replaced.
        for method, replacement in (('_save', _in_memory_save), ('delete', lambda storage, name: None)):
            patcher = patch.object(ImageKitStorage, method, replacement)
            patcher.start()
            self.addCleanup(patcher.stop)
        cache.clear()
        self.client = APIClient()
        self.hr_role = make_role('hr_admin_test', permission_codenames=['employees.create'])
        self.hr_user = make_user('hr@test.com', role=self.hr_role, password='TestPass123!')
        self.client.force_authenticate(user=self.hr_user)

        self.plain_role = make_role('employee_test')

        self.unit = OrgUnit.objects.create(name='Engineering')
        self.position = Position.objects.create(org_unit=self.unit, title='Software Engineer', grade='L2')

    def _create_draft(self, **overrides) -> HireAction:
        payload = {
            'reason': 'new_position',
            'effective_from': _tomorrow_iso(),
            'position': str(self.position.id),
        }
        payload.update(overrides)
        resp = self.client.post(reverse('hire-action-list'), payload, format='json')
        self.assertEqual(resp.status_code, 201, resp.data)
        return HireAction.objects.get(pk=resp.data['data']['id'])

    def _patch(self, action: HireAction, data: dict):
        return self.client.patch(reverse('hire-action-detail', args=[action.id]), data, format='json')

    def _set_employment_type(self, action: HireAction, employment_type: str = 'Permanent'):
        resp = self._patch(action, {'employment_type': employment_type})
        self.assertEqual(resp.status_code, 200, resp.data)
        action.refresh_from_db()
        return action

    def _complete(self, action: HireAction):
        return self.client.post(reverse('hire-action-complete', args=[action.id]))

    # A fully valid draft — the "everything correct" baseline every negative
    # test below starts from and breaks exactly one thing at a time.
    def _valid_full_draft(self) -> dict:
        return {
            'first_name': 'Arjun', 'last_name': 'Mehta', 'email': 'arjun.mehta@test.com',
            'date_of_birth': '1990-01-01', 'gender': 'male', 'nationality': 'Indian',
            'phone': '+91 9876543210',
            'branch': 'Kondapur Office',
            'pan_number': 'ABCDE1234F', 'aadhaar_number': '123456789012',
            'account_holder_name': 'Arjun Mehta', 'account_number': '1234567890',
            'ifsc_code': 'HDFC0001234',
        }

    def _upload_all_required_docs(self, action: HireAction):
        required_keys = DocumentTypeConfig.objects.filter(required=True).values_list('type_key', flat=True)
        for key in required_keys:
            # Content must differ per key — the real upload endpoint rejects
            # byte-identical files reused across two document types (a
            # genuine anti-mistake check). len(key) alone isn't a safe way
            # to vary the bytes: two different keys can share the same
            # length (e.g. "signed_offer_letter" and "twelfth_certificate"
            # are both 19 chars), which collided here once a new required
            # type happened to land on the same length as an existing one.
            # The key's own bytes are unique per key by definition.
            resp = self.client.post(
                reverse('hire-action-document-list', args=[action.id]),
                {'document_type': key, 'file': _png_file(f'{key}.png', _VALID_PNG + key.encode() + b'\x00' * 10)},
                format='multipart',
            )
            self.assertEqual(resp.status_code, 201, resp.data)


class Stage1CreateTests(HireWizardTestCase):
    def test_create_draft_succeeds_with_valid_payload(self):
        action = self._create_draft()
        self.assertEqual(action.status, HireAction.STATUS_DRAFT)
        self.assertEqual(action.position_id, self.position.id)

    def test_create_rejects_missing_reason(self):
        resp = self.client.post(reverse('hire-action-list'), {
            'effective_from': _tomorrow_iso(), 'position': str(self.position.id),
        }, format='json')
        self.assertEqual(resp.status_code, 400)

    def test_create_allows_past_effective_date(self):
        # A back-dated hire (joined years ago) is allowed.
        resp = self.client.post(reverse('hire-action-list'), {
            'reason': 'new_position', 'effective_from': '2020-01-01', 'position': str(self.position.id),
        }, format='json')
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(str(resp.data['data']['effective_from']), '2020-01-01')

    def test_create_rejects_absurdly_old_effective_date(self):
        resp = self.client.post(reverse('hire-action-list'), {
            'reason': 'new_position', 'effective_from': '1899-01-01', 'position': str(self.position.id),
        }, format='json')
        self.assertEqual(resp.status_code, 400)

    def test_create_rejects_unknown_position(self):
        resp = self.client.post(reverse('hire-action-list'), {
            'reason': 'new_position', 'effective_from': _tomorrow_iso(),
            'position': '00000000-0000-0000-0000-000000000000',
        }, format='json')
        self.assertEqual(resp.status_code, 400)

    def test_create_denied_without_permission(self):
        no_perm_user = make_user('noperm@test.com', role=self.plain_role, password='TestPass123!')
        self.client.force_authenticate(user=no_perm_user)
        resp = self.client.post(reverse('hire-action-list'), {
            'reason': 'new_position', 'effective_from': _tomorrow_iso(), 'position': str(self.position.id),
        }, format='json')
        self.assertEqual(resp.status_code, 403)


class EmploymentTypeReservationTests(HireWizardTestCase):
    def test_setting_employment_type_reserves_employee_number(self):
        action = self._create_draft()
        action = self._set_employment_type(action, 'Permanent')
        self.assertTrue(action.reserved_employee_id)

    def test_employment_type_can_be_corrected_before_completion(self):
        # QA report #32 — employment type used to lock permanently after
        # the first selection, with no way to fix a typo/misclick short of
        # discarding the whole draft. Re-selecting now re-reserves a number
        # against the new type's own series (the old number is simply left
        # unused, not reused — see the PATCH handler's own comment).
        # get_or_create rather than a plain get() — some test runs flush
        # rows seeded by data migrations (e.g. a preceding TransactionTestCase),
        # same reasoning as every production call site here that never
        # assumes a series row already exists.
        permanent_before = EmployeeCodeSeries.objects.get_or_create(
            employment_type='Permanent', defaults={'range_start': 10000000, 'range_end': 19999999, 'next_sequence': 10000001},
        )[0].next_sequence
        contract_before = EmployeeCodeSeries.objects.get_or_create(
            employment_type='Contract', defaults={'range_start': 20000000, 'range_end': 29999999, 'next_sequence': 20000001},
        )[0].next_sequence

        action = self._create_draft()
        action = self._set_employment_type(action, 'Permanent')
        first_id = action.reserved_employee_id

        resp = self._patch(action, {'employment_type': 'Contract'})
        self.assertEqual(resp.status_code, 200, resp.data)
        action.refresh_from_db()
        self.assertEqual(action.employment_type, 'Contract')
        self.assertTrue(action.reserved_employee_id)
        # Each employment type has its own independent, disjoint numeric
        # range, so re-selecting Contract reserves from ITS OWN series —
        # what matters is that each series advanced by exactly one (its own
        # new reservation), not that the Permanent series was rolled back.
        contract_series = EmployeeCodeSeries.objects.get(employment_type='Contract')
        self.assertEqual(contract_series.next_sequence, contract_before + 1)
        permanent_series = EmployeeCodeSeries.objects.get(employment_type='Permanent')
        self.assertEqual(permanent_series.next_sequence, permanent_before + 1)
        self.assertTrue(first_id)

    def test_reserved_number_taken_meanwhile_is_replaced_not_duplicated(self):
        action = self._set_employment_type(self._create_draft(), 'Permanent')
        taken = action.reserved_employee_id
        make_user('took-the-number@test.com', employee_type='Permanent', employee_id=taken)

        resp = self._complete(action)
        self.assertEqual(resp.status_code, 400, resp.data)
        action.refresh_from_db()
        self.assertNotEqual(action.reserved_employee_id, taken)
        self.assertIn(action.reserved_employee_id, resp.data['message'])
        self.assertEqual(action.status, HireAction.STATUS_DRAFT)


class DocumentUploadTests(HireWizardTestCase):
    def setUp(self):
        super().setUp()
        self.action = self._create_draft()

    def test_valid_upload_succeeds(self):
        resp = self.client.post(
            reverse('hire-action-document-list', args=[self.action.id]),
            {'document_type': 'pan_card', 'file': _png_file('pan.png')},
            format='multipart',
        )
        self.assertEqual(resp.status_code, 201, resp.data)
        self.assertEqual(HireActionDocument.objects.filter(hire_action=self.action).count(), 1)

    def test_upload_rejects_file_below_minimum_size(self):
        tiny = SimpleUploadedFile('tiny.png', b'\x89PNG\r\n\x1a\n' + b'x' * 10, content_type='image/png')
        resp = self.client.post(
            reverse('hire-action-document-list', args=[self.action.id]),
            {'document_type': 'pan_card', 'file': tiny}, format='multipart',
        )
        self.assertEqual(resp.status_code, 400)

    def test_upload_rejects_oversized_file(self):
        big = SimpleUploadedFile('big.png', _VALID_PNG[:8] + b'\x00' * (6 * 1024 * 1024), content_type='image/png')
        resp = self.client.post(
            reverse('hire-action-document-list', args=[self.action.id]),
            {'document_type': 'pan_card', 'file': big}, format='multipart',
        )
        self.assertEqual(resp.status_code, 400)

    def test_upload_rejects_disguised_non_image_as_image(self):
        fake = SimpleUploadedFile('fake.png', b'not actually a png' * 200, content_type='image/png')
        resp = self.client.post(
            reverse('hire-action-document-list', args=[self.action.id]),
            {'document_type': 'pan_card', 'file': fake}, format='multipart',
        )
        self.assertEqual(resp.status_code, 400)

    def test_upload_rejects_unknown_document_type(self):
        resp = self.client.post(
            reverse('hire-action-document-list', args=[self.action.id]),
            {'document_type': 'not_a_real_type', 'file': _png_file('x.png')}, format='multipart',
        )
        self.assertEqual(resp.status_code, 400)

    def test_same_file_rejected_across_two_different_types(self):
        resp1 = self.client.post(
            reverse('hire-action-document-list', args=[self.action.id]),
            {'document_type': 'pan_card', 'file': _png_file('pan.png')}, format='multipart',
        )
        self.assertEqual(resp1.status_code, 201)
        resp2 = self.client.post(
            reverse('hire-action-document-list', args=[self.action.id]),
            {'document_type': 'aadhaar_card', 'file': _png_file('aadhaar.png')}, format='multipart',
        )
        self.assertEqual(resp2.status_code, 400)
        self.assertIn('already uploaded', resp2.data['message'].lower())

    def test_reupload_same_type_replaces_previous_file(self):
        first = self.client.post(
            reverse('hire-action-document-list', args=[self.action.id]),
            {'document_type': 'pan_card', 'file': _png_file('pan1.png', _VALID_PNG)},
            format='multipart',
        )
        second_bytes = _VALID_PNG + b'\x01'
        second = self.client.post(
            reverse('hire-action-document-list', args=[self.action.id]),
            {'document_type': 'pan_card', 'file': _png_file('pan2.png', second_bytes)},
            format='multipart',
        )
        self.assertEqual(second.status_code, 201, second.data)
        docs = HireActionDocument.objects.filter(hire_action=self.action, document_type='pan_card')
        self.assertEqual(docs.count(), 1)
        self.assertEqual(docs.first().file_name, 'pan2.png')

    def test_per_entry_certificates_are_independent(self):
        cert_a = self.client.post(
            reverse('hire-action-document-list', args=[self.action.id]),
            {'document_type': 'degree_certificate', 'entry_ref': 'temp-1', 'file': _png_file('a.png', _VALID_PNG + b'\x01')},
            format='multipart',
        )
        cert_b = self.client.post(
            reverse('hire-action-document-list', args=[self.action.id]),
            {'document_type': 'degree_certificate', 'entry_ref': 'temp-2', 'file': _png_file('b.png', _VALID_PNG + b'\x02')},
            format='multipart',
        )
        self.assertEqual(cert_a.status_code, 201, cert_a.data)
        self.assertEqual(cert_b.status_code, 201, cert_b.data)
        self.assertEqual(
            HireActionDocument.objects.filter(hire_action=self.action, document_type='degree_certificate').count(), 2,
        )
        # Replacing entry temp-1's certificate must not touch temp-2's.
        replace_a = self.client.post(
            reverse('hire-action-document-list', args=[self.action.id]),
            {'document_type': 'degree_certificate', 'entry_ref': 'temp-1', 'file': _png_file('a2.png', _VALID_PNG + b'\x03')},
            format='multipart',
        )
        self.assertEqual(replace_a.status_code, 201, replace_a.data)
        remaining_refs = set(
            HireActionDocument.objects.filter(hire_action=self.action, document_type='degree_certificate')
            .values_list('entry_ref', flat=True),
        )
        self.assertEqual(remaining_refs, {'temp-1', 'temp-2'})

    def test_delete_removes_document(self):
        resp = self.client.post(
            reverse('hire-action-document-list', args=[self.action.id]),
            {'document_type': 'pan_card', 'file': _png_file('pan.png')}, format='multipart',
        )
        doc_id = resp.data['data']['id']
        del_resp = self.client.delete(reverse('hire-action-document-detail', args=[self.action.id, doc_id]))
        self.assertEqual(del_resp.status_code, 200)
        self.assertFalse(HireActionDocument.objects.filter(pk=doc_id).exists())

    def test_view_link_streams_the_file(self):
        # file_url (the wizard's "View" link) points at the detail URL — it used to answer 405 to GET.
        resp = self.client.post(
            reverse('hire-action-document-list', args=[self.action.id]),
            {'document_type': 'pan_card', 'file': _png_file('pan.png')}, format='multipart',
        )
        doc_id = resp.data['data']['id']
        self.assertTrue(resp.data['data']['file_url'].endswith(f'/documents/{doc_id}/'))
        remote = type('Remote', (), {
            'headers': {'content-type': 'image/png'},
            'raise_for_status': lambda self: None,
            'iter_content': lambda self, chunk_size: iter([_VALID_PNG]),
        })()
        with patch.object(ImageKitStorage, 'url', return_value='https://storage.test/pan.png'), \
                patch('apps.accounts.views_hire.http_req.get', return_value=remote):
            view_resp = self.client.get(reverse('hire-action-document-detail', args=[self.action.id, doc_id]))
        self.assertEqual(view_resp.status_code, 200)
        self.assertEqual(view_resp['Content-Type'], 'image/png')
        self.assertEqual(b''.join(view_resp.streaming_content), _VALID_PNG)


class HireCompletionRequiredFieldTests(HireWizardTestCase):
    """Regression tests for the "fake completion gate" bug — every one of
    these must currently return 400, not create a User."""

    def setUp(self):
        super().setUp()
        self.action = self._create_draft()
        self._set_employment_type(self.action, 'Permanent')

    def _complete_with(self, draft_overrides: dict, upload_required_docs: bool = True):
        draft = self._valid_full_draft()
        draft.update(draft_overrides)
        self._patch(self.action, draft)
        if upload_required_docs:
            self._upload_all_required_docs(self.action)
        return self._complete(self.action)

    def test_fully_valid_draft_succeeds(self):
        resp = self._complete_with({})
        self.assertEqual(resp.status_code, 201, resp.data)
        self.action.refresh_from_db()
        self.assertEqual(self.action.status, HireAction.STATUS_COMPLETED)
        self.assertIsNotNone(self.action.created_employee_id)

    def test_missing_first_name_blocks_hire(self):
        resp = self._complete_with({'first_name': ''})
        self.assertEqual(resp.status_code, 400)
        self.assertIsNone(HireAction.objects.get(pk=self.action.id).created_employee_id)

    def test_missing_date_of_birth_blocks_hire(self):
        resp = self._complete_with({'date_of_birth': ''})
        self.assertEqual(resp.status_code, 400)

    def test_missing_gender_blocks_hire(self):
        resp = self._complete_with({'gender': ''})
        self.assertEqual(resp.status_code, 400)

    def test_missing_phone_blocks_hire(self):
        resp = self._complete_with({'phone': ''})
        self.assertEqual(resp.status_code, 400)

    def test_missing_pan_blocks_hire(self):
        resp = self._complete_with({'pan_number': ''})
        self.assertEqual(resp.status_code, 400)

    def test_malformed_pan_blocks_hire(self):
        resp = self._complete_with({'pan_number': 'NOTAPAN'})
        self.assertEqual(resp.status_code, 400)

    def test_short_aadhaar_blocks_hire(self):
        resp = self._complete_with({'aadhaar_number': '123'})
        self.assertEqual(resp.status_code, 400)

    def test_missing_bank_account_blocks_hire(self):
        resp = self._complete_with({'account_number': ''})
        self.assertEqual(resp.status_code, 400)

    def test_malformed_ifsc_blocks_hire(self):
        resp = self._complete_with({'ifsc_code': 'BADCODE'})
        self.assertEqual(resp.status_code, 400)

    def test_missing_required_documents_blocks_hire(self):
        resp = self._complete_with({}, upload_required_docs=False)
        self.assertEqual(resp.status_code, 400)
        self.assertIn('pan card', resp.data['message'].lower())

    def test_hire_completes_with_only_the_five_required_documents(self):
        """Cancelled Cheque and Signed Offer Letter are optional (migrations 0219 and 0222): the hire must not be refused
        for lacking them, and the message for a missing required one must not ask for them."""
        from apps.accounts.models import EmployeeDocument
        resp = self._complete_with({})
        self.assertEqual(resp.status_code, 201, resp.data)
        # On completion the temporary uploads are copied onto the real employee and cleaned up, so the employee's own
        # documents are what show which ones the hire went through with.
        stored = set(EmployeeDocument.objects.filter(user_id=resp.data['data']['created_employee']).values_list('document_type', flat=True))
        self.assertEqual(
            stored, {'pan_card', 'aadhaar_card', 'tenth_certificate', 'twelfth_certificate', 'degree_certificate'},
        )
        self.assertNotIn('cancelled_cheque', stored)
        self.assertNotIn('signed_offer_letter', stored)

    def test_the_refusal_for_missing_documents_does_not_ask_for_the_optional_ones(self):
        resp = self._complete_with({}, upload_required_docs=False)
        self.assertEqual(resp.status_code, 400)
        message = resp.data['message'].lower()
        self.assertNotIn('cancelled cheque', message)
        self.assertNotIn('signed offer letter', message)

    def test_negative_ctc_blocks_hire(self):
        resp = self._complete_with({'annual_ctc': '-50000'})
        self.assertEqual(resp.status_code, 400)

    def test_zero_ctc_blocks_hire(self):
        resp = self._complete_with({'annual_ctc': '0'})
        self.assertEqual(resp.status_code, 400)

    def test_blank_ctc_is_allowed(self):
        # CTC is genuinely optional at hire time — only rejected when
        # present and invalid, never required outright.
        resp = self._complete_with({'annual_ctc': ''})
        self.assertEqual(resp.status_code, 201, resp.data)

    def test_positive_ctc_completes_and_creates_salary_config(self):
        # Regression: _assign_salary_and_tax() used to pass draft_data's
        # annual_ctc straight through as a plain str into
        # EmployeeSalaryConfig.objects.create() instead of casting it to
        # Decimal — the in-memory instance was still that str the moment
        # post_save fired, which crashed
        # notifications.signals._on_salary_config_created's f'{...:,.0f}'
        # format spec with "Unknown format code 'f' for object of type
        # 'str'", a 500 on every hire completion that actually set a CTC.
        # None of the other CTC tests above exercise this — they use
        # negative/zero/blank values, all of which skip the create() call
        # entirely.
        from apps.payroll.models import EmployeeSalaryConfig
        resp = self._complete_with({'annual_ctc': '600000'})
        self.assertEqual(resp.status_code, 201, resp.data)
        config = EmployeeSalaryConfig.objects.get(employee_id=resp.data['data']['created_employee'])
        self.assertEqual(config.annual_ctc, 600000)

    def test_nominee_shares_over_100_percent_blocks_hire(self):
        resp = self._complete_with({
            'family_entries': _TWO_PARENTS,
            'nominee_entries': [
                {'family_member': 'f1', 'scheme': 'epf_eps', 'share_percentage': 60},
                {'family_member': 'f2', 'scheme': 'epf_eps', 'share_percentage': 60},
            ],
        })
        self.assertEqual(resp.status_code, 400)
        self.assertIn('100%', resp.data['message'])

    def test_nominee_shares_exactly_100_percent_allowed(self):
        resp = self._complete_with({
            'family_entries': _TWO_PARENTS,
            'nominee_entries': [
                {'family_member': 'f1', 'scheme': 'epf_eps', 'share_percentage': 60},
                {'family_member': 'f2', 'scheme': 'epf_eps', 'share_percentage': 40},
            ],
        })
        self.assertEqual(resp.status_code, 201, resp.data)
        saved = EPFNominee.objects.filter(employee_id=resp.data['data']['created_employee'])
        self.assertEqual(sorted(saved.values_list('family_member__name', 'share_percentage')), [('Ravi Mehta', 60), ('Sita Mehta', 40)])

    def test_nominee_shares_below_100_percent_block_hire_and_say_what_is_left(self):
        resp = self._complete_with({
            'family_entries': _TWO_PARENTS,
            'nominee_entries': [{'family_member': 'f1', 'scheme': 'both', 'share_percentage': '70'}],
        })
        self.assertEqual(resp.status_code, 400)
        self.assertIn('30% is still to be given', resp.data['message'])

    def test_a_nominee_without_a_family_member_blocks_hire(self):
        resp = self._complete_with({'nominee_entries': [{'scheme': 'both', 'share_percentage': 100}]})
        self.assertEqual(resp.status_code, 400)
        self.assertIn('family member', resp.data['message'])

    def test_completing_without_employment_type_blocks_hire(self):
        fresh = self._create_draft()  # employment_type never set
        draft = self._valid_full_draft()
        self._patch(fresh, draft)
        self._upload_all_required_docs(fresh)
        resp = self._complete(fresh)
        self.assertEqual(resp.status_code, 400)

    def test_already_completed_action_cannot_be_completed_again(self):
        first = self._complete_with({})
        self.assertEqual(first.status_code, 201)
        second = self._complete(self.action)
        self.assertEqual(second.status_code, 404)

    def test_duplicate_email_blocks_hire(self):
        make_user('arjun.mehta@test.com', role=self.plain_role, password='TestPass123!')
        # UAT-010: flagged as soon as the email is entered (every Next) but the draft is still SAVED, so a duplicate can never
        # lock a draft; completing the hire is what refuses it (tests_hire_draft_autosave has the full save/complete contract).
        saved = self._patch(self.action, {'email': 'arjun.mehta@test.com'})
        self.assertEqual(saved.status_code, 200, saved.data)
        self.assertEqual(saved.data['data']['warnings'][0]['severity'], 'error')
        self.assertIn('already belongs to', saved.data['data']['warnings'][0]['message'])
        resp = self._complete_with({})  # full valid draft carrying that same email
        self.assertEqual(resp.status_code, 400)
        self.assertIn('already belongs to', resp.data['message'])

    def test_full_access_position_cannot_be_filled_via_hire(self):
        PositionPermission.objects.create(position=self.position, permission=make_permission('settings.edit'))
        resp = self._complete_with({})
        self.assertEqual(resp.status_code, 400)


class HireCompletionSideEffectTests(HireWizardTestCase):
    """Once a hire genuinely succeeds, confirm the follow-on effects the
    wizard promises actually happened — not just a 201 status code."""

    def setUp(self):
        super().setUp()
        self.action = self._create_draft()
        self._set_employment_type(self.action, 'Permanent')
        draft = self._valid_full_draft()
        self._patch(self.action, draft)
        self._upload_all_required_docs(self.action)

    def test_documents_are_copied_to_real_employee_and_cleaned_up(self):
        resp = self._complete(self.action)
        self.assertEqual(resp.status_code, 201, resp.data)
        self.action.refresh_from_db()
        employee = self.action.created_employee
        from apps.accounts.models import EmployeeDocument
        self.assertTrue(EmployeeDocument.objects.filter(user=employee).exists())
        # Temporary hire-action-scoped rows are gone once copied.
        self.assertFalse(HireActionDocument.objects.filter(hire_action=self.action).exists())

    def test_documents_attached_by_hr_at_hire_are_recorded_as_verified(self):
        resp = self._complete(self.action)
        self.assertEqual(resp.status_code, 201, resp.data)
        self.action.refresh_from_db()
        from apps.accounts.models import EmployeeDocument
        documents = EmployeeDocument.objects.filter(user=self.action.created_employee)
        self.assertTrue(documents.exists())
        for document in documents:
            self.assertEqual(document.verification_status, EmployeeDocument.VERIFICATION_VERIFIED)
            self.assertIsNotNone(document.verified_by_id)
            self.assertIsNotNone(document.verified_at)

    def test_back_dated_hire_completes_and_keeps_the_past_joining_date(self):
        # A hire dated two years and three months ago must complete and carry that date everywhere it is written.
        from apps.accounts.models import Placement
        past = datetime.date.today() - datetime.timedelta(days=2 * 365 + 90)
        action = self._create_draft(effective_from=past.isoformat(), position=str(self._second_position().id))
        self._set_employment_type(action, 'Permanent')
        draft = self._valid_full_draft()
        draft.update({
            'email': 'backdated@test.com', 'phone': '+91 9123456780', 'pan_number': 'ZYXWV9876K',
            'aadhaar_number': '210987654321', 'account_number': '9876543210',
        })
        self._patch(action, draft)
        self._upload_all_required_docs(action)
        resp = self._complete(action)
        self.assertEqual(resp.status_code, 201, resp.data)
        action.refresh_from_db()
        employee = action.created_employee
        self.assertEqual(employee.date_of_joining, past)
        placement = Placement.objects.get(employee=employee)
        self.assertEqual(placement.effective_from, past)
        self.assertIsNone(placement.effective_to)

    def test_back_dated_hire_onto_a_seat_someone_else_took_later_is_refused_cleanly(self):
        # Seat already held by someone who started AFTER the back-dated date: must be a clear 400, never a 500 or bad data.
        from apps.accounts.models import User
        from apps.accounts.services_placement import assign_position
        seat = self._second_position()
        holder = make_user('holder@test.com', role=self.plain_role, password='TestPass123!')
        assign_position(holder, seat, effective_from=datetime.date.today() - datetime.timedelta(days=30))
        past = datetime.date.today() - datetime.timedelta(days=400)
        action = self._create_draft(effective_from=past.isoformat(), position=str(seat.id))
        self._set_employment_type(action, 'Permanent')
        draft = self._valid_full_draft()
        draft.update({'email': 'late@test.com', 'phone': '+91 9123456781', 'pan_number': 'QRSTU1234P',
                      'aadhaar_number': '312987654321', 'account_number': '5555500000'})
        self._patch(action, draft)
        self._upload_all_required_docs(action)
        before = User.objects.count()
        resp = self._complete(action)
        self.assertIn(resp.status_code, (400, 409))
        self.assertEqual(User.objects.count(), before)

    def _second_position(self):
        return Position.objects.create(org_unit=self.unit, title='Back-dated Engineer', grade='L2')

    def test_created_employee_has_reserved_employee_id(self):
        resp = self._complete(self.action)
        self.assertEqual(resp.status_code, 201, resp.data)
        self.action.refresh_from_db()
        self.assertEqual(self.action.created_employee.employee_id, self.action.reserved_employee_id)

    def test_new_hire_is_never_flagged_as_having_assessments_pending(self):
        # Assessments are opt-in: nothing is assigned on hire, so nothing may be flagged as waiting.
        from apps.accounts.models import User
        from apps.assessments.models import CandidateAssignment
        resp = self._complete(self.action)
        self.assertEqual(resp.status_code, 201, resp.data)
        self.action.refresh_from_db()
        employee = self.action.created_employee
        self.assertFalse(CandidateAssignment.objects.filter(employee=employee).exists())
        self.assertEqual(employee.assessment_status, User.ASSESSMENT_COMPLETE)

    def test_education_and_experience_populate_the_profile_summary_fields(self):
        # UAT-022 — _apply_wizard_records() created EducationRecord/
        # WorkExperienceRecord rows directly without ever calling
        # sync_legacy_education_experience_fields(), so the Profile &
        # Experience tab (which reads the flat EmployeeProfile summary
        # fields, not these tables) stayed blank for every Hire Wizard
        # employee even though the Edit-record modal (reads the tables
        # directly) showed the data correctly.
        self._patch(self.action, {
            'education_entries': [{
                'level': 'bachelors', 'institution': 'UAT Institute of Technology',
                'specialization': 'Computer Science', 'percentage': '8.5',
                'start_date': '2013-06-01', 'end_date': '2017-05-31',
            }],
            'experience_entries': [{
                'previous_employer': 'Acme Corp', 'previous_designation': 'Analyst',
                'start_date': '2017-06-01', 'end_date': '2020-01-01',
                'leaving_reason': 'Better opportunity',
            }],
        })
        resp = self._complete(self.action)
        self.assertEqual(resp.status_code, 201, resp.data)
        self.action.refresh_from_db()
        employee = self.action.created_employee
        profile = employee.profile
        self.assertIn('UAT Institute of Technology', profile.institution)
        self.assertEqual(profile.specialization, 'Computer Science')
        self.assertEqual(profile.year_of_passing, 2017)
        self.assertEqual(profile.previous_employer, 'Acme Corp')
        self.assertEqual(profile.previous_designation, 'Analyst')
        self.assertGreater(profile.total_experience_years, 0)


class HireActionEmailValidationTests(HireWizardTestCase):
    """QA report #31 — 'bad-email' was accepted and saved via a direct PATCH
    to the draft, bypassing the wizard's own client-side EMAIL_RE check.
    Server-side format validation on every email-shaped draft_data field."""

    def setUp(self):
        super().setUp()
        self.action = self._create_draft()

    def test_invalid_work_email_rejected(self):
        resp = self._patch(self.action, {'work_email': 'bad-email'})
        self.assertEqual(resp.status_code, 400, resp.data)
        self.action.refresh_from_db()
        self.assertNotIn('work_email', self.action.draft_data)

    def test_invalid_personal_email_rejected(self):
        resp = self._patch(self.action, {'email': 'not-an-email'})
        self.assertEqual(resp.status_code, 400, resp.data)

    def test_valid_work_email_accepted(self):
        resp = self._patch(self.action, {'work_email': 'new.hire@company.example'})
        self.assertEqual(resp.status_code, 200, resp.data)
        self.action.refresh_from_db()
        self.assertEqual(self.action.draft_data['work_email'], 'new.hire@company.example')


class HireCompletionOnboardingStatusTests(HireWizardTestCase):
    """The Hire wizard collects every field onboarding would ask for
    (personal, statutory, documents, family) directly from HR -- unlike a
    candidate converted from the recruitment pipeline, there's nothing left
    for this employee to self-report. They must not be routed into the
    self-service onboarding wizard on first login."""

    def test_hired_employee_has_onboarding_already_complete(self):
        action = self._create_draft()
        self._set_employment_type(action, 'Permanent')
        draft = self._valid_full_draft()
        self._patch(action, draft)
        self._upload_all_required_docs(action)
        resp = self._complete(action)
        self.assertEqual(resp.status_code, 201, resp.data)

        from apps.accounts.models import User
        employee = User.objects.get(pk=resp.data['data']['created_employee'])
        self.assertEqual(employee.onboarding_status, User.ONBOARDING_COMPLETE)
        self.assertFalse(employee.requires_self_service_onboarding)
        from apps.accounts.views.shared import _employee_dict
        # Nothing left to self-report, but the person only becomes Active after setting a password and logging in once.
        self.assertTrue(employee.activation_pending)
        # Data-complete (onboarding_status) is not the same as account-
        # activated (account_activated_at) — this employee's data entry is
        # done, but they haven't logged in / set a password yet, so the
        # directory still shows them as Onboarding, not Active (see
        # tests_onboarding_activation.py for the activation-trigger tests).
        self.assertEqual(_employee_dict(employee)['status'], 'onboarding')
        self.assertFalse(_employee_dict(employee)['needs_onboarding_data'])
