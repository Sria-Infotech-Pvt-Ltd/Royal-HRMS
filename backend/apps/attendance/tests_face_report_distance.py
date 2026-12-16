"""Tests for the "Distance" lines of `face_clockin_report` (plan Phase 1A, _face_report_distance.py)."""
from __future__ import annotations

from io import StringIO

from django.core.management import call_command
from django.test import TestCase

from apps.accounts.factories import make_user
from apps.attendance.models import FaceCaptureTelemetry, FaceVerificationAttempt


def _run() -> str:
    out = StringIO()
    call_command('face_clockin_report', stdout=out)
    return out.getvalue()


def _distance(**overrides) -> dict:
    base = {
        'n': 10, 'ied_p10': 30.0, 'ied_p50': 44.0, 'ied_p90': 60.0, 'ied_box_p50': 0.42,
        'ratio_ok': 4, 'pixel_ok': 9, 'rescued': 5, 'newly_refused': 0, 'preview_too_far': 20, 'preview_rescued': 15,
    }
    base.update(overrides)
    return base


def _telemetry(user, session_id: str, details: dict, purpose: str = 'verify') -> FaceCaptureTelemetry:
    return FaceCaptureTelemetry.objects.create(
        employee=user, purpose=purpose, outcome='captured', duration_ms=5000, tf_backend='webgl',
        capture_session_id=session_id, details=details,
    )


def _attempt(user, session_id: str, distance: float, is_match: bool = True) -> None:
    FaceVerificationAttempt.objects.create(
        employee=user, source='web', capture_session_id=session_id, embedding_fingerprint='f' * 64,
        is_match=is_match, distance=distance,
    )


class FaceReportDistanceTests(TestCase):
    def setUp(self):
        self.user = make_user('distance-a@test.com', employee_id='EMP-DST-1', full_name='Hidden Name')

    def test_no_distance_data_prints_no_distance_lines(self):
        _telemetry(self.user, 's0', {'failure_reasons': {}})
        self.assertNotIn('Distance (', _run())

    def test_totals_rules_and_preview(self):
        _telemetry(self.user, 's1', {'distance': _distance()})
        _telemetry(self.user, 's2', {'distance': _distance(ied_p50=50.0, newly_refused=1)})
        out = _run()
        self.assertIn('Distance (2 sessions, 20 judged frames):', out)
        self.assertIn('median of session medians 47.0 px', out)
        self.assertIn('eye distance / face box width 0.42', out)
        self.assertIn('share-of-frame rule: 40.0%, pixel rule: 90.0%', out)
        self.assertIn('fine by pixels: 10', out)
        self.assertIn('refused by pixels: 1', out)
        self.assertIn('Live preview "too far" frames: 40, of which the pixel rule would accept 75.0%', out)

    def test_camera_sizes_and_switches(self):
        _telemetry(self.user, 's3', {
            'distance': _distance(), 'video_size': '1280x720',
            'distance_switches': {'hd_camera': True, 'roi_detect': False, 'pixel_gate': True, 'auto_zoom': False},
        })
        _telemetry(self.user, 's4', {'distance': _distance(), 'video_size': '640x480'})
        out = _run()
        self.assertIn('Camera resolution delivered: ', out)
        self.assertIn('1280x720=1', out)
        self.assertIn('640x480=1', out)
        self.assertIn('Sessions with distance switches on: hd_camera=1, pixel_gate=1', out)

    def test_server_match_by_eye_distance_bucket(self):
        _telemetry(self.user, 'near', {'distance': _distance(ied_p50=70.0)})
        _telemetry(self.user, 'far', {'distance': _distance(ied_p50=35.0)})
        _attempt(self.user, 'near', 0.30)
        _attempt(self.user, 'near', 0.34)
        _attempt(self.user, 'far', 0.45)
        _attempt(self.user, 'far', 0.62, is_match=False)
        out = _run()
        self.assertIn('Server match by eye distance', out)
        self.assertIn('32-40 px: 2 attempts, median 0.535, matched 50.0%', out)
        self.assertIn('65+ px: 2 attempts, median 0.320, matched 100.0%', out)

    def test_bad_values_are_ignored_not_crashing(self):
        _telemetry(self.user, 's5', {
            'distance': {'n': 'ten', 'ied_p50': 'x', 'ratio_ok': -3, 'pixel_ok': True},
            'video_size': 'x' * 100, 'distance_switches': ['not', 'a', 'dict'],
        })
        _telemetry(self.user, 's6', {'distance': 'not a dict'})
        out = _run()
        self.assertIn('Distance (1 sessions, 0 judged frames):', out)
        self.assertNotIn('Camera resolution delivered', out)

    def test_registration_sessions_are_not_counted(self):
        _telemetry(self.user, 'r1', {'distance': _distance()}, purpose='register')
        self.assertNotIn('Distance (', _run())

    def test_employees_are_never_named(self):
        _telemetry(self.user, 's7', {'distance': _distance()})
        _attempt(self.user, 's7', 0.3)
        out = _run()
        self.assertNotIn('Hidden Name', out)
        self.assertNotIn('distance-a@test.com', out)
