"""
Server-side face check from one face picture (TEAM_CONTEXT plan Phase 3, services_face_server_check).

Proves: off changes nothing; record only writes numbers; enforce refuses (fails closed) on a missing / bad picture,
an unavailable model, no single face or a distance over its limit, counting like a failed check; the picture is held
only encrypted and never lands on the attempt row, and is dropped unread while the check is off or from someone who has
not agreed to the v3 notice (who is skipped, never refused); the attempt row records the mode and limits in effect;
the model files are checksum-verified; consent v3 is required only while the check is on. The check is not released
yet (services_face_switches.SERVER_CHECK_SWITCHABLE), so tests that need it on patch that lock open
(released()). The face model itself is replaced by a stub in most tests (no real employee photos - house
rule 5); RealModelTests loads the real public-domain dlib files when FACE_SERVER_TEST_MODEL_DIR points at them.
"""
from __future__ import annotations

import base64
import io
import os
import shutil
import tempfile
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest import skipUnless
from unittest.mock import patch

from django.core.cache import cache
from django.core.management import CommandError, call_command
from django.test import SimpleTestCase, override_settings
from PIL import Image

from apps.attendance import services_face_server_check as server
from apps.attendance.models import FaceRegistrationRequest, FaceVerificationAttempt, current_consent_text_version
from apps.attendance.services_face_signals import SignalsError, clean_signals, store_signals
from apps.attendance.services_face_signals import take_signals as server_signals
from apps.attendance.tests_face_templates import REGISTERED, FaceUpgradeTestBase, _capture

DESCRIBE = 'apps.attendance.services_face_server_check._DlibModels.describe'


def released():
    return patch('apps.attendance.services_face_switches.SERVER_CHECK_SWITCHABLE', True)


def stored_off():
    return patch('apps.attendance.services_face_switches.stored', return_value={'server_check': 'off'})

RECORD = {'FACE_SERVER_CROP_CHECK': 'record'}
ENFORCE = {'FACE_SERVER_CROP_CHECK': 'enforce'}


def _picture(size=(160, 160), fmt='JPEG', color=(120, 110, 100)) -> str:
    buffer = io.BytesIO()
    Image.new('RGB', size, color).save(buffer, format=fmt)
    return base64.b64encode(buffer.getvalue()).decode('ascii')


class ModeAndDecodeTests(SimpleTestCase):
    @released()
    @stored_off()
    def test_mode_is_off_unless_record_or_enforce(self, _stored):
        # A set server value overrides the in-app switch; unset ('' / None) or an invalid value ('on') means the app
        # decides (here: off) - covered with a database in tests_face_capture_switches.
        for value, expected in [('off', 'off'), ('on', 'off'), ('RECORD', 'record'), (' enforce ', 'enforce')]:
            with self.subTest(value=value), override_settings(FACE_SERVER_CROP_CHECK=value):
                self.assertEqual(server.mode(), expected)

    def test_the_override_cannot_switch_on_a_check_that_is_not_released(self):
        for value in ('record', 'enforce'):
            with self.subTest(value), override_settings(FACE_SERVER_CROP_CHECK=value):
                self.assertEqual(server.mode(), 'off')

    def test_valid_jpeg_and_png(self):
        self.assertEqual(server.decode_crop(_picture()).size, (160, 160))
        self.assertEqual(server.decode_crop(_picture(fmt='PNG')).mode, 'RGB')

    def test_refuses_anything_unexpected(self):
        gif = io.BytesIO()
        Image.new('RGB', (160, 160)).save(gif, format='GIF')
        truncated = base64.b64encode(base64.b64decode(_picture())[:200]).decode()
        cases = {
            'empty': '', 'not text': 123, 'not base64': '***', 'gif': base64.b64encode(gif.getvalue()).decode(),
            'too small': _picture((50, 50)), 'too big side': _picture((400, 400)), 'truncated': truncated,
            'too many bytes': base64.b64encode(b'\xff\xd8\xff' + b'0' * (server.MAX_CROP_BYTES + 1)).decode(),
        }
        for name, value in cases.items():
            with self.subTest(name), self.assertRaises(server.CropError):
                server.decode_crop(value)


