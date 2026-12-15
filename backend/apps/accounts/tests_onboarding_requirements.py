"""
Candidate onboarding requirements (apps/accounts/views.py OnboardingView and
the document endpoints): Onboarding Settings drive what is required, freshers
are exempt from previous-job requirements, the PAN number goes with the PAN
card, duplicate PANs never reveal another person to the candidate, and the
application is locked while HR reviews it. Face ID statuses are covered in
tests_onboarding_face_gate.py.
"""
from __future__ import annotations

from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import (
    PAN_ALREADY_REGISTERED_MESSAGE,
    AuditLog,
    DocumentTypeConfig,
    EmployeeDocument,
    EmployeeProfile,
    OnboardingFieldConfig,
    User,
)
from apps.accounts.serializers import EmployeeProfileSerializer
from apps.accounts.tests_onboarding_face_gate import _complete_profile, _login, _set_face_verification_mandatory

EXPERIENCE_FIELDS = ('previous_employer', 'previous_designation', 'leaving_reason')
OTHER_PAN = 'ZZZZZ9999Z'


def _doc_config(type_key, *, visible=True, required=True, label=None):
    DocumentTypeConfig.objects.update_or_create(
        type_key=type_key,
        defaults={'label': label or type_key.replace('_', ' ').title(), 'visible': visible, 'required': required},
    )
    cache.clear()


# (step, label) for the built-in fields these tests configure — created if the
# seeded rows aren't present in the test database.
FIELDS = {
    'father_name': (0, "Father's Name"),
    'total_experience_years': (1, 'Total Experience (Years)'),
    'previous_employer': (1, 'Previous Employer'),
    'previous_designation': (1, 'Previous Designation'),
    'leaving_reason': (1, 'Reason for Leaving'),
}


def _field_config(field_key, *, visible=True, required=True):
    step, label = FIELDS[field_key]
    OnboardingFieldConfig.objects.update_or_create(
        field_key=field_key,
        defaults={'step': step, 'label': label, 'visible': visible, 'required': required},
    )
    cache.clear()


def _pdf(name='doc.pdf'):
    return SimpleUploadedFile(name, b'%PDF-1.4\n%\xe2\xe3\xcf\xd3\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n',
                              content_type='application/pdf')


def _attach(user, doc_type):
    EmployeeDocument.objects.create(user=user, document_type=doc_type,
                                    file='documents/2026/01/dummy.pdf', file_name='dummy.pdf', file_size=1024)


class Base(TestCase):
    def setUp(self):
        cache.clear()
        _set_face_verification_mandatory(False)
        # Only PAN and Aadhaar are required unless a test says otherwise.
        for key in (EmployeeDocument.TYPE_DEGREE, EmployeeDocument.TYPE_EXPERIENCE, EmployeeDocument.TYPE_OTHER):
            _doc_config(key, required=False)
        _doc_config(EmployeeDocument.TYPE_PAN)
        _doc_config(EmployeeDocument.TYPE_AADHAAR)
        for key in EXPERIENCE_FIELDS + ('total_experience_years',):
            _field_config(key, required=False)

        self.user = make_user('candidate@test.com', role=None, full_name='New Candidate',
                              onboarding_status=User.ONBOARDING_DRAFT)
        self.client = APIClient()
        _login(self.client, 'candidate@test.com')
        self.profile = _complete_profile(self.user)

    def state(self):
        return self.client.get(reverse('onboarding')).data['data']

    def submit(self):
        return self.client.post(reverse('onboarding'), {}, format='json')

    def check_documents(self):
        return self.client.patch(reverse('onboarding-step', args=[4]), {}, format='json')

    def attach_required_documents(self):
        _attach(self.user, EmployeeDocument.TYPE_PAN)
        _attach(self.user, EmployeeDocument.TYPE_AADHAAR)


# ── Settings-driven requirements ────────────────────────────────────────────

