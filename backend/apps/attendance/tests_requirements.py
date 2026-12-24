"""Requirements before marking attendance: modes, block_from, waivers, applicability, the punch gate, scope and query count."""
from __future__ import annotations

import datetime
from types import SimpleNamespace
from unittest import mock

from django.core.cache import cache
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import AuditLog
from apps.attendance import services_requirements as requirements
from apps.attendance.models import (
    AttendanceBlockedAttempt,
    AttendancePunch,
    AttendanceRequirement,
    AttendanceRequirementWaiver,
)

_GEO = SimpleNamespace(is_allowed=True, branch=None, calculated_distance=None, is_inside_geofence=True, wfh_request=None, rejection_message='')
_NO_FACE = SimpleNamespace(required=False, embedding_provided=False, is_match=False, distance=None, fallback=False, blocked=False)
PUNCH_PATCHES = (
    mock.patch('apps.attendance.services_attendance._write_punch_audit'),
    mock.patch('apps.attendance.services_attendance.AttendanceProcessorService.process_day'),
    mock.patch('apps.attendance.services_face_matching.FaceVerificationService.verify_for_punch', return_value=_NO_FACE),
    mock.patch('apps.attendance.services_geofencing.GeofencingService.validate', return_value=_GEO),
)


def _client(user):
    client = APIClient()
    client.force_authenticate(user=user)
    return client


def _set_mode(key: str, mode: str, **extra) -> AttendanceRequirement:
    row, _ = AttendanceRequirement.objects.get_or_create(key=key)
    row.mode = mode
    for field, value in extra.items():
        setattr(row, field, value)
    row.save()
    return row


def _in_days(days: int) -> str:
    return (timezone.localdate() + datetime.timedelta(days=days)).isoformat()


def _give_photo(user) -> None:
    type(user).objects.filter(pk=user.pk).update(profile_photo='profile_photos/x.jpg')


class RequirementBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cache.clear()
        cls.admin = make_user('req_admin@test.com', role=make_role('req_admin', permission_codenames=['settings.edit', 'settings.view']), employee_id='ADM1', branch='Hyd')
        cls.employee = make_user('req_emp@test.com', employee_id='EMP1', full_name='Emp One', branch='Hyd')

    def setUp(self):
        cache.clear()
        for patcher in PUNCH_PATCHES:
            patcher.start()
            self.addCleanup(patcher.stop)

    def punch(self, user=None, punch_type='IN'):
        return _client(user or self.employee).post(reverse('attendance-punch'), {'punch_type': punch_type, 'source': 'web', 'attendance_mode': 'office'}, format='json')


class ModeTests(RequirementBase):
    def test_default_is_off_and_never_blocks(self):
        self.assertEqual(self.punch().status_code, 200)
        self.assertEqual(requirements.my_checklist(self.employee)['items'], [])

    def test_warn_does_not_block_but_flags(self):
        _set_mode('profile_photo', 'warn', deadline=datetime.date(2030, 1, 1))
        checklist = requirements.my_checklist(self.employee)
        self.assertTrue(checklist['hasWarning'])
        self.assertFalse(checklist['isBlocked'])
        self.assertEqual(checklist['items'][0]['deadline'], '2030-01-01')
        self.assertEqual(self.punch().status_code, 200)

    def test_block_without_photo_refuses_through_the_real_endpoint(self):
        _set_mode('profile_photo', 'block')
        response = self.punch()
        self.assertEqual(response.status_code, 400)
        self.assertIn('profile photo', response.json()['message'])
        self.assertIn('still open these screens', response.json()['message'])
        self.assertFalse(AttendancePunch.objects.filter(employee=self.employee).exists())

    def test_block_with_photo_allows(self):
        _set_mode('profile_photo', 'block')
        _give_photo(self.employee)
        self.assertEqual(self.punch().status_code, 200)

    def test_block_from_in_the_future_does_not_block_yet(self):
        _set_mode('profile_photo', 'block', block_from=timezone.localdate() + datetime.timedelta(days=3))
        self.assertEqual(self.punch().status_code, 200)
        self.assertFalse(requirements.my_checklist(self.employee)['isBlocked'])

    def test_block_from_today_blocks(self):
        _set_mode('profile_photo', 'block', block_from=timezone.localdate())
        self.assertEqual(self.punch().status_code, 400)

    def test_blocked_attempt_recorded_without_location_or_face(self):
        _set_mode('profile_photo', 'block')
        self.punch(punch_type='IN')
        attempt = AttendanceBlockedAttempt.objects.get(employee=self.employee)
        self.assertEqual((attempt.punch_type, attempt.source, attempt.missing_keys), ('IN', 'web', ['profile_photo']))
        fields = {field.name for field in AttendanceBlockedAttempt._meta.get_fields()}
        self.assertFalse(fields & {'latitude', 'longitude', 'accuracy', 'face_embedding'})

    def test_a_failing_check_never_blocks_a_punch(self):
        _set_mode('profile_photo', 'block')
        with mock.patch('apps.attendance.services_requirements.evaluate_many', side_effect=LookupError('boom')):
            self.assertEqual(self.punch().status_code, 200)


