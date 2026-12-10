"""Phase 1b of the Dec 2026 Face ID plan: extra face references, learned from confident punches.

Distances are exact: every capture differs from the registration in ONE component, so its distance to it is exactly the
shift (see _capture).
"""
from __future__ import annotations

from django.test import override_settings
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import AuditLog
from apps.attendance.models import (
    AttendancePunch, FaceRegistrationRequest, FaceTemplate, FaceVerificationAttempt,
)
from apps.attendance.services_face_lifecycle import purge_face_data_for_employee
from apps.attendance.tests_face_id_policy import FaceIdTestBase, _embedding, _login, set_face_rules

REGISTERED = _embedding(0.1)
LEARN_ON = {'FACE_AUTO_TEMPLATE_LEARNING': True}
MATCH_ON = {'FACE_MULTI_TEMPLATE_MATCHING': True}


def _capture(distance: float, axis: int = 0, base: list | None = None) -> list:
    vector = list(base or REGISTERED)
    vector[axis] += distance
    return vector


class FaceUpgradeTestBase(FaceIdTestBase):
    def setUp(self):
        super().setUp()
        set_face_rules(mandatory=True, fallback='none')
        self.registration = FaceRegistrationRequest.objects.create(
            employee=self.employee, face_embedding=REGISTERED, liveness_passed=True, liveness_score=0.9,
            status=FaceRegistrationRequest.STATUS_APPROVED, is_active=True,
        )
        self.session = 0

    def _face_punch(self, embedding: list, punch_type: str = 'IN', **extra):
        self.session += 1
        payload = {
            'face_embedding': embedding, 'liveness_passed': True, 'liveness_score': 0.9,
            'capture_session_id': f's-{self.session}', 'punch_type': punch_type,
        }
        payload.update(extra)
        return self._punch(**payload)

    def _template(self, distance: float, axis: int, **fields) -> FaceTemplate:
        return FaceTemplate.objects.create(
            employee=self.employee, registration=self.registration, model_version=self.registration.embedding_model_version,
            source=FaceTemplate.SOURCE_AUTO_PUNCH, embedding=_capture(distance, axis), anchor_distance=distance, **fields,
        )


class TemplateLearningTests(FaceUpgradeTestBase):
    def test_nothing_is_learned_while_the_switch_is_off(self):
        self.assertEqual(self._face_punch(_capture(0.30)).status_code, 200)
        self.assertFalse(FaceTemplate.objects.exists())

    @override_settings(**LEARN_ON)
    def test_a_very_confident_punch_becomes_a_reference_and_is_audited(self):
        self.assertEqual(self._face_punch(_capture(0.30)).status_code, 200)
        template = FaceTemplate.objects.get()
        self.assertEqual(template.source, FaceTemplate.SOURCE_AUTO_PUNCH)
        self.assertEqual(template.registration, self.registration)
        self.assertAlmostEqual(template.anchor_distance, 0.30, places=3)
        self.assertTrue(AuditLog.objects.filter(action='face_template_learned', object_id=str(template.pk)).exists())

    @override_settings(**LEARN_ON)
    def test_at_most_one_new_reference_a_day(self):
        self._face_punch(_capture(0.30, axis=0))
        self._face_punch(_capture(0.30, axis=1), punch_type='OUT')
        self.assertEqual(FaceTemplate.objects.count(), 1)

    @override_settings(**LEARN_ON)
    def test_a_merely_good_match_is_not_learned(self):
        self.assertEqual(self._face_punch(_capture(0.45)).status_code, 200)   # accepted, but > 0.40
        self.assertFalse(FaceTemplate.objects.exists())

    @override_settings(**LEARN_ON)
    def test_a_capture_that_adds_nothing_new_is_not_learned(self):
        self._face_punch(_capture(0.05))
        self.assertFalse(FaceTemplate.objects.exists())

    @override_settings(**LEARN_ON)
    def test_no_reference_without_a_confirmed_liveness_result(self):
        self.assertEqual(self._face_punch(_capture(0.30), liveness_passed=None).status_code, 200)
        self.assertFalse(FaceTemplate.objects.exists())

    @override_settings(**LEARN_ON)
    def test_the_active_reference_limit_holds(self):
        for axis in range(4):
            self._template(0.30, axis + 10)
        FaceTemplate.objects.update(created_at='2026-01-01T00:00:00Z')
        self._face_punch(_capture(0.30, axis=0))
        self.assertEqual(FaceTemplate.objects.filter(is_active=True).count(), 4)

    @override_settings(**LEARN_ON, **MATCH_ON)
    def test_poisoning_guard_a_capture_far_from_the_registration_is_never_learned(self):
        self._template(0.40, axis=0)
        FaceTemplate.objects.update(created_at='2026-01-01T00:00:00Z')
        # Close to the extra reference, but 0.50 from the approved registration: accepted, never learned.
        capture = _capture(0.50, axis=0)
        self.assertEqual(self._face_punch(capture).status_code, 200)
        self.assertEqual(FaceTemplate.objects.count(), 1)


