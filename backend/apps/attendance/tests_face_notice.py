"""
Audit M1 / M2: the consent notice version is the one the browser displayed, and people registered under v2 agree to the
v3 notice (which describes the server face check) with one tap at a punch - services_face_notice, views/face_notice.

Proves: the "notice needed" flag rides on answers the browser already loads (switches, face status) and is false - with
no query - while the server check is off; the acknowledgement endpoint accepts only v3, only for the caller's OWN active
approved registration, keeps the original consent_text_version, is audited once and is idempotent; HR registration
refuses a v2 notice while the check is on.
"""
from __future__ import annotations

from unittest.mock import patch

from django.test import override_settings
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import AuditLog
from apps.attendance.models import FaceRegistrationRequest
from apps.attendance.services_face_notice import AUDIT_ACTION, needs_server_check_notice, version_number
from apps.attendance.tests_face_id_policy import _embedding, _login
from apps.attendance.tests_face_templates import FaceUpgradeTestBase

ACK_URL = reverse('face-registration-acknowledge-notice')
SWITCHES_URL = reverse('face-capture-switches')
RECORD = {'FACE_SERVER_CROP_CHECK': 'record'}


def released():
    return patch('apps.attendance.services_face_switches.SERVER_CHECK_SWITCHABLE', True)


class NoticeFlagTests(FaceUpgradeTestBase):
    """self.registration: approved, active, consent_text_version '' (registered before versions) - i.e. below v3."""

    def _flags(self):
        status = self.client.get(reverse('face-verification-status')).data['data']
        switches = self.client.get(SWITCHES_URL).data['data']
        return status['server_check_notice_needed'], switches['server_check_notice_needed']

    @override_settings(FACE_SERVER_CROP_CHECK='off')
    def test_never_needed_while_the_check_is_off(self):
        self.assertEqual(self._flags(), (False, False))

    @override_settings(**RECORD)
    def test_needed_while_the_check_is_on_until_agreed(self):
        with released():
            self.assertEqual(self._flags(), (True, True))
            response = self.client.post(ACK_URL, {'consent_text_version': 'v3'}, format='json')
            self.assertEqual(response.status_code, 200, response.data)
            self.assertEqual(self._flags(), (False, False))

    def test_version_helpers(self):
        self.assertEqual([version_number(v) for v in ('v3', 'v12', '', 'x3', None)], [3, 12, 0, 0, 0])
        self.assertFalse(needs_server_check_notice(None))


class AcknowledgeEndpointTests(FaceUpgradeTestBase):
    def test_records_v3_keeps_the_original_consent_and_audits_once(self):
        FaceRegistrationRequest.objects.filter(pk=self.registration.pk).update(consent_text_version='v2')
        for _ in range(2):
            response = self.client.post(ACK_URL, {'consent_text_version': 'v3'}, format='json')
            self.assertEqual(response.status_code, 200, response.data)
        self.registration.refresh_from_db()
        self.assertEqual(self.registration.consent_text_version, 'v2')          # history untouched
        self.assertEqual(self.registration.notice_acknowledged_version, 'v3')
        self.assertIsNotNone(self.registration.notice_acknowledged_at)
        log = AuditLog.objects.get(action=AUDIT_ACTION)                          # once, not twice
        self.assertEqual(log.user, self.employee)
        self.assertEqual(log.object_id, str(self.registration.pk))
        self.assertEqual(log.changes, {'notice_version': 'v3', 'consent_text_version': 'v2'})

    def test_only_v3_is_accepted(self):
        for body in ({}, {'consent_text_version': 'v2'}, {'consent_text_version': 'v4'}):
            with self.subTest(body):
                self.assertEqual(self.client.post(ACK_URL, body, format='json').status_code, 422)
        self.registration.refresh_from_db()
        self.assertEqual(self.registration.notice_acknowledged_version, '')

    def test_needs_an_active_approved_registration_of_ones_own(self):
        FaceRegistrationRequest.objects.filter(pk=self.registration.pk).update(is_active=False)
        self.assertEqual(self.client.post(ACK_URL, {'consent_text_version': 'v3'}, format='json').status_code, 404)
        FaceRegistrationRequest.objects.filter(pk=self.registration.pk).update(
            is_active=True, status=FaceRegistrationRequest.STATUS_PENDING)
        self.assertEqual(self.client.post(ACK_URL, {'consent_text_version': 'v3'}, format='json').status_code, 404)
        self.assertFalse(AuditLog.objects.filter(action=AUDIT_ACTION).exists())

    def test_cannot_touch_someone_elses_registration(self):
        FaceRegistrationRequest.objects.filter(pk=self.registration.pk).update(consent_text_version='v2')
        make_user('notice-other@test.com', role=make_role('notice_other'), password='TestPass123!')
        other = APIClient()
        _login(other, 'notice-other@test.com')
        self.assertEqual(other.post(ACK_URL, {'consent_text_version': 'v3'}, format='json').status_code, 404)
        self.registration.refresh_from_db()
        self.assertEqual(self.registration.notice_acknowledged_version, '')

    def test_signed_out_is_refused(self):
        self.assertEqual(APIClient().post(ACK_URL, {'consent_text_version': 'v3'}, format='json').status_code, 401)


class HRRegistrationConsentVersionTests(FaceUpgradeTestBase):
    def setUp(self):
        super().setUp()
        hr = make_user('notice-hr@test.com', role=make_role('notice_hr', permission_codenames=['facial_recognition.approve']),
                       password='TestPass123!')
        self.hr = APIClient()
        _login(self.hr, hr.email)
        self.target = make_user('notice-target@test.com')

    def _register(self, version):
        body = {'employee_uuid': str(self.target.pk), 'face_embedding': _embedding(), 'liveness_passed': True,
                'consent_acknowledged': True}
        if version is not None:
            body['consent_text_version'] = version
        return self.hr.post(reverse('face-registration-hr-register'), body, format='json')

    def test_stores_the_version_hr_was_shown(self):
        self.assertEqual(self._register('v2').status_code, 201)
        self.assertEqual(FaceRegistrationRequest.objects.get(employee=self.target).consent_text_version, 'v2')

    @override_settings(**RECORD)
    def test_refuses_v2_while_the_server_check_is_on(self):
        with released():
            refused = self._register('v2')
            self.assertEqual(refused.status_code, 409)
            self.assertEqual(refused.data['data'], {'code': 'consent_notice_outdated', 'consent_text_version': 'v3'})
            self.assertFalse(FaceRegistrationRequest.objects.filter(employee=self.target).exists())
            self.assertEqual(self._register('v3').status_code, 201)
        self.assertEqual(FaceRegistrationRequest.objects.get(employee=self.target).consent_text_version, 'v3')

    def test_a_page_from_before_this_release_still_registers_as_v2(self):
        # Deploy safety: a page loaded before the release sends no version (it only ever showed v2).
        self.assertEqual(self._register(None).status_code, 201)
        self.assertEqual(FaceRegistrationRequest.objects.get(employee=self.target).consent_text_version, 'v2')

    @override_settings(**RECORD)
    def test_no_version_is_refused_as_outdated_while_the_server_check_is_on(self):
        with released():
            self.assertEqual(self._register(None).status_code, 409)