class WaiverTests(RequirementBase):
    def setUp(self):
        super().setUp()
        _set_mode('profile_photo', 'block')

    def waive(self, **extra):
        body = {'employeeId': str(self.employee.pk), 'key': 'profile_photo', 'reason': 'No camera', 'expiresOn': _in_days(30), **extra}
        return _client(self.admin).post(reverse('requirements-waiver-create'), body, format='json')

    def test_waiver_lets_the_punch_through_and_is_audited(self):
        response = self.waive()
        self.assertEqual(response.status_code, 201)
        self.assertEqual(self.punch().status_code, 200)
        self.assertTrue(AuditLog.objects.filter(action='attendance_requirement_waived', user=self.admin).exists())
        item = requirements.my_checklist(self.employee)['items'][0]
        self.assertTrue(item['isWaived'])
        self.assertFalse(item['isBlocking'])

    def test_waiver_needs_a_reason(self):
        self.assertEqual(self.waive(reason='  ').status_code, 400)

    def test_expired_waiver_does_not_protect(self):
        AttendanceRequirementWaiver.objects.create(
            employee=self.employee, key='profile_photo', reason='x', waived_by=self.admin,
            expires_on=timezone.localdate() - datetime.timedelta(days=1),
        )
        self.assertEqual(self.punch().status_code, 400)

    def test_revoke_blocks_again_and_is_audited(self):
        waiver_id = self.waive().json()['data']['id']
        response = _client(self.admin).delete(reverse('requirements-waiver-detail', kwargs={'pk': waiver_id}))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.punch().status_code, 400)
        entry = AuditLog.objects.get(action='attendance_requirement_waiver_revoked')
        self.assertEqual(entry.user, self.admin)
        self.assertEqual(entry.changes['reason'], 'No camera')
        self.assertEqual(entry.changes['waived_by'], str(self.admin.pk))
        self.assertEqual(entry.changes['expires_on'], _in_days(30))
        self.assertEqual(entry.changes['revoke_reason'], 'Revoked by administrator')

    def test_unknown_key_rejected(self):
        self.assertEqual(self.waive(key='nope').status_code, 400)