@released()
class EvaluateTests(SimpleTestCase):
    registration = SimpleNamespace(face_embedding=REGISTERED, pk=1, consent_text_version='v3', notice_acknowledged_version='')

    def run_check(self, signals, **settings_overrides):
        with override_settings(**settings_overrides):
            return server.evaluate(self.registration, REGISTERED, signals)

    def test_off_returns_nothing(self):
        self.assertIsNone(self.run_check({'face_crop': _picture()}, FACE_SERVER_CROP_CHECK='off'))

    def test_record_never_refuses(self):
        check = self.run_check({}, **RECORD)
        self.assertEqual((check.status, check.refused), ('no_crop', False))
        self.assertEqual(check.fields['server_check_status'], 'no_crop')

    def test_enforce_fails_closed(self):
        with patch(DESCRIBE, side_effect=RuntimeError('unavailable')):
            self.assertEqual(self.run_check({'face_crop': _picture()}, **ENFORCE).status, 'unavailable')
            self.assertTrue(self.run_check({'face_crop': _picture()}, **ENFORCE).refused)
        self.assertTrue(self.run_check({}, **ENFORCE).refused)
        self.assertTrue(self.run_check({'face_crop': 'junk'}, **ENFORCE).refused)
        with patch(DESCRIBE, return_value=None):
            self.assertEqual(self.run_check({'face_crop': _picture()}, **ENFORCE).status, 'no_face')
        with patch(DESCRIBE, side_effect=ValueError('boom')):
            self.assertEqual(self.run_check({'face_crop': _picture()}, **ENFORCE).status, 'error')

    def test_distances_and_limits(self):
        with patch(DESCRIBE, return_value=_capture(0.2)):
            check = self.run_check({'face_crop': _picture()}, **ENFORCE)
        self.assertEqual(check.status, 'ok')
        self.assertAlmostEqual(check.client_distance, 0.2, places=5)
        self.assertAlmostEqual(check.reference_distance, 0.2, places=5)
        self.assertFalse(check.refused)
        with patch(DESCRIBE, return_value=_capture(0.5)):
            self.assertTrue(self.run_check({'face_crop': _picture()}, **ENFORCE).refused)  # client distance 0.5 > 0.45
        with patch(DESCRIBE, return_value=_capture(0.5)):
            self.assertFalse(self.run_check({'face_crop': _picture()}, FACE_SERVER_CROP_MAX_CLIENT_DISTANCE=0.55, **ENFORCE).refused)
        with patch(DESCRIBE, return_value=[0.0] * 64):
            self.assertTrue(self.run_check({'face_crop': _picture()}, **ENFORCE).refused)  # wrong length: no distance

    def test_the_mode_and_limits_in_effect_are_recorded(self):
        check = self.run_check({}, FACE_SERVER_CROP_MAX_CLIENT_DISTANCE=0.4, **RECORD)
        self.assertEqual(check.fields['server_check_mode'], 'record')
        self.assertEqual(check.fields['server_max_client_distance'], 0.4)
        self.assertEqual(check.fields['server_max_reference_distance'], 0.60)

    def test_someone_who_has_not_agreed_to_the_v3_notice_is_skipped_never_refused(self):
        for version, acknowledged in (('v2', ''), ('', ''), ('v1', '')):
            registration = SimpleNamespace(face_embedding=REGISTERED, consent_text_version=version,
                                           notice_acknowledged_version=acknowledged)
            with self.subTest(version), patch(DESCRIBE) as describe, override_settings(**ENFORCE):
                check = server.evaluate(registration, REGISTERED, {'face_crop': _picture()})
                describe.assert_not_called()                     # the picture is not looked at
            self.assertEqual((check.status, check.refused), ('no_notice', False))
            self.assertEqual(check.fields['server_check_mode'], 'enforce')
        agreed = SimpleNamespace(face_embedding=REGISTERED, consent_text_version='v2', notice_acknowledged_version='v3')
        with override_settings(**ENFORCE):
            self.assertEqual(server.evaluate(agreed, REGISTERED, {}).status, 'no_crop')   # agreed later: checked


NOTICE_NEEDED = 'apps.attendance.services_face_notice.notice_needed_for'