class ConfiguredRequirementTests(Base):
    def test_documents_step_reports_missing_required_documents_but_not_optional_ones(self):
        resp = self.check_documents()
        self.assertEqual(resp.status_code, 422, resp.data)
        self.assertEqual(resp.data['data']['step'], 4)
        self.assertEqual(set(resp.data['data']['missing']), {'Pan Card', 'Aadhaar Card'})

        self.attach_required_documents()
        self.assertEqual(self.check_documents().status_code, 200)
        self.assertIn(4, self.state()['completed_steps'])

    def test_hidden_required_document_never_blocks(self):
        _doc_config(EmployeeDocument.TYPE_AADHAAR, visible=False, required=True)
        _attach(self.user, EmployeeDocument.TYPE_PAN)
        self.assertEqual(self.check_documents().status_code, 200)
        self.assertEqual(self.submit().status_code, 200)

    def test_submit_names_the_step_to_return_to(self):
        resp = self.submit()
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.data['data']['step'], 4)

        _field_config('father_name', required=True)
        EmployeeProfile.objects.filter(pk=self.profile.pk).update(father_name='')
        resp = self.submit()
        self.assertEqual(resp.data['data']['step'], 0)
        self.assertIn("Father's Name", resp.data['message'])

    def test_hidden_or_optional_fields_never_block_and_visible_required_ones_do(self):
        self.attach_required_documents()
        EmployeeProfile.objects.filter(pk=self.profile.pk).update(father_name='')
        _field_config('father_name', visible=False, required=True)
        self.assertEqual(self.submit().status_code, 200)

    def test_progress_comes_from_saved_data_and_survives_a_reload(self):
        self.assertEqual(self.state()['completed_steps'], [0, 1, 2, 3])
        self.attach_required_documents()
        self.assertEqual(self.state()['completed_steps'], [0, 1, 2, 3, 4])


# ── Freshers and experienced candidates ─────────────────────────────────────

class FresherTests(Base):
    def setUp(self):
        super().setUp()
        for key in EXPERIENCE_FIELDS + ('total_experience_years',):
            _field_config(key, required=True)
        _doc_config(EmployeeDocument.TYPE_EXPERIENCE, required=True)
        self.attach_required_documents()

    def _experience(self, years):
        EmployeeProfile.objects.filter(pk=self.profile.pk).update(total_experience_years=years)

    def test_fresher_is_not_asked_for_previous_job_details_or_experience_letter(self):
        self._experience(0)   # 0 years is a real answer, not a blank required field
        state = self.state()
        self.assertTrue(state['is_fresher'])
        self.assertIn(1, state['completed_steps'])
        self.assertEqual(self.check_documents().status_code, 200)
        self.assertEqual(self.submit().status_code, 200)

    def test_experienced_candidate_follows_the_configured_requirements(self):
        self._experience('2.5')
        self.assertFalse(self.state()['is_fresher'])
        resp = self.submit()
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.data['data']['step'], 1)
        for label in ('Previous Employer', 'Reason for Leaving'):
            self.assertTrue(any(label.lower() in m.lower() for m in resp.data['data']['missing']), label)

        EmployeeProfile.objects.filter(pk=self.profile.pk).update(
            previous_employer='Acme', previous_designation='Engineer', leaving_reason='Growth')
        resp = self.submit()
        self.assertEqual(resp.data['data']['step'], 4)
        self.assertIn('Experience Letter', resp.data['data']['missing'])

    def test_blank_experience_is_still_required(self):
        self._experience(None)
        self.assertFalse(self.state()['is_fresher'])
        self.assertEqual(self.submit().data['data']['step'], 1)


# ── PAN number and duplicate identities ─────────────────────────────────────