class ApplicabilityTests(RequirementBase):
    def test_face_and_smart_geo_and_policy_and_documents_skip_when_not_applicable(self):
        for key in ('face_registered', 'smart_geo_ready', 'policy_ack'):
            _set_mode(key, 'block')
        # Face ID is not mandatory, Smart Geo is off and there is no policy: nothing applies, nothing blocks.
        self.assertEqual(requirements.my_checklist(self.employee)['items'], [])
        self.assertEqual(self.punch().status_code, 200)

    def test_personal_details_needs_phone_emergency_contact_and_address(self):
        _set_mode('personal_details', 'block')
        self.assertEqual(self.punch().status_code, 400)
        type(self.employee).objects.filter(pk=self.employee.pk).update(phone='9000000000')
        from apps.accounts.models import EmployeeProfile
        profile, _ = EmployeeProfile.objects.get_or_create(user=self.employee)
        profile.emergency_name, profile.emergency_phone, profile.current_address = 'A', '9111111111', '1 Road'
        profile.save()
        self.assertEqual(self.punch().status_code, 200)

    def test_policy_ack_applies_only_with_a_reack_policy(self):
        from apps.accounts.models import Document, PolicyAcknowledgement, PolicyDocumentVersion

        _set_mode('policy_ack', 'block')
        document = Document.objects.create(title='Handbook', file='x.pdf', file_name='x.pdf', file_type='PDF', file_size=1, is_active=True)
        version = PolicyDocumentVersion.objects.create(document=document, version_number=1, requires_reacknowledgement=True)
        self.assertEqual(self.punch().status_code, 400)
        PolicyAcknowledgement.objects.create(version=version, employee=self.employee)
        self.assertEqual(self.punch().status_code, 200)

    def test_smart_geo_applies_only_to_eligible_people(self):
        from apps.auto_attendance.models import AutoAttendanceSettings

        _set_mode('smart_geo_ready', 'block')
        with mock.patch.object(AutoAttendanceSettings, 'load', return_value=SimpleNamespace(is_enabled=True)):
            # Switched on, but this person is not enrolled in Smart Geo: skipped.
            self.assertEqual(requirements.evaluate_many([self.employee.pk], ['smart_geo_ready'])['smart_geo_ready'][self.employee.pk], None)

    def test_face_registered_applies_when_mandatory_and_skips_admins(self):
        _set_mode('face_registered', 'block')
        with mock.patch('apps.attendance.services_face_policy.is_mandatory', return_value=True):
            answers = requirements.evaluate_many([self.employee.pk, self.admin.pk], ['face_registered'])['face_registered']
        self.assertIs(answers[self.employee.pk], False)
        self.assertIsNone(answers[self.admin.pk])