class SignalsTests(SimpleTestCase):
    def test_picture_is_accepted_bounded_and_encrypted_in_the_cache(self):
        self.assertEqual(clean_signals({'face_crop': 'abc'})['face_crop'], 'abc')
        with self.assertRaises(SignalsError):
            clean_signals({'face_crop': 'x' * 64_001})
        with self.assertRaises(SignalsError):
            clean_signals({'face_crop': ['not', 'text']})
        employee = SimpleNamespace(pk='emp-1')
        crop = _picture()
        with released(), override_settings(**RECORD), patch(NOTICE_NEEDED, return_value=False):
            self.assertIn('face_crop', store_signals(employee, 'session-123456', {'face_crop': crop}))
        stored = cache.get('face-capture-signals:emp-1:session-123456')
        self.assertNotIn(crop[:40], stored)

    def test_the_picture_is_dropped_unread_while_the_check_is_off(self):
        employee = SimpleNamespace(pk='emp-2')
        with override_settings(FACE_SERVER_CROP_CHECK='off'):
            kept = store_signals(employee, 'session-off-1', {'face_crop': _picture(), 'passive_liveness_score': 0.9})
        self.assertEqual(sorted(kept), ['passive_liveness_model', 'passive_liveness_score'])
        self.assertNotIn('face_crop', server_signals(employee, 'session-off-1'))
        with override_settings(FACE_SERVER_CROP_CHECK='off'):
            self.assertEqual(store_signals(employee, 'session-off-2', {'face_crop': _picture()}), {})
        self.assertIsNone(cache.get('face-capture-signals:emp-2:session-off-2'))     # nothing stored at all

    def test_the_picture_is_dropped_for_someone_who_has_not_agreed_to_the_notice(self):
        employee = SimpleNamespace(pk='emp-3')
        with released(), override_settings(**ENFORCE), patch(NOTICE_NEEDED, return_value=True):
            self.assertEqual(store_signals(employee, 'session-nn-1', {'face_crop': _picture()}), {})
        self.assertIsNone(cache.get('face-capture-signals:emp-3:session-nn-1'))


@released()
class ConsentVersionTests(SimpleTestCase):
    @stored_off()
    def test_v3_only_while_the_check_is_on(self, _stored):
        for value, expected in [('off', 'v2'), ('record', 'v3'), ('enforce', 'v3'), ('nonsense', 'v2')]:
            with self.subTest(value), override_settings(FACE_SERVER_CROP_CHECK=value):
                self.assertEqual(current_consent_text_version(), expected)


@released()
class PunchIntegrationTests(FaceUpgradeTestBase):
    def setUp(self):
        super().setUp()
        # Registered under the v3 notice (describes this check); the v2 case is test_v2_registration_is_skipped.
        FaceRegistrationRequest.objects.filter(pk=self.registration.pk).update(consent_text_version='v3')

    def punch_with(self, embedding, signals=None):
        if signals is not None:
            store_signals(self.employee, f's-{self.session + 1}', signals)
        return self._face_punch(embedding)

    def last_attempt(self):
        return FaceVerificationAttempt.objects.order_by('-created_at').first()

    def test_off_changes_nothing(self):
        self.assertEqual(self.punch_with(_capture(0.3), {'face_crop': _picture()}).status_code, 200)
        self.assertEqual(self.last_attempt().server_check_status, '')

    @override_settings(**RECORD)
    def test_record_writes_numbers_but_never_decides(self):
        self.assertEqual(self.punch_with(_capture(0.3)).status_code, 200)  # no picture at all
        attempt = self.last_attempt()
        self.assertTrue(attempt.is_match)
        self.assertEqual(attempt.server_check_status, 'no_crop')

    @override_settings(**ENFORCE)
    def test_enforce_refuses_a_punch_without_a_picture(self):
        response = self.punch_with(_capture(0.3))
        self.assertNotEqual(response.status_code, 200)
        attempt = self.last_attempt()
        self.assertEqual(attempt.rejection_reason, FaceVerificationAttempt.REJECTION_SERVER_CHECK)
        self.assertFalse(attempt.is_match)
        self.assertEqual(attempt.server_check_status, 'no_crop')

    @override_settings(**ENFORCE)
    def test_enforce_accepts_a_matching_picture_and_keeps_only_numbers(self):
        with patch(DESCRIBE, return_value=_capture(0.25)):
            self.assertEqual(self.punch_with(_capture(0.3), {'face_crop': _picture()}).status_code, 200)
        attempt = self.last_attempt()
        self.assertTrue(attempt.is_match)
        self.assertEqual(attempt.server_check_status, 'ok')
        self.assertIsNotNone(attempt.server_client_distance)
        self.assertIsNotNone(attempt.server_check_ms)
        stored = {field.name: getattr(attempt, field.name) for field in attempt._meta.fields}
        self.assertFalse(any(isinstance(value, str) and len(value) > 1000 for value in stored.values()))

    @override_settings(**ENFORCE)
    def test_enforce_refuses_numbers_that_did_not_come_from_this_face(self):
        with patch(DESCRIBE, return_value=_capture(0.9, axis=5)):
            response = self.punch_with(_capture(0.3), {'face_crop': _picture()})
        self.assertNotEqual(response.status_code, 200)
        self.assertEqual(self.last_attempt().rejection_reason, FaceVerificationAttempt.REJECTION_SERVER_CHECK)

    @override_settings(**ENFORCE)
    def test_the_attempt_row_records_the_mode_and_limits(self):
        with patch(DESCRIBE, return_value=_capture(0.25)):
            self.punch_with(_capture(0.3), {'face_crop': _picture()})
        attempt = self.last_attempt()
        self.assertEqual(attempt.server_check_mode, 'enforce')
        self.assertEqual((attempt.server_max_client_distance, attempt.server_max_reference_distance), (0.45, 0.60))

    def test_off_records_no_mode(self):
        self.punch_with(_capture(0.3))
        self.assertEqual(self.last_attempt().server_check_mode, '')
        self.assertIsNone(self.last_attempt().server_max_client_distance)

    @override_settings(**ENFORCE)
    def test_v2_registration_is_skipped_not_refused_and_its_picture_never_kept(self):
        FaceRegistrationRequest.objects.filter(pk=self.registration.pk).update(consent_text_version='v2')
        with patch(DESCRIBE) as describe:
            response = self.punch_with(_capture(0.3), {'face_crop': _picture()})
        self.assertEqual(response.status_code, 200, response.data)
        describe.assert_not_called()
        attempt = self.last_attempt()
        self.assertTrue(attempt.is_match)
        self.assertEqual(attempt.server_check_status, 'no_notice')
        self.assertEqual(attempt.rejection_reason, '')

    @override_settings(**RECORD)
    def test_report_section(self):
        with patch(DESCRIBE, return_value=_capture(0.25)):
            self.punch_with(_capture(0.3), {'face_crop': _picture()})
        out = StringIO()
        call_command('face_clockin_report', stdout=out)
        self.assertIn('[Server face check]', out.getvalue())
        self.assertIn('ok=1', out.getvalue())
        self.assertIn('would refuse 0 of 1', out.getvalue())