class PanTests(Base):
    def setUp(self):
        super().setUp()
        other = make_user('existing.employee@test.com', role=None, full_name='Existing Person',
                          employee_id='EMP-0042')
        EmployeeProfile.objects.create(user=other, pan_number=OTHER_PAN)
        self.other = other

    def test_duplicate_pan_message_never_reveals_the_other_person(self):
        resp = self.client.patch(reverse('onboarding-step', args=[4]), {'pan_number': OTHER_PAN}, format='json')
        self.assertEqual(resp.status_code, 409)
        self.assertEqual(resp.data['message'], PAN_ALREADY_REGISTERED_MESSAGE)
        body = str(resp.data)
        for secret in ('Existing Person', 'EMP-0042', 'existing.employee@test.com'):
            self.assertNotIn(secret, body)
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.pan_number, 'ABCDE1234F')      # unchanged
        log = AuditLog.objects.get(action='onboarding_pan_conflict', object_id=str(self.user.pk))
        self.assertEqual(log.changes, {'conflicting_user_id': str(self.other.pk)})

    def test_profile_serializer_is_generic_unless_an_hr_edit_opts_in(self):
        generic = EmployeeProfileSerializer(self.profile, data={'pan_number': OTHER_PAN}, partial=True)
        self.assertFalse(generic.is_valid())
        self.assertEqual(str(generic.errors['pan_number'][0]), PAN_ALREADY_REGISTERED_MESSAGE)

        hr = EmployeeProfileSerializer(self.profile, data={'pan_number': OTHER_PAN}, partial=True,
                                       context={'show_pan_conflict_owner': True})
        self.assertFalse(hr.is_valid())
        self.assertIn('Existing Person', str(hr.errors['pan_number'][0]))

    def test_pan_card_cannot_be_uploaded_without_a_pan_number(self):
        EmployeeProfile.objects.filter(pk=self.profile.pk).update(pan_number='')
        resp = self.client.post(reverse('onboarding-documents'),
                                {'document_type': EmployeeDocument.TYPE_PAN, 'file': _pdf()}, format='multipart')
        self.assertEqual(resp.status_code, 400)
        self.assertIn('PAN number', resp.data['message'])
        self.assertFalse(EmployeeDocument.objects.filter(user=self.user).exists())

    def test_pan_number_is_required_at_submit_when_the_pan_card_is_required(self):
        self.attach_required_documents()
        EmployeeProfile.objects.filter(pk=self.profile.pk).update(pan_number='')
        resp = self.submit()
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.data['data'], {'step': 4, 'missing': ['PAN Number']})
        self.assertEqual(self.check_documents().status_code, 422)

    def test_pan_number_is_required_when_an_optional_pan_card_was_uploaded(self):
        _doc_config(EmployeeDocument.TYPE_PAN, required=False)
        _attach(self.user, EmployeeDocument.TYPE_AADHAAR)
        EmployeeProfile.objects.filter(pk=self.profile.pk).update(pan_number='')
        self.assertEqual(self.submit().status_code, 200)        # no PAN card, no PAN number needed

        User.objects.filter(pk=self.user.pk).update(onboarding_status=User.ONBOARDING_DRAFT)
        _attach(self.user, EmployeeDocument.TYPE_PAN)
        self.assertEqual(self.submit().data['data']['missing'], ['PAN Number'])


# ── Locked while HR reviews; reopened when HR sends it back ─────────────────