class PermissionAndScopeTests(RequirementBase):
    def test_plain_employee_is_denied_on_admin_endpoints(self):
        client = _client(self.employee)
        self.assertEqual(client.get(reverse('requirements-settings')).status_code, 403)
        self.assertEqual(client.put(reverse('requirements-settings'), {'items': []}, format='json').status_code, 403)
        self.assertEqual(client.get(reverse('requirements-report')).status_code, 403)
        self.assertEqual(client.get(reverse('requirements-blocked-attempts')).status_code, 403)
        body = {'employeeId': str(self.employee.pk), 'key': 'profile_photo', 'reason': 'x'}
        self.assertEqual(client.post(reverse('requirements-waiver-create'), body, format='json').status_code, 403)

    def test_employee_sees_only_own_checklist(self):
        _set_mode('profile_photo', 'warn')
        other = make_user('req_other@test.com', employee_id='EMP2')
        _give_photo(other)
        mine = _client(self.employee).get(reverse('requirements-my')).json()['data']
        theirs = _client(other).get(reverse('requirements-my')).json()['data']
        self.assertFalse(mine['items'][0]['isMet'])
        self.assertTrue(theirs['items'][0]['isMet'])

    def test_settings_put_validates_and_audits(self):
        url = reverse('requirements-settings')
        client = _client(self.admin)
        self.assertEqual(client.put(url, {'items': [{'key': 'bogus', 'mode': 'warn'}]}, format='json').status_code, 400)
        past = (timezone.localdate() - datetime.timedelta(days=1)).isoformat()
        self.assertEqual(client.put(url, {'items': [{'key': 'profile_photo', 'mode': 'block', 'blockFrom': past}]}, format='json').status_code, 400)
        self.assertEqual(client.put(url, {'items': [{'key': 'profile_photo', 'mode': 'loud'}]}, format='json').status_code, 400)
        today = timezone.localdate().isoformat()
        self.assertEqual(client.put(url, {'items': [{'key': 'profile_photo', 'mode': 'block', 'blockFrom': today}]}, format='json').status_code, 400)
        start = _in_days(3)
        response = client.put(url, {'items': [{'key': 'profile_photo', 'mode': 'block', 'blockFrom': start, 'deadline': None}]}, format='json')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['data']['notGated'], requirements.NOT_GATED)
        photo = next(item for item in response.json()['data']['items'] if item['key'] == 'profile_photo')
        self.assertEqual((photo['mode'], photo['blockFrom']), ('block', start))
        self.assertGreaterEqual(photo['unmetCount'], 2)
        entry = AuditLog.objects.get(action='attendance_requirement_changed')
        self.assertEqual(entry.user, self.admin)
        self.assertEqual(entry.changes['mode'], ['off', 'block'])
        self.assertEqual(entry.changes['block_from'], [None, start])

    def test_view_only_hr_sees_own_branch_in_report_but_cannot_edit(self):
        viewer = make_user('req_viewer@test.com', role=make_role('req_viewer', permission_codenames=['settings.view']), employee_id='V1', branch='Hyd')
        _give_photo(viewer)
        elsewhere = make_user('req_far@test.com', employee_id='FAR1', branch='Blr')
        _set_mode('profile_photo', 'warn')
        client = _client(viewer)
        data = client.get(reverse('requirements-report')).json()['data']
        codes = {row['employeeCode'] for row in data['results']}
        self.assertIn('EMP1', codes)
        self.assertNotIn(elsewhere.employee_id, codes)
        self.assertEqual(client.put(reverse('requirements-settings'), {'items': []}, format='json').status_code, 403)

    def test_report_lists_missing_and_waived_and_filters_by_key(self):
        _set_mode('profile_photo', 'warn')
        waiver = AttendanceRequirementWaiver.objects.create(employee=self.employee, key='profile_photo', reason='x', waived_by=self.admin)
        data = _client(self.admin).get(reverse('requirements-report'), {'key': 'profile_photo', 'search': 'EMP1'}).json()['data']
        self.assertEqual(data['count'], 1)
        row = data['results'][0]
        self.assertEqual((row['missing'], row['waived']), ([], ['profile_photo']))
        self.assertEqual(row['waivers'], [{'key': 'profile_photo', 'waiverId': str(waiver.pk)}])
        self.assertIn('next', data)

    def test_blocked_attempts_list(self):
        _set_mode('profile_photo', 'block')
        self.punch()
        data = _client(self.admin).get(reverse('requirements-blocked-attempts')).json()['data']
        self.assertEqual(data['count'], 1)
        self.assertEqual(data['results'][0]['missing'], ['profile_photo'])
        self.assertEqual(data['results'][0]['employeeCode'], 'EMP1')


class QueryCountTests(RequirementBase):
    def _report_queries(self) -> int:
        client = _client(self.admin)
        with CaptureQueriesContext(connection) as captured:
            self.assertEqual(client.get(reverse('requirements-report')).status_code, 200)
        return len(captured)

    def test_report_queries_do_not_grow_with_people(self):
        for key in ('profile_photo', 'personal_details', 'policy_ack', 'onboarding_documents', 'face_registered', 'smart_geo_ready'):
            _set_mode(key, 'warn')
        for index in range(3):
            make_user(f'q_small{index}@test.com', employee_id=f'QS{index}')
        self._report_queries()  # warm caches (settings, permissions)
        small = self._report_queries()
        for index in range(15):
            make_user(f'q_big{index}@test.com', employee_id=f'QB{index}')
        large = self._report_queries()
        self.assertEqual(small, large)


