"""
In-app Face ID upgrade switches (models_face_switches, services_face_switches, views/face_capture_switches).

Covers: everything off by default, which value counts (server override vs the app - including an override the lock
does not let through and a mistyped one), the browser endpoint, who may read and change the switches, the audit trail
and the reason required to lower protection, the cache and the last values read when the database fails, the server
face check lock, and the consent version following the one server-check control.
"""
from __future__ import annotations

from unittest.mock import patch

from django.core.cache import cache
from django.db import DatabaseError
from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import AuditLog
from apps.attendance import services_face_switches as switches
from apps.attendance.models import FaceCaptureSwitches, current_consent_text_version
from apps.attendance.services_face_server_check import mode as server_check_mode

BROWSER_URL = reverse('face-capture-switches')
ADMIN_URL = reverse('face-capture-switches-admin')


def _login(client: APIClient, email: str) -> APIClient:
    response = client.post(reverse('login'), {'email': email, 'password': 'TestPass123!'}, format='json')
    assert response.status_code == 200, response.data
    return client


def _set(**values) -> None:
    FaceCaptureSwitches.objects.update_or_create(singleton=True, defaults=values)
    cache.delete(switches.CACHE_KEY)


def _forget_process_state() -> None:
    switches._last_read = None
    switches._logged_once.clear()


@override_settings(FACE_SERVER_CROP_CHECK='')
class EffectiveValueTests(TestCase):
    def setUp(self):
        cache.delete(switches.CACHE_KEY)
        _forget_process_state()
        self.addCleanup(_forget_process_state)

    def test_everything_is_off_without_a_row(self):
        self.assertEqual(switches.browser_switches(), {
            'hd_camera': False, 'roi_detect': False, 'pixel_gate': False, 'auto_zoom': False, 'server_crop': False,
        })
        self.assertEqual(server_check_mode(), 'off')
        self.assertEqual(current_consent_text_version(), 'v2')

    def test_the_stored_switches_reach_the_browser(self):
        _set(hd_camera=True, auto_zoom=True)
        self.assertEqual(switches.browser_switches(), {
            'hd_camera': True, 'roi_detect': False, 'pixel_gate': False, 'auto_zoom': True, 'server_crop': False,
        })

    def test_the_server_check_mode_drives_the_picture_and_the_consent_version_together(self):
        for stored, expected_mode, version in [('record', 'record', 'v3'), ('enforce', 'enforce', 'v3'), ('off', 'off', 'v2')]:
            with self.subTest(stored):
                _set(server_check=stored)
                self.assertEqual(server_check_mode(), expected_mode)
                self.assertEqual(switches.browser_switches()['server_crop'], expected_mode != 'off')
                self.assertEqual(current_consent_text_version(), version)

    def test_an_unknown_stored_mode_counts_as_off(self):
        _set(server_check='maybe')
        self.assertEqual(server_check_mode(), 'off')

    def test_the_server_setting_overrides_the_app_both_ways(self):
        _set(server_check='enforce')
        with override_settings(FACE_SERVER_CROP_CHECK='off'):
            self.assertEqual(server_check_mode(), 'off')
            self.assertFalse(switches.browser_switches()['server_crop'])
        _set(server_check='off')
        with override_settings(FACE_SERVER_CROP_CHECK='record'), patch.object(switches, 'SERVER_CHECK_SWITCHABLE', True):
            self.assertEqual(server_check_mode(), 'record')
            self.assertEqual(current_consent_text_version(), 'v3')

    def test_the_lock_applies_to_the_server_override_too(self):
        for value in ('record', 'enforce'):
            with self.subTest(value), override_settings(FACE_SERVER_CROP_CHECK=value), \
                    self.assertLogs(switches.logger, 'ERROR') as logs:
                self.assertEqual(server_check_mode(), 'off')
                self.assertFalse(switches.browser_switches()['server_crop'])
                self.assertIs(switches.admin_view()['server_check_override_locked'], True)
            self.assertTrue(any('not applied' in line for line in logs.output))

    def test_a_mistyped_override_is_ignored_logged_and_reported(self):
        _set(server_check='off')
        with override_settings(FACE_SERVER_CROP_CHECK='enforced'), self.assertLogs(switches.logger, 'ERROR') as logs:
            self.assertIsNone(switches.server_override())
            view = switches.admin_view()
        self.assertEqual(view['server_check_override_invalid'], 'enforced')
        self.assertFalse(view['server_check_overridden_by_server'])     # the app's own value applies
        self.assertIs(view['server_check_override_locked'], False)
        self.assertTrue(any("'enforced'" in line for line in logs.output))

    def test_an_active_override_is_logged_once_per_process(self):
        with override_settings(FACE_SERVER_CROP_CHECK='off'), self.assertLogs(switches.logger, 'WARNING') as logs:
            for _ in range(3):
                server_check_mode()
        self.assertEqual(len([line for line in logs.output if 'Face override active' in line]), 1)

    def test_a_database_error_uses_the_last_values_read(self):
        _set(hd_camera=True, server_check='enforce')
        self.assertTrue(switches.stored()['hd_camera'])           # read once successfully
        cache.delete(switches.CACHE_KEY)
        with patch.object(FaceCaptureSwitches.objects, 'filter', side_effect=DatabaseError('down')), \
                self.assertLogs(switches.logger, 'ERROR'):
            self.assertTrue(switches.browser_switches()['hd_camera'])
            self.assertEqual(server_check_mode(), 'enforce')       # an enforcing check does not fail open

    def test_a_database_error_before_any_read_means_everything_off(self):
        _set(hd_camera=True, server_check='record')
        cache.delete(switches.CACHE_KEY)
        with patch.object(FaceCaptureSwitches.objects, 'filter', side_effect=DatabaseError('down')), \
                self.assertLogs(switches.logger, 'ERROR'):
            self.assertFalse(switches.browser_switches()['hd_camera'])
            self.assertEqual(server_check_mode(), 'off')

    def test_values_are_cached_until_a_change(self):
        _set(hd_camera=True)
        self.assertTrue(switches.stored()['hd_camera'])
        FaceCaptureSwitches.objects.update(hd_camera=False)        # a change that bypasses update(): still cached
        self.assertTrue(switches.stored()['hd_camera'])
        cache.delete(switches.CACHE_KEY)
        self.assertFalse(switches.stored()['hd_camera'])