class SubmissionLockTests(Base):
    def setUp(self):
        super().setUp()
        self.attach_required_documents()
        self.assertEqual(self.submit().status_code, 200)
        self.hr = make_user('onboarding.hr@test.com', role=make_role('onb_hr', permission_codenames=['onboarding.approve']))
        self.hr_client = APIClient()
        _login(self.hr_client, 'onboarding.hr@test.com')

    def test_candidate_cannot_change_anything_while_under_review(self):
        doc = EmployeeDocument.objects.filter(user=self.user).first()
        attempts = [
            self.client.patch(reverse('onboarding-step', args=[0]), {'father_name': 'Changed'}, format='json'),
            self.client.patch(reverse('onboarding-step', args=[4]), {'pan_number': 'ABCDE1234F'}, format='json'),
            self.client.post(reverse('onboarding-documents'),
                             {'document_type': EmployeeDocument.TYPE_AADHAAR, 'file': _pdf()}, format='multipart'),
            self.client.delete(reverse('onboarding-document-detail', args=[doc.pk])),
        ]
        for resp in attempts:
            self.assertEqual(resp.status_code, 403, resp.data)
            self.assertIn('under HR review', resp.data['message'])
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.father_name, 'Test Father')
        self.assertTrue(EmployeeDocument.objects.filter(pk=doc.pk).exists())
        self.assertTrue(self.state()['locked'])

    def test_editing_reopens_when_hr_returns_it_for_correction(self):
        resp = self.hr_client.post(reverse('onboarding-approve', args=[self.user.pk]),
                                   {'decision': 'reject', 'remarks': 'Upload a clearer Aadhaar copy.'}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)

        state = self.state()
        self.assertEqual(state['onboarding_status'], User.ONBOARDING_REJECTED)
        self.assertFalse(state['locked'])
        self.assertEqual(state['returned_remarks'], 'Upload a clearer Aadhaar copy.')
        resp = self.client.patch(reverse('onboarding-step', args=[0]), {'father_name': 'Corrected'}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(self.submit().status_code, 200)

    def test_candidate_cannot_review_or_return_applications(self):
        self.assertEqual(self.client.get(reverse('onboarding-approvals')).status_code, 403)
        resp = self.client.post(reverse('onboarding-approve', args=[self.user.pk]), {'decision': 'reject'}, format='json')
        self.assertEqual(resp.status_code, 403)


# ── Company isolation ───────────────────────────────────────────────────────

class OnboardingTenantIsolationTests(Base):
    """Another company's settings and PAN records never affect this company's candidates."""

    OTHER_CODE = 'ONBISO'
    OTHER_SCHEMA = 'tenant_onbiso_test'

    @classmethod
    def setUpClass(cls):
        from django_tenants.utils import get_public_schema_name, schema_context
        from apps.tenants.models import ALL_MODULES, Client as ClientModel
        with schema_context(get_public_schema_name()):
            stale = ClientModel.objects.filter(company_code=cls.OTHER_CODE).first()
            if stale:                       # left over from an interrupted --keepdb run
                stale.delete(force_drop=True)
            cls.other = ClientModel(schema_name=cls.OTHER_SCHEMA, company_code=cls.OTHER_CODE,
                                    company_name='Onboarding Isolation Co', enabled_modules=list(ALL_MODULES),
                                    is_active=True)
            cls.other.save()
        try:
            with cls.other:
                DocumentTypeConfig.objects.update_or_create(
                    type_key=EmployeeDocument.TYPE_DEGREE,
                    defaults={'label': 'Degree', 'visible': True, 'required': True})
                person = make_user('other.company@test.com', role=None, full_name='Other Company Person')
                EmployeeProfile.objects.create(user=person, pan_number=OTHER_PAN,
                                               alternate_email='Shared.Alt@Test.com')
            super().setUpClass()
        except Exception:
            cls._drop_other()
            raise

    @classmethod
    def tearDownClass(cls):
        try:
            super().tearDownClass()
        finally:
            cls._drop_other()

    @classmethod
    def _drop_other(cls):
        from django_tenants.utils import get_public_schema_name, schema_context
        with schema_context(get_public_schema_name()):
            cls.other.delete(force_drop=True)

    def test_other_companys_settings_and_pans_do_not_apply_here(self):
        cache.clear()
        resp = self.client.patch(reverse('onboarding-step', args=[4]), {'pan_number': OTHER_PAN}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)          # not a duplicate in this company
        self.attach_required_documents()
        self.assertEqual(self.check_documents().status_code, 200)   # the other company's required Degree is ignored

    def test_other_companys_emails_do_not_block_an_alternative_email_here(self):
        # The same address as another company's alternative email, and as
        # another company's sign-in email, is fine here: checks are per company.
        for value in ('shared.alt@test.com', 'other.company@test.com'):
            resp = self.client.patch(reverse('onboarding-step', args=[0]), {'alternate_email': value}, format='json')
            self.assertEqual(resp.status_code, 200, resp.data)
            self.profile.refresh_from_db()
            self.assertEqual(self.profile.alternate_email, value)