MODEL_DIR = os.environ.get('FACE_SERVER_TEST_MODEL_DIR', '')


class ModelFileTests(SimpleTestCase):
    def setUp(self):
        server._DlibModels.reset()
        self.addCleanup(server._DlibModels.reset)
        self.directory = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.directory, True)

    def test_missing_or_tampered_files_mean_unavailable(self):
        with override_settings(FACE_SERVER_MODEL_DIR=self.directory):
            for name, _hash in server.MODEL_FILES.values():
                Path(self.directory, name).write_bytes(b'not the real model')
            with self.assertRaises(RuntimeError):
                server._DlibModels.describe(Image.new('RGB', (160, 160)))

    def test_check_command_reports_missing_files(self):
        with override_settings(FACE_SERVER_MODEL_DIR=self.directory), self.assertRaises(CommandError):
            call_command('face_server_models', '--check', stdout=StringIO())

    def test_download_with_a_wrong_checksum_writes_nothing(self):
        class Response:
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def raise_for_status(self): return None
            def iter_content(self, chunk_size): yield b'evil bytes'
        with override_settings(FACE_SERVER_MODEL_DIR=self.directory), patch('requests.get', return_value=Response()):
            with self.assertRaises(CommandError):
                call_command('face_server_models', stdout=StringIO())
        self.assertEqual([p for p in os.listdir(self.directory) if not p.startswith('.')], [])


@skipUnless(MODEL_DIR and Path(MODEL_DIR).is_dir(), 'set FACE_SERVER_TEST_MODEL_DIR to the downloaded dlib model files')
class RealModelTests(SimpleTestCase):
    def setUp(self):
        server._DlibModels.reset()
        self.addCleanup(server._DlibModels.reset)

    @override_settings(FACE_SERVER_MODEL_DIR=MODEL_DIR)
    def test_real_files_verify_load_and_find_no_face_in_a_blank_picture(self):
        out = StringIO()
        call_command('face_server_models', '--check', stdout=out)
        self.assertIn('ready', out.getvalue())
        self.assertIsNone(server._DlibModels.describe(Image.new('RGB', (160, 160), (128, 128, 128))))
        check = server.evaluate(SimpleNamespace(face_embedding=REGISTERED), REGISTERED, {'face_crop': _picture()}) \
            if server.mode() != 'off' else None
        self.assertIsNone(check)  # mode is off in this test: evaluate does nothing