def _api(user, method, name, kwargs=None, body=None, **query):
    client = _client(user)
    url = reverse(name, kwargs=kwargs or {})
    if method == 'get':
        return client.get(url, query)
    return getattr(client, method)(url, body or {}, format='json')


class HardeningTests(RequirementBase):
    def setUp(self):
        super().setUp()
        self.viewer = make_user('hv@test.com', role=make_role('hv_role', permission_codenames=['settings.view']), employee_id='HV1', branch='Hyd')

    def waive(self, user=None, employee=None, **extra):
        body = {'employeeId': str((employee or self.employee).pk), 'key': 'profile_photo', 'reason': 'No camera', 'expiresOn': _in_days(10), **extra}
        return _api(user or self.admin, 'post', 'requirements-waiver-create', body=body)

    # -- clock-out and sources ------------------------------------------------------------------------------------------
    def test_out_is_never_blocked_and_leaves_no_attempt(self):
        self.assertEqual(self.punch(punch_type='IN').status_code, 200)
        _set_mode('profile_photo', 'block')
        self.assertEqual(self.punch(punch_type='OUT').status_code, 200)
        self.assertFalse(AttendanceBlockedAttempt.objects.exists())

    def test_voice_and_mobile_sources_are_blocked_and_recorded(self):
        _set_mode('profile_photo', 'block')
        for source in ('voice', 'mobile'):
            AttendanceBlockedAttempt.objects.all().delete()
            response = _client(self.employee).post(reverse('attendance-punch'), {'punch_type': 'IN', 'source': source, 'attendance_mode': 'office'}, format='json')
            self.assertEqual(response.status_code, 400)
            self.assertEqual(AttendanceBlockedAttempt.objects.get().source, source)

    def test_refusal_text_does_not_promise_attendance_is_safe(self):
        _set_mode('profile_photo', 'block')
        message = self.punch().json()['message']
        self.assertIn('recorded', message)
        self.assertIn('attendance correction', message)
        self.assertNotIn('will not be lost', message)

    def test_blocked_attempts_are_deduplicated(self):
        _set_mode('profile_photo', 'block')
        self.punch()
        self.punch()
        self.assertEqual(AttendanceBlockedAttempt.objects.count(), 1)
        AttendanceBlockedAttempt.objects.update(attempted_at=timezone.now() - datetime.timedelta(minutes=11))
        self.punch()
        self.assertEqual(AttendanceBlockedAttempt.objects.count(), 2)

    # -- fail open ------------------------------------------------------------------------------------------------------
    def test_fail_open_on_database_error_unexpected_error_and_recording_failure(self):
        from django.db import DatabaseError

        _set_mode('profile_photo', 'block')
        for target, error in (
            ('missing_blocking_keys', DatabaseError('down')),
            ('missing_blocking_keys', RuntimeError('odd')),
            ('record_blocked_attempt', RuntimeError('cannot write')),
        ):
            with self.subTest(target=target, error=type(error).__name__):
                with mock.patch(f'apps.attendance.services_requirements.{target}', side_effect=error):
                    self.assertEqual(self.punch(punch_type='IN').status_code, 200)
                AttendancePunch.objects.all().delete()

    # -- waivers --------------------------------------------------------------------------------------------------------
    def test_self_waive_and_self_revoke_refused_without_row_or_audit(self):
        response = self.waive(employee=self.admin)
        self.assertEqual(response.status_code, 400)
        self.assertIn('yourself', response.json()['message'])
        self.assertFalse(AttendanceRequirementWaiver.objects.exists())
        self.assertFalse(AuditLog.objects.filter(action__startswith='attendance_requirement_waive').exists())
        own = AttendanceRequirementWaiver.objects.create(employee=self.admin, key='profile_photo', reason='x', waived_by=self.viewer, expires_on=timezone.localdate())
        response = _api(self.admin, 'post', 'requirements-waiver-revoke', {'pk': own.pk}, {'reason': 'self service'})
        self.assertEqual(response.status_code, 400)
        own.refresh_from_db()
        self.assertIsNone(own.revoked_at)
        self.assertFalse(AuditLog.objects.filter(action='attendance_requirement_waiver_revoked').exists())

    def test_view_only_user_cannot_waive_or_revoke(self):
        self.assertEqual(self.waive(user=self.viewer).status_code, 403)
        waiver = AttendanceRequirementWaiver.objects.create(employee=self.employee, key='profile_photo', reason='x', waived_by=self.admin, expires_on=timezone.localdate())
        self.assertEqual(_api(self.viewer, 'post', 'requirements-waiver-revoke', {'pk': waiver.pk}, {'reason': 'nope'}).status_code, 403)
        self.assertEqual(_api(self.viewer, 'delete', 'requirements-waiver-detail', {'pk': waiver.pk}).status_code, 403)

    def test_waiver_field_rules(self):
        self.assertEqual(self.waive(expiresOn=None).status_code, 400)
        self.assertEqual(self.waive(expiresOn=_in_days(181)).status_code, 400)
        self.assertEqual(self.waive(expiresOn=_in_days(-1)).status_code, 400)
        self.assertEqual(self.waive(reason='ab').status_code, 400)
        self.assertEqual(self.waive(reason='x' * 301).status_code, 400)
        self.assertEqual(self.waive(expiresOn=_in_days(180)).status_code, 201)

    def test_duplicate_live_waiver_refused_and_expired_one_is_replaced_with_audit(self):
        old = AttendanceRequirementWaiver.objects.create(
            employee=self.employee, key='profile_photo', reason='old', waived_by=self.admin, expires_on=timezone.localdate() - datetime.timedelta(days=2),
        )
        self.assertEqual(self.waive().status_code, 201)
        old.refresh_from_db()
        self.assertIsNotNone(old.revoked_at)
        self.assertEqual(AuditLog.objects.filter(action='attendance_requirement_waiver_revoked').count(), 1)
        again = self.waive()
        self.assertEqual(again.status_code, 400)
        self.assertIn('already waived', again.json()['message'])
        self.assertEqual(AttendanceRequirementWaiver.objects.filter(revoked_at__isnull=True).count(), 1)

    def test_waiver_for_inactive_employee_is_refused(self):
        type(self.employee).objects.filter(pk=self.employee.pk).update(is_active=False)
        self.assertEqual(self.waive().status_code, 404)

    def test_revoke_twice_one_audit_row_and_gate_closes_again(self):
        _set_mode('profile_photo', 'block')
        waiver_id = self.waive().json()['data']['id']
        self.assertEqual(requirements.missing_blocking_keys(self.employee), [])
        first = _api(self.admin, 'post', 'requirements-waiver-revoke', {'pk': waiver_id}, {'reason': 'Camera fixed'})
        second = _api(self.admin, 'post', 'requirements-waiver-revoke', {'pk': waiver_id}, {'reason': 'Camera fixed'})
        self.assertEqual((first.status_code, second.status_code), (200, 404))
        self.assertEqual(AuditLog.objects.filter(action='attendance_requirement_waiver_revoked').count(), 1)
        entry = AuditLog.objects.get(action='attendance_requirement_waiver_revoked')
        self.assertEqual(entry.changes['revoke_reason'], 'Camera fixed')
        self.assertEqual(entry.changes['reason'], 'No camera')
        self.assertEqual(entry.branch, 'Hyd')
        self.assertEqual(requirements.missing_blocking_keys(self.employee), ['profile_photo'])

    def test_revoke_needs_a_valid_reason(self):
        waiver_id = self.waive().json()['data']['id']
        self.assertEqual(_api(self.admin, 'post', 'requirements-waiver-revoke', {'pk': waiver_id}, {'reason': 'ab'}).status_code, 400)
        self.assertEqual(_api(self.admin, 'post', 'requirements-waiver-revoke', {'pk': waiver_id}, {}).status_code, 400)

    def test_waiver_expiring_today_applies_and_yesterday_does_not(self):
        _set_mode('profile_photo', 'block')
        waiver = AttendanceRequirementWaiver.objects.create(employee=self.employee, key='profile_photo', reason='x', waived_by=self.admin, expires_on=timezone.localdate())
        self.assertEqual(requirements.missing_blocking_keys(self.employee), [])
        AttendanceRequirementWaiver.objects.filter(pk=waiver.pk).update(expires_on=timezone.localdate() - datetime.timedelta(days=1))
        self.assertEqual(requirements.missing_blocking_keys(self.employee), ['profile_photo'])

    def test_waiver_register_active_vs_all_and_no_n_plus_one(self):
        first = self.waive().json()['data']['id']
        _api(self.admin, 'post', 'requirements-waiver-revoke', {'pk': first}, {'reason': 'done here'})
        self.waive()
        active = _api(self.admin, 'get', 'requirements-waiver-create').json()['data']
        everything = _api(self.admin, 'get', 'requirements-waiver-create', status='all').json()['data']
        self.assertEqual((active['count'], everything['count']), (1, 2))
        row = active['results'][0]
        self.assertEqual((row['employeeCode'], row['key'], row['waivedBy']), ('EMP1', 'profile_photo', self.admin.full_name))
        revoked = next(item for item in everything['results'] if item['revokedAt'])
        self.assertEqual(revoked['revokeReason'], 'done here')
        counts = []
        for extra in (0, 4):
            for index in range(extra):
                other = make_user(f'wr{index}@test.com', employee_id=f'WR{index}', branch='Hyd')
                AttendanceRequirementWaiver.objects.create(employee=other, key='profile_photo', reason='x', waived_by=self.admin, expires_on=timezone.localdate())
            with CaptureQueriesContext(connection) as captured:
                _api(self.admin, 'get', 'requirements-waiver-create')
            counts.append(len(captured))
        self.assertEqual(counts[0], counts[1])

    def test_view_only_register_and_attempts_are_branch_scoped(self):
        far = make_user('far2@test.com', employee_id='FAR2', branch='Blr')
        AttendanceRequirementWaiver.objects.create(employee=far, key='profile_photo', reason='x', waived_by=self.admin, expires_on=timezone.localdate())
        AttendanceRequirementWaiver.objects.create(employee=self.employee, key='profile_photo', reason='x', waived_by=self.admin, expires_on=timezone.localdate())
        for person in (far, self.employee):
            AttendanceBlockedAttempt.objects.create(employee=person, attempted_at=timezone.now(), punch_type='IN', missing_keys=['profile_photo'])
        register = _api(self.viewer, 'get', 'requirements-waiver-create').json()['data']
        attempts = _api(self.viewer, 'get', 'requirements-blocked-attempts').json()['data']
        self.assertEqual([row['employeeCode'] for row in register['results']], ['EMP1'])
        self.assertEqual([row['employeeCode'] for row in attempts['results']], ['EMP1'])

    # -- settings -------------------------------------------------------------------------------------------------------
    def put(self, items):
        return _api(self.admin, 'put', 'requirements-settings', body={'items': items})

    def test_block_needs_a_date_at_least_three_days_out(self):
        self.assertEqual(self.put([{'key': 'profile_photo', 'mode': 'block', 'blockFrom': None}]).status_code, 400)
        self.assertEqual(self.put([{'key': 'profile_photo', 'mode': 'block', 'blockFrom': _in_days(2)}]).status_code, 400)
        self.assertEqual(self.put([{'key': 'profile_photo', 'mode': 'block', 'blockFrom': _in_days(3)}]).status_code, 200)

    def test_moving_an_existing_block_date_earlier_is_refused(self):
        _set_mode('profile_photo', 'block', block_from=timezone.localdate() + datetime.timedelta(days=10))
        self.assertEqual(self.put([{'key': 'profile_photo', 'mode': 'block', 'blockFrom': _in_days(1)}]).status_code, 400)
        self.assertEqual(self.put([{'key': 'profile_photo', 'mode': 'block', 'blockFrom': _in_days(10)}]).status_code, 200)

    def test_duplicate_keys_and_a_bad_second_row_save_nothing(self):
        good = {'key': 'profile_photo', 'mode': 'warn'}
        self.assertEqual(self.put([good, good]).status_code, 400)
        bad = {'key': 'personal_details', 'mode': 'block', 'blockFrom': None}
        self.assertEqual(self.put([good, bad]).status_code, 400)
        self.assertFalse(AttendanceRequirement.objects.filter(mode='warn').exists())
        self.assertFalse(AuditLog.objects.filter(action='attendance_requirement_changed').exists())

    def test_smart_geo_block_is_refused_but_warn_is_fine_and_never_gates(self):
        self.assertEqual(self.put([{'key': 'smart_geo_ready', 'mode': 'block', 'blockFrom': _in_days(5)}]).status_code, 400)
        self.assertEqual(self.put([{'key': 'smart_geo_ready', 'mode': 'warn'}]).status_code, 200)
        row = _set_mode('smart_geo_ready', 'block')  # even if forced in the database, it never blocks
        self.assertFalse(requirements.is_blocking_now(row, timezone.localdate()))

    def test_deadline_far_in_the_past_refused(self):
        old = _in_days(-400)
        self.assertEqual(self.put([{'key': 'profile_photo', 'mode': 'warn', 'deadline': old}]).status_code, 400)

    def test_settings_reports_can_edit(self):
        self.assertIs(_api(self.admin, 'get', 'requirements-settings').json()['data']['canEdit'], True)
        self.assertIs(_api(self.viewer, 'get', 'requirements-settings').json()['data']['canEdit'], False)

    def test_long_search_is_capped(self):
        self.assertEqual(_api(self.admin, 'get', 'requirements-report', search='x' * 500).status_code, 200)

    # -- registry paths -------------------------------------------------------------------------------------------------
    def test_policy_ack_newer_version_supersedes(self):
        from apps.accounts.models import Document, PolicyAcknowledgement, PolicyDocumentVersion

        document = Document.objects.create(title='Code', file='x.pdf', file_name='x.pdf', file_type='PDF', file_size=1, is_active=True)
        v1 = PolicyDocumentVersion.objects.create(document=document, version_number=1, requires_reacknowledgement=True)
        PolicyAcknowledgement.objects.create(version=v1, employee=self.employee)
        ids = [self.employee.pk]
        self.assertIs(requirements.evaluate_many(ids, ['policy_ack'])['policy_ack'][self.employee.pk], True)
        PolicyDocumentVersion.objects.create(document=document, version_number=2, requires_reacknowledgement=True)
        self.assertIs(requirements.evaluate_many(ids, ['policy_ack'])['policy_ack'][self.employee.pk], False)

    def test_onboarding_documents_met_and_unmet(self):
        from apps.accounts.models import EmployeeDocument
        from core.cache_service import DocumentTypeConfigCacheService

        required = {c.type_key for c in DocumentTypeConfigCacheService.get_all() if c.visible and c.required}
        if not required:
            self.skipTest('No required document type is configured in this database.')
        ids = [self.employee.pk]
        self.assertIs(requirements.evaluate_many(ids, ['onboarding_documents'])['onboarding_documents'][self.employee.pk], False)
        for type_key in required:
            EmployeeDocument.objects.create(user=self.employee, document_type=type_key, file='d.pdf', file_name='d.pdf', file_size=1)
        self.assertIs(requirements.evaluate_many(ids, ['onboarding_documents'])['onboarding_documents'][self.employee.pk], True)