class MultiReferenceMatchingTests(FaceUpgradeTestBase):
    def test_extra_references_are_ignored_while_matching_is_off(self):
        self._template(0.40, axis=0)
        self.assertEqual(self._face_punch(_capture(0.70, axis=0)).status_code, 403)   # 0.30 from the template

    @override_settings(**MATCH_ON)
    def test_the_closest_reference_decides_and_is_recorded(self):
        template = self._template(0.40, axis=0)
        self.assertEqual(self._face_punch(_capture(0.70, axis=0)).status_code, 200)
        attempt = FaceVerificationAttempt.objects.get(is_match=True)
        self.assertEqual(attempt.matched_template, template)
        self.assertAlmostEqual(attempt.distance, 0.30, places=3)
        template.refresh_from_db()
        self.assertIsNotNone(template.last_matched_at)

    @override_settings(**MATCH_ON)
    def test_the_reject_band_applies_to_the_closest_distance(self):
        self._template(0.40, axis=0)
        resp = self._face_punch(_capture(0.97, axis=0))        # 0.57 from the template, 0.97 from the registration
        self.assertEqual(resp.status_code, 403)
        self.assertTrue(resp.data['data']['blocked'])
        self.assertFalse(AttendancePunch.objects.exists())

    @override_settings(**MATCH_ON)
    def test_a_switched_off_reference_no_longer_matches(self):
        self._template(0.40, axis=0, is_active=False)
        self.assertEqual(self._face_punch(_capture(0.70, axis=0)).status_code, 403)

    @override_settings(**MATCH_ON)
    def test_references_of_a_replaced_registration_are_not_used(self):
        self._template(0.40, axis=0)
        self.registration.is_active = False
        self.registration.save()
        FaceRegistrationRequest.objects.create(
            employee=self.employee, face_embedding=REGISTERED, liveness_passed=True,
            status=FaceRegistrationRequest.STATUS_APPROVED, is_active=True,
        )
        self.assertEqual(self._face_punch(_capture(0.70, axis=0)).status_code, 403)

    def test_separation_purge_removes_the_references(self):
        self._template(0.30, axis=0)
        purge_face_data_for_employee(self.employee)
        self.assertFalse(FaceTemplate.objects.exists())


class HRReferenceViewTests(FaceUpgradeTestBase):
    def setUp(self):
        super().setUp()
        self.template = self._template(0.30, axis=0)
        self.hr = make_user(
            'face-hr@test.com', role=make_role('tpl_hr', permission_codenames=['facial_recognition.approve']),
            branch='Face Test Office', full_name='Face HR', employee_id='HR1',
        )
        self.hr_client = APIClient()
        _login(self.hr_client, 'face-hr@test.com')

    def _list(self, client):
        return client.get(reverse('face-template-list'), {'employee': str(self.employee.pk)})

    def test_an_approver_in_scope_sees_metadata_but_never_the_embedding(self):
        resp = self._list(self.hr_client)
        self.assertEqual(resp.status_code, 200, resp.data)
        row = resp.data['data']['results'][0]
        self.assertEqual(row['id'], str(self.template.pk))
        self.assertNotIn('embedding', row)

    def test_without_the_permission_the_list_is_refused(self):
        self.assertEqual(self._list(self.client).status_code, 403)

    def test_an_approver_on_another_branch_sees_nothing_and_cannot_switch_it_off(self):
        make_user(
            'other-hr@test.com', role=make_role('tpl_hr2', permission_codenames=['facial_recognition.approve']),
            branch='Somewhere Else', full_name='Other HR', employee_id='HR2',
        )
        other = APIClient()
        _login(other, 'other-hr@test.com')
        self.assertEqual(self._list(other).data['data']['results'], [])
        url = reverse('face-template-deactivate', args=[self.template.pk])
        self.assertEqual(other.post(url, {'reason': 'not theirs'}, format='json').status_code, 404)

    def test_switching_off_needs_a_reason_clears_the_embedding_and_is_audited(self):
        url = reverse('face-template-deactivate', args=[self.template.pk])
        self.assertEqual(self.hr_client.post(url, {}, format='json').status_code, 422)
        resp = self.hr_client.post(url, {'reason': 'Looks like a different person'}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.template.refresh_from_db()
        self.assertFalse(self.template.is_active)
        self.assertFalse(self.template.embedding)   # cleared (the encrypted field reads an empty value back as {})
        self.assertEqual(self.template.deactivated_by, self.hr)
        self.assertTrue(AuditLog.objects.filter(action='face_template_deactivated').exists())
        self.assertEqual(self.hr_client.post(url, {'reason': 'again'}, format='json').status_code, 409)

    def test_a_malformed_employee_id_is_a_clear_error(self):
        resp = self.hr_client.get(reverse('face-template-list'), {'employee': 'nope'})
        self.assertEqual(resp.status_code, 400)
