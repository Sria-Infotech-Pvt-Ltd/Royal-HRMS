"""verify_approved_onboarding_documents only touches Pending documents of already-approved employees."""
from django.core.management import call_command
from django.test import TestCase

from apps.accounts.factories import make_user
from apps.accounts.models import EmployeeDocument, User


class _Sink:
    def write(self, *_):
        pass

    def flush(self):
        pass


def add(user, doc_type, status):
    return EmployeeDocument.objects.create(user=user, document_type=doc_type, file=f'tests/{doc_type}.pdf', file_name=f'{doc_type}.pdf',
                                           file_size=1, verification_status=status)


class VerifyApprovedDocumentsTests(TestCase):
    def setUp(self):
        self.approved = make_user('va.approved@example.com', employee_id='VA01')
        User.objects.filter(pk=self.approved.pk).update(onboarding_status=User.ONBOARDING_COMPLETE)
        self.waiting = make_user('va.waiting@example.com', employee_id='VA02')
        User.objects.filter(pk=self.waiting.pk).update(onboarding_status=User.ONBOARDING_SUBMITTED)
        self.leftover = add(self.approved, 'address_proof', EmployeeDocument.VERIFICATION_PENDING)
        self.flagged = add(self.approved, 'pan_card', EmployeeDocument.VERIFICATION_NEEDS_CORRECTION)
        self.not_yet = add(self.waiting, 'address_proof', EmployeeDocument.VERIFICATION_PENDING)

    def status(self, doc):
        doc.refresh_from_db()
        return doc.verification_status

    def test_without_apply_nothing_changes(self):
        call_command('verify_approved_onboarding_documents', stdout=_Sink())
        self.assertEqual(self.status(self.leftover), EmployeeDocument.VERIFICATION_PENDING)

    def test_apply_verifies_only_pending_documents_of_approved_employees(self):
        call_command('verify_approved_onboarding_documents', '--apply', stdout=_Sink())
        self.assertEqual(self.status(self.leftover), EmployeeDocument.VERIFICATION_VERIFIED)
        self.assertEqual(self.status(self.flagged), EmployeeDocument.VERIFICATION_NEEDS_CORRECTION)
        self.assertEqual(self.status(self.not_yet), EmployeeDocument.VERIFICATION_PENDING)
