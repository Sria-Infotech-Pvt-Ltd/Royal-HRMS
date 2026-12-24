"""Phase 1 remediation HRM-08: onboarding approval needs verified required documents (08a) and cannot be self-approved (08b).

Before the fix HR could approve with required documents missing or still unreviewed, and an approver who was themselves in
the Submitted state could approve their own onboarding.
"""
from datetime import date

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user, verify_required_documents
from apps.accounts.models import EmployeeDocument, OrgUnit, Position, User
from apps.accounts.services_placement import assign_position
from core.cache_service import DocumentTypeConfigCacheService


def required_types():
    return [c.type_key for c in DocumentTypeConfigCacheService.get_all() if c.visible and c.required]


class _Fixture(TestCase):
    def setUp(self):
        cache.clear()
        self.assertTrue(required_types(), 'the seeded configuration must mark at least one document type required')
        unit = OrgUnit.objects.create(name='P1 Onboarding Unit')
        self.position = Position.objects.create(org_unit=unit, title='P1 Engineer', grade='L2')
        role = make_role('p1_onboarding_hr', permission_codenames=['onboarding.approve', 'settings.edit'])
        self.hr = make_user('p1-onb-hr@example.com', role, employee_id='P1O0')
        self.hire = self.submitted_hire('p1-onb-hire@example.com', 'P1O1')

    def submitted_hire(self, email, employee_id):
        user = make_user(email, role=make_role('p1_onboarding_employee'), full_name='P1 New Hire', employee_id=employee_id,
                         date_of_joining=date(2026, 10, 1))
        assign_position(user, self.position, effective_from=date(2026, 10, 1), created_by=self.hr)
        User.objects.filter(pk=user.pk).update(onboarding_status=User.ONBOARDING_SUBMITTED)
        user.refresh_from_db()
        return user

    def decide(self, actor, target, decision='approve'):
        client = APIClient()
        client.force_authenticate(user=actor)
        return client.post(reverse('onboarding-approve', args=[target.id]), {'decision': decision}, format='json')

    def add_document(self, user, doc_type, verification):
        return EmployeeDocument.objects.create(
            user=user, document_type=doc_type, file=f'tests/{doc_type}.pdf', file_name=f'{doc_type}.pdf', file_size=1,
            verification_status=verification)


class RequiredDocumentGateTests(_Fixture):
    def assert_refused_and_unchanged(self, response):
        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn('unverified_documents', response.data['data'])
        self.hire.refresh_from_db()
        self.assertEqual(self.hire.onboarding_status, User.ONBOARDING_SUBMITTED)

    def test_approval_is_refused_when_required_documents_were_never_uploaded(self):
        self.assert_refused_and_unchanged(self.decide(self.hr, self.hire))

    def test_approval_is_refused_when_documents_are_uploaded_but_not_reviewed(self):
        for doc_type in required_types():
            self.add_document(self.hire, doc_type, EmployeeDocument.VERIFICATION_PENDING)
        self.assert_refused_and_unchanged(self.decide(self.hr, self.hire))

    def test_approval_is_refused_when_a_document_needs_correction(self):
        for doc_type in required_types():
            self.add_document(self.hire, doc_type, EmployeeDocument.VERIFICATION_NEEDS_CORRECTION)
        self.assert_refused_and_unchanged(self.decide(self.hr, self.hire))

    def test_one_unverified_required_document_is_enough_to_refuse(self):
        types = required_types()
        for doc_type in types[:-1]:
            self.add_document(self.hire, doc_type, EmployeeDocument.VERIFICATION_VERIFIED)
        self.add_document(self.hire, types[-1], EmployeeDocument.VERIFICATION_PENDING)
        self.assert_refused_and_unchanged(self.decide(self.hr, self.hire))

    def test_approval_works_once_every_required_document_is_verified(self):
        verify_required_documents(self.hire)
        response = self.decide(self.hr, self.hire)
        self.assertEqual(response.status_code, 200, response.data)
        self.hire.refresh_from_db()
        self.assertEqual(self.hire.onboarding_status, User.ONBOARDING_COMPLETE)

    def test_approval_is_refused_while_an_optional_upload_is_still_pending(self):
        verify_required_documents(self.hire)
        optional = next(c.type_key for c in DocumentTypeConfigCacheService.get_all() if c.visible and not c.required)
        self.add_document(self.hire, optional, EmployeeDocument.VERIFICATION_PENDING)
        response = self.decide(self.hr, self.hire)
        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn('pending_documents', response.data['data'])
        self.hire.refresh_from_db()
        self.assertEqual(self.hire.onboarding_status, User.ONBOARDING_SUBMITTED)

    def test_approval_works_once_the_optional_upload_is_reviewed_too(self):
        verify_required_documents(self.hire)
        optional = next(c.type_key for c in DocumentTypeConfigCacheService.get_all() if c.visible and not c.required)
        self.add_document(self.hire, optional, EmployeeDocument.VERIFICATION_VERIFIED)
        self.assertEqual(self.decide(self.hr, self.hire).status_code, 200)

    def test_an_extra_copy_of_a_multi_file_type_must_be_reviewed_as_well(self):
        verify_required_documents(self.hire)
        multi = next(c.type_key for c in DocumentTypeConfigCacheService.get_all() if c.visible and c.required and c.allow_multiple)
        self.add_document(self.hire, multi, EmployeeDocument.VERIFICATION_PENDING)
        self.assertEqual(self.decide(self.hr, self.hire).status_code, 400)

    def test_rejection_does_not_need_verified_documents(self):
        response = self.decide(self.hr, self.hire, 'reject')
        self.assertEqual(response.status_code, 200, response.data)
        self.hire.refresh_from_db()
        self.assertEqual(self.hire.onboarding_status, User.ONBOARDING_REJECTED)