@override_settings(FACE_SERVER_CROP_CHECK='')
class EndpointTests(TestCase):
    def setUp(self):
        cache.delete(switches.CACHE_KEY)
        make_user('switch-employee@test.com')
        make_user('switch-viewer@test.com', role=make_role('switch_viewer', permission_codenames=['settings.view']))
        make_user('switch-admin@test.com', role=make_role('switch_admin', permission_codenames=['settings.view', 'settings.edit']))
        self.employee = _login(APIClient(), 'switch-employee@test.com')
        self.viewer = _login(APIClient(), 'switch-viewer@test.com')
        self.admin = _login(APIClient(), 'switch-admin@test.com')

    def test_every_signed_in_person_reads_the_browser_switches_but_nobody_else(self):
        _set(pixel_gate=True)
        response = self.employee.get(BROWSER_URL)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data['data']['pixel_gate'])
        self.assertEqual(set(response.data['data']), {
            'hd_camera', 'roi_detect', 'pixel_gate', 'auto_zoom', 'server_crop', 'server_check_notice_needed',
        })
        self.assertFalse(response.data['data']['server_check_notice_needed'])   # the server check is off
        self.assertEqual(APIClient().get(BROWSER_URL).status_code, 401)

    def test_only_settings_view_reads_and_only_settings_edit_changes(self):
        self.assertEqual(self.employee.get(ADMIN_URL).status_code, 403)
        self.assertEqual(self.viewer.get(ADMIN_URL).status_code, 200)
        self.assertEqual(self.employee.patch(ADMIN_URL, {'hd_camera': True}, format='json').status_code, 403)
        self.assertEqual(self.viewer.patch(ADMIN_URL, {'hd_camera': True}, format='json').status_code, 403)
        self.assertFalse(switches.stored()['hd_camera'])

    def test_a_change_takes_effect_at_once_and_is_audited(self):
        response = self.admin.patch(ADMIN_URL, {'hd_camera': True, 'auto_zoom': True}, format='json')
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data['data']['hd_camera'])
        self.assertTrue(self.employee.get(BROWSER_URL).data['data']['auto_zoom'])
        log = AuditLog.objects.get(action=switches.AUDIT_ACTION)
        self.assertEqual(log.changes, {'hd_camera': [False, True], 'auto_zoom': [False, True]})
        self.assertEqual(log.user.email, 'switch-admin@test.com')
        self.assertEqual(FaceCaptureSwitches.objects.get().updated_by.email, 'switch-admin@test.com')

    def test_saving_the_same_value_writes_no_audit_row(self):
        self.admin.patch(ADMIN_URL, {'roi_detect': False}, format='json')
        self.assertFalse(AuditLog.objects.filter(action=switches.AUDIT_ACTION).exists())

    def test_invalid_input_is_refused(self):
        for body in [{}, {'server_check': 'maybe'}, {'hd_camera': 'perhaps'}]:
            with self.subTest(body):
                self.assertEqual(self.admin.patch(ADMIN_URL, body, format='json').status_code, 422)
        self.assertEqual(FaceCaptureSwitches.objects.count(), 0)

    def test_the_server_check_cannot_be_switched_on_until_it_is_released(self):
        response = self.admin.patch(ADMIN_URL, {'server_check': 'record'}, format='json')
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.data['message'], switches.SERVER_CHECK_NOT_RELEASED)
        self.assertFalse(self.admin.get(ADMIN_URL).data['data']['server_check_available'])
        self.assertEqual(self.admin.patch(ADMIN_URL, {'server_check': 'off'}, format='json').status_code, 200)

    @patch.object(switches, 'SERVER_CHECK_SWITCHABLE', True)
    def test_once_released_it_still_needs_the_model_files(self):
        with patch('apps.attendance.services_face_server_check._DlibModels.get', return_value=None):
            response = self.admin.patch(ADMIN_URL, {'server_check': 'record'}, format='json')
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.data['message'], switches.SERVER_CHECK_NO_MODELS)
        with patch('apps.attendance.services_face_server_check._DlibModels.get', return_value=object()):
            response = self.admin.patch(ADMIN_URL, {'server_check': 'record'}, format='json')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(server_check_mode(), 'record')
        self.assertTrue(self.employee.get(BROWSER_URL).data['data']['server_crop'])

    def test_lowering_protection_needs_a_reason_which_is_audited(self):
        _set(hd_camera=True, pixel_gate=True)
        refused = self.admin.patch(ADMIN_URL, {'hd_camera': False}, format='json')
        self.assertEqual(refused.status_code, 400)
        self.assertEqual(refused.data['message'], 'Please give a reason for turning this check off.')
        self.assertTrue(switches.stored()['hd_camera'])                   # nothing saved
        self.assertFalse(AuditLog.objects.filter(action=switches.AUDIT_ACTION).exists())
        blank = self.admin.patch(ADMIN_URL, {'hd_camera': False, 'reason': '   '}, format='json')
        self.assertEqual(blank.status_code, 400)
        saved = self.admin.patch(ADMIN_URL, {'hd_camera': False, 'reason': '  Camera too slow on old laptops  '}, format='json')
        self.assertEqual(saved.status_code, 200)
        log = AuditLog.objects.get(action=switches.AUDIT_ACTION)
        self.assertEqual(log.changes, {'hd_camera': [True, False], 'reason': 'Camera too slow on old laptops'})

    def test_raising_protection_needs_no_reason_and_a_long_reason_is_refused(self):
        self.assertEqual(self.admin.patch(ADMIN_URL, {'roi_detect': True}, format='json').status_code, 200)
        too_long = self.admin.patch(ADMIN_URL, {'roi_detect': False, 'reason': 'x' * 501}, format='json')
        self.assertEqual(too_long.status_code, 422)
        self.assertEqual(self.admin.patch(ADMIN_URL, {'reason': 'only a reason'}, format='json').status_code, 422)

    def test_a_weaker_server_check_mode_needs_a_reason(self):
        for before, after, needs in [('enforce', 'record', True), ('enforce', 'off', True), ('record', 'off', True),
                                     ('off', 'off', False), ('record', 'record', False)]:
            with self.subTest(f'{before}->{after}'):
                _set(server_check=before)
                self.assertEqual(switches.lowers_protection(switches.stored(), {'server_check': after}), needs)
        _set(server_check='record')
        self.assertEqual(self.admin.patch(ADMIN_URL, {'server_check': 'off'}, format='json').status_code, 400)
        self.assertEqual(
            self.admin.patch(ADMIN_URL, {'server_check': 'off', 'reason': 'Too slow'}, format='json').status_code, 200)
        self.assertEqual(AuditLog.objects.get(action=switches.AUDIT_ACTION).changes['reason'], 'Too slow')

    def test_the_admin_view_says_when_the_server_overrides_the_app(self):
        with override_settings(FACE_SERVER_CROP_CHECK='off'):
            data = self.admin.get(ADMIN_URL).data['data']
        self.assertTrue(data['server_check_overridden_by_server'])
        self.assertEqual(data['server_check_effective'], 'off')
        self.assertIsNone(data['server_check_override_invalid'])
        self.assertIs(data['server_check_override_locked'], False)
