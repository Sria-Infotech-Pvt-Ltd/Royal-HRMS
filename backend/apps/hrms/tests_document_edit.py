"""An employee corrects their own documents until HR has verified them (services_document_edit)."""
from __future__ import annotations

import datetime
from unittest.mock import patch

from django.core.cache import cache
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import AuditLog, EmployeeDocument, User
from apps.hrms.models import EMP_DOC_PENDING, EMP_DOC_REJECTED, EMP_DOC_TAX_PROOF, EMP_DOC_VERIFIED, EmployeeDocumentSubmission
from core.storage import AuthenticatedImageKitStorage

PDF = b'%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF'


def pdf(name='new.pdf', content=PDF, content_type='application/pdf') -> SimpleUploadedFile:
    return SimpleUploadedFile(name, content, content_type=content_type)


class DocumentEditFixtures(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        role = make_role('doc_edit_emp', permission_codenames=[])
        self.owner = make_user('doc-owner@test.com', role=role, employee_id='DOC001', onboarding_status=User.ONBOARDING_COMPLETE)
        self.other = make_user('doc-other@test.com', role=role, employee_id='DOC002', onboarding_status=User.ONBOARDING_COMPLETE)
        self.hr = make_user('doc-hr@test.com', role=make_role('doc_edit_hr', permission_codenames=['employees.edit', 'employees.view']),
                            employee_id='DOC003', onboarding_status=User.ONBOARDING_COMPLETE)

    def _patch(self, url, user=None, **values):
        self.client.force_authenticate(user=user or self.owner)
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.patch(url, values, format='multipart')


class SubmissionEditTests(DocumentEditFixtures):
    def _document(self, **extra) -> EmployeeDocumentSubmission:
        values = {'category': 'other', 'file_name': 'old.pdf', 'expiry_date': datetime.date(2027, 5, 1), 'status': EMP_DOC_REJECTED, **extra}
        document = EmployeeDocumentSubmission.objects.create(employee=self.owner, reviewed_by=self.hr, **values)
        document.file.save('old.pdf', ContentFile(PDF), save=True)
        self.url = reverse('employee-document-submission-detail', args=[document.pk])
        return document

    def test_category_and_expiry_date_are_changed_and_hr_checks_again(self):
        document = self._document()
        response = self._patch(self.url, category='identity', expiry_date='2028-01-31')
        self.assertEqual(response.status_code, 200, response.data)
        document.refresh_from_db()
        self.assertEqual((document.category, document.expiry_date, document.file_name), ('identity', datetime.date(2028, 1, 31), 'old.pdf'))
        self.assertEqual((document.status, document.reviewed_by, document.reviewed_at), (EMP_DOC_PENDING, None, None))

    def test_an_empty_expiry_date_means_it_has_none(self):
        document = self._document()
        self.assertEqual(self._patch(self.url, expiry_date='').status_code, 200)
        document.refresh_from_db()
        self.assertIsNone(document.expiry_date)

    def test_a_new_file_replaces_the_old_one(self):
        document = self._document()
        old_name = document.file.name
        with patch.object(AuthenticatedImageKitStorage, 'delete') as removed:
            response = self._patch(self.url, file=pdf())
        self.assertEqual(response.status_code, 200, response.data)
        document.refresh_from_db()
        self.assertEqual(document.file_name, 'new.pdf')
        self.assertNotEqual(document.file.name, old_name)
        removed.assert_called_once_with(old_name)
        entry = AuditLog.objects.get(action='document_edited')
        self.assertEqual((entry.user, entry.changes['replaced'], entry.changes['changed']), (self.owner, 'old.pdf', ['file']))

    def test_a_storage_problem_does_not_undo_the_change(self):
        document = self._document()
        with patch.object(AuthenticatedImageKitStorage, 'delete', side_effect=RuntimeError('down')):
            self.assertEqual(self._patch(self.url, file=pdf()).status_code, 200)
        document.refresh_from_db()
        self.assertEqual(document.file_name, 'new.pdf')

    def test_a_verified_document_cannot_be_changed(self):
        document = self._document(status=EMP_DOC_VERIFIED)
        response = self._patch(self.url, category='identity')
        self.assertEqual(response.status_code, 400)
        document.refresh_from_db()
        self.assertEqual((document.category, document.status), ('other', EMP_DOC_VERIFIED))

    def test_bad_files_categories_and_dates_are_refused(self):
        document = self._document()
        bad = [
            {'file': pdf('x.exe', b'MZ', 'application/x-msdownload')}, {'file': pdf('x.pdf', b'<html></html>')},
            {'file': pdf('big.pdf', PDF + b'0' * (5 * 1024 * 1024))}, {'category': 'nonsense'}, {'expiry_date': '31-01-2028'},
        ]
        for values in bad:
            with self.subTest(list(values)):
                self.assertEqual(self._patch(self.url, **values).status_code, 400)
        document.refresh_from_db()
        self.assertEqual((document.file_name, document.status), ('old.pdf', EMP_DOC_REJECTED))

    def test_proof_of_a_tax_declaration_keeps_its_category(self):
        document = self._document(category=EMP_DOC_TAX_PROOF, tax_item='HRA')
        self.assertEqual(self._patch(self.url, category='other').status_code, 400)
        self.assertEqual(self._patch(self.url, reference_number=' R-77 ').status_code, 200)
        document.refresh_from_db()
        self.assertEqual((document.category, document.reference_number), (EMP_DOC_TAX_PROOF, 'R-77'))

    def test_nothing_else_can_be_changed(self):
        document = self._document()
        self.assertEqual(self._patch(self.url, status='verified', employee=str(self.other.pk)).status_code, 400)
        document.refresh_from_db()
        self.assertEqual((document.status, document.employee), (EMP_DOC_REJECTED, self.owner))

    def test_other_people_do_not_even_learn_that_it_exists(self):
        self._document()
        for user in (self.other, self.hr):
            with self.subTest(user.email):
                self.assertEqual(self._patch(self.url, user=user, category='identity').status_code, 404)
        self.client.force_authenticate(user=None)
        self.assertEqual(self.client.patch(self.url, {'category': 'identity'}, format='multipart').status_code, 401)


class OnboardingDocumentReplaceTests(DocumentEditFixtures):
    def _document(self, **extra) -> EmployeeDocument:
        document = EmployeeDocument(
            user=self.owner, document_type='cancelled_cheque', file_name='old.pdf', file_size=10,
            **{'verification_status': 'needs_correction', 'verification_note': 'Not readable', **extra},
        )
        document.file.save('old.pdf', ContentFile(PDF), save=True)
        self.url = reverse('my-onboarding-document', args=[document.pk])
        return document

    def test_the_new_file_takes_the_place_of_the_old_one_and_waits_for_hr(self):
        old = self._document()
        old_name = old.file.name
        with patch.object(AuthenticatedImageKitStorage, 'delete') as removed:
            response = self._patch(self.url, file=pdf())
        self.assertEqual(response.status_code, 200, response.data)
        document = EmployeeDocument.objects.get(user=self.owner)
        self.assertNotEqual(document.pk, old.pk)
        self.assertEqual((document.document_type, document.file_name), ('cancelled_cheque', 'new.pdf'))
        self.assertEqual((document.verification_status, document.verification_note), ('pending', ''))
        removed.assert_called_once_with(old_name)
        self.assertEqual(response.data['data']['id'], f'onb-{document.pk}')
        entry = AuditLog.objects.get(action='document_replaced')
        self.assertEqual((entry.user, entry.changes['replaced'][0]['file_name']), (self.owner, 'old.pdf'))

    def test_a_verified_document_and_a_missing_or_bad_file_are_refused(self):
        self._document(verification_status='verified')
        self.assertEqual(self._patch(self.url, file=pdf()).status_code, 400)
        EmployeeDocument.objects.update(verification_status='pending')
        self.assertEqual(self._patch(self.url).status_code, 400)
        self.assertEqual(self._patch(self.url, file=pdf('x.pdf', b'not a pdf')).status_code, 400)
        self.assertEqual(EmployeeDocument.objects.get().file_name, 'old.pdf')

    def test_the_older_upload_does_not_replace_a_verified_document_either(self):
        self._document(verification_status='verified')
        url = f'/api/employees/{self.owner.employee_id}/documents/'
        self.client.force_authenticate(user=self.owner)
        response = self.client.post(url, {'document_type': 'cancelled_cheque', 'file': pdf()}, format='multipart')
        self.assertEqual(response.status_code, 409, response.data)
        self.assertEqual(EmployeeDocument.objects.get().file_name, 'old.pdf')
        EmployeeDocument.objects.update(verification_status='pending')
        self.assertEqual(self.client.post(url, {'document_type': 'cancelled_cheque', 'file': pdf()}, format='multipart').status_code, 201)

    def test_only_the_owner_after_onboarding(self):
        self._document()
        for user in (self.other, self.hr):
            with self.subTest(user.email):
                self.assertEqual(self._patch(self.url, user=user, file=pdf()).status_code, 404)
        User.objects.filter(pk=self.owner.pk).update(onboarding_status=User.ONBOARDING_SUBMITTED, requires_self_service_onboarding=True)
        self.assertEqual(self._patch(self.url, user=User.objects.get(pk=self.owner.pk), file=pdf()).status_code, 403)
        self.client.force_authenticate(user=None)
        self.assertEqual(self.client.patch(self.url, {'file': pdf()}, format='multipart').status_code, 401)
        self.assertEqual(EmployeeDocument.objects.get().file_name, 'old.pdf')
