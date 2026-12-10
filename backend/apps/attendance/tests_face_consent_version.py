"""
Phase 7.4 / audit M1: the Face consent versions are defined in apps.attendance.models (FACE_CONSENT_TEXT_VERSION = v2,
FACE_CONSENT_TEXT_VERSION_SERVER_CHECK = v3).

The frontend holds the WORDING in frontend/lib/faceApi/consentText.ts (no version there) and, in consentNotice.ts, the
version that goes with each wording: the browser sends the version of the notice it actually displayed, and the server
stores it after checking it is a known one (and refuses v2 while the server face check is on - tests_face_notice.py).
What could drift: the wording changing without a version bump, or the frontend's two values differing from the
backend's. This module pins a hash of each wording to its version and checks the two values. Changing released wording
makes these tests fail until a NEW version is added with its hash - older versions stay in the table, so an old
registration's stored version still maps to the wording it agreed to.

Stored versions are proven against the real endpoints in tests_face_registration.py, tests_face_mode_matrix.py and
tests_face_notice.py. These tests need no database.
"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

from django.test import SimpleTestCase

from apps.attendance import models as attendance_models
from apps.attendance.models import FACE_CONSENT_TEXT_VERSION

_BACKEND_ROOT = Path(attendance_models.__file__).resolve().parents[2]
_CONSENT_TS = _BACKEND_ROOT.parent / 'frontend' / 'lib' / 'faceApi' / 'consentText.ts'
_NOTICE_TS = _BACKEND_ROOT.parent / 'frontend' / 'lib' / 'faceApi' / 'consentNotice.ts'

# version -> sha256 of "<employee notice>\n<HR notice>" exactly as written in consentText.ts.
# To change the wording: bump FACE_CONSENT_TEXT_VERSION in models.py, then ADD a row here (never edit an old one).
PINNED_WORDING_SHA256 = {
    'v2': '6e6e438d76a0578493899c9c57a979251c39013baf73b1b3acf0a0ba1d783660',
    # v3 (prepared 2026-12-04, plan Phase 3): the *_V3 notices - used only while the server face check is on. Re-pinned
    # 2026-12-09 BEFORE release (audit M3: the picture is kept encrypted for up to 3 minutes, not "never stored");
    # v3 had never been shown to anyone, so no stored row refers to the earlier wording. Once released, never edit.
    'v3': '943d9e4895235cef13a9e08b7bfdde69d4119d16be0f86ddc5b87ca6193aa2ae',
}


def _notice(source: str, name: str) -> str:
    # Up to the closing quote + semicolon, so a ";" inside the wording cannot cut the notice short.
    match = re.search(r'export const ' + name + r'\s*=\s*(.*?");', source, re.S)
    assert match, f'{name} not found in consentText.ts'
    return ''.join(re.findall(r'"([^"]*)"', match.group(1)))


def _wording_hash(suffix: str = '') -> str:
    source = _CONSENT_TS.read_text(encoding='utf8')
    text = _notice(source, 'FACE_CONSENT_NOTICE_EMPLOYEE' + suffix) + '\n' + _notice(source, 'FACE_CONSENT_NOTICE_HR' + suffix)
    return hashlib.sha256(text.encode('utf8')).hexdigest()


class ConsentVersionSingleSourceTests(SimpleTestCase):
    def test_the_current_version_is_the_one_the_wording_was_pinned_under(self):
        self.assertEqual(FACE_CONSENT_TEXT_VERSION, 'v2')
        self.assertIn(FACE_CONSENT_TEXT_VERSION, PINNED_WORDING_SHA256)

    def test_wording_matches_the_hash_pinned_for_the_current_version(self):
        self.assertEqual(
            _wording_hash(), PINNED_WORDING_SHA256[FACE_CONSENT_TEXT_VERSION],
            'The consent wording in frontend/lib/faceApi/consentText.ts changed. Bump FACE_CONSENT_TEXT_VERSION in '
            'apps/attendance/models.py and add the new hash for the new version to PINNED_WORDING_SHA256.',
        )

    def test_the_prepared_v3_wording_matches_its_pinned_hash(self):
        self.assertEqual(attendance_models.FACE_CONSENT_TEXT_VERSION_SERVER_CHECK, 'v3')
        self.assertEqual(
            _wording_hash('_V3'), PINNED_WORDING_SHA256['v3'],
            'The v3 consent wording changed. Add a new version instead of editing a pinned one.',
        )

    def test_the_wording_file_holds_no_version(self):
        source = _CONSENT_TS.read_text(encoding='utf8')
        self.assertNotIn('FACE_CONSENT_TEXT_VERSION', re.sub(r'//.*', '', source))  # comments may mention it; code may not
        self.assertNotRegex(re.sub(r'//.*', '', source), r'["\']v\d+["\']')

    def test_the_frontend_versions_equal_the_backend_constants(self):
        source = _NOTICE_TS.read_text(encoding='utf8')
        for name, expected in (('CONSENT_VERSION_BASE', FACE_CONSENT_TEXT_VERSION),
                               ('CONSENT_VERSION_SERVER_CHECK', attendance_models.FACE_CONSENT_TEXT_VERSION_SERVER_CHECK)):
            with self.subTest(name):
                match = re.search(r'export const ' + name + r'\s*=\s*"([^"]*)";', source)
                self.assertIsNotNone(match, f'{name} not found in consentNotice.ts')
                self.assertEqual(match.group(1), expected)
        self.assertEqual(set(attendance_models.KNOWN_CONSENT_TEXT_VERSIONS), set(PINNED_WORDING_SHA256))

    def test_both_registration_endpoints_store_the_validated_version_the_browser_displayed(self):
        for relative in ('views/face_registration.py', 'views/face_registration_hr.py'):
            with self.subTest(relative):
                source = (_BACKEND_ROOT / 'apps' / 'attendance' / relative).read_text(encoding='utf8')
                self.assertIn("consent_text_version=data['consent_text_version']", source)
                self.assertIn("outdated_consent_response(data['consent_text_version'])", source)

    def test_no_backend_code_writes_a_hard_coded_consent_version(self):
        offenders = []
        for path in (_BACKEND_ROOT / 'apps').rglob('*.py'):
            relative = path.relative_to(_BACKEND_ROOT).as_posix()
            if '/migrations/' in relative or 'tests' in path.name or '/tests/' in relative:
                continue
            for number, line in enumerate(path.read_text(encoding='utf8').splitlines(), start=1):
                if re.search(r"consent_text_version\s*=\s*['\"]v\d+['\"]", line):
                    offenders.append(f'{relative}:{number}')
        self.assertEqual(offenders, [], 'consent_text_version must be the validated version the browser displayed')

    def test_the_model_field_has_no_choices_so_old_versions_stay_valid(self):
        field = attendance_models.FaceRegistrationRequest._meta.get_field('consent_text_version')
        self.assertFalse(field.choices)
        self.assertEqual(field.max_length, 20)