class SelfApprovalTests(_Fixture):
    """The own-onboarding rule is only reachable by someone who holds the approve permission while their own onboarding is
    still Submitted. A role-based approver does not (permissions come with completed onboarding), so a superuser is the
    realistic case; each test also asserts the rule's own message so a generic permission denial cannot satisfy it."""

    def submitted_superuser(self):
        approver = make_user('p1-onb-self@example.com', None, employee_id='P1O9', date_of_joining=date(2026, 10, 1),
                             is_superuser=True, is_staff=True)
        seat = Position.objects.create(org_unit=self.position.org_unit, title='P1 Self Approver Seat', grade='L2')
        assign_position(approver, seat, effective_from=date(2026, 10, 1), created_by=self.hr)
        User.objects.filter(pk=approver.pk).update(onboarding_status=User.ONBOARDING_SUBMITTED)
        verify_required_documents(approver)
        approver.refresh_from_db()
        return approver

    def test_an_approver_cannot_approve_their_own_onboarding(self):
        approver = self.submitted_superuser()
        response = self.decide(approver, approver)
        self.assertEqual(response.status_code, 403, response.data)
        self.assertIn('your own onboarding', response.data['message'])
        approver.refresh_from_db()
        self.assertEqual(approver.onboarding_status, User.ONBOARDING_SUBMITTED)

    def test_an_approver_cannot_reject_their_own_onboarding(self):
        approver = self.submitted_superuser()
        response = self.decide(approver, approver, 'reject')
        self.assertEqual(response.status_code, 403, response.data)
        self.assertIn('your own onboarding', response.data['message'])
        approver.refresh_from_db()
        self.assertEqual(approver.onboarding_status, User.ONBOARDING_SUBMITTED)

    def test_another_approver_can_still_approve_that_person(self):
        approver = self.submitted_superuser()
        response = self.decide(self.hr, approver)
        self.assertEqual(response.status_code, 200, response.data)

    def test_a_role_based_approver_still_in_submitted_state_is_refused_outright(self):
        role = make_role('p1_onboarding_self_role', permission_codenames=['onboarding.approve', 'settings.edit'])
        approver = make_user('p1-onb-self-role@example.com', role, employee_id='P1O7', date_of_joining=date(2026, 10, 1))
        User.objects.filter(pk=approver.pk).update(onboarding_status=User.ONBOARDING_SUBMITTED)
        verify_required_documents(approver)
        approver.refresh_from_db()
        response = self.decide(approver, approver)
        self.assertEqual(response.status_code, 403, response.data)
        approver.refresh_from_db()
        self.assertEqual(approver.onboarding_status, User.ONBOARDING_SUBMITTED)

    def test_a_user_without_the_approve_permission_is_refused(self):
        plain = make_user('p1-onb-plain@example.com', employee_id='P1O8')
        verify_required_documents(self.hire)
        self.assertEqual(self.decide(plain, self.hire).status_code, 403)
        self.hire.refresh_from_db()
        self.assertEqual(self.hire.onboarding_status, User.ONBOARDING_SUBMITTED)
