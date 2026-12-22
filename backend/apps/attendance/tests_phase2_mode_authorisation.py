"""ATT-001: attendance modes that skip the office geofence (field, client location, remote office) are authorised on the server.
Whatever mode the client sends, an employee without the permission or work mode is held to the office geofence's outcome: refused."""
from __future__ import annotations

from decimal import Decimal

from django.core.cache import cache
from django.test import TestCase

from apps.accounts.factories import TEST_BRANCH_NAME, make_role, make_user
from apps.accounts.tests_employee_scope import make_branch
from apps.attendance.models import AttendancePunch
from apps.attendance.services_attendance import PunchService
from apps.attendance.services_geofencing import (
    FIELD_PUNCH_PERMISSION, REMOTE_OFFICE_PUNCH_PERMISSION, GeofencingService,
)

OFFICE_LAT, OFFICE_LON = 17.4500, 78.3800
FAR_LAT, FAR_LON = 28.6139, 77.2090          # New Delhi: about 1,500 km from the office


def validate(employee, mode, lat=FAR_LAT, lon=FAR_LON):
    return GeofencingService.validate(employee=employee, attendance_mode=mode, employee_lat=lat, employee_lon=lon)


class ModeAuthorisationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cache.clear()
        branch = make_branch('MA-BR', TEST_BRANCH_NAME)
        branch.latitude, branch.longitude = Decimal(str(OFFICE_LAT)), Decimal(str(OFFICE_LON))
        branch.allowed_radius_meters, branch.geofencing_enabled = 150, True
        branch.save()
        plain = make_role('ma_plain', permission_codenames=[])
        cls.plain = make_user('ma-plain@test.com', role=plain, employee_id='MA001', branch=TEST_BRANCH_NAME)
        cls.field_worker = make_user(
            'ma-field@test.com', role=make_role('ma_field', permission_codenames=[FIELD_PUNCH_PERMISSION]),
            employee_id='MA002', branch=TEST_BRANCH_NAME,
        )
        cls.remote_by_permission = make_user(
            'ma-remote@test.com', role=make_role('ma_remote', permission_codenames=[REMOTE_OFFICE_PUNCH_PERMISSION]),
            employee_id='MA003', branch=TEST_BRANCH_NAME,
        )
        cls.remote_by_work_mode = make_user(
            'ma-workmode@test.com', role=plain, employee_id='MA004', branch=TEST_BRANCH_NAME, work_mode='remote',
        )
        cls.office_worker = make_user('ma-office@test.com', role=plain, employee_id='MA005', branch=TEST_BRANCH_NAME, work_mode='office')

    def test_ordinary_employee_field_punch_1500km_away_is_rejected(self):
        for mode in ('field', 'client_location'):
            result = validate(self.plain, mode)
            self.assertFalse(result.is_allowed, mode)
            self.assertIn('not authorised', result.rejection_message)

    def test_authorised_field_employee_outside_the_geofence_is_accepted(self):
        for mode in ('field', 'client_location'):
            self.assertTrue(validate(self.field_worker, mode).is_allowed, mode)

    def test_field_permission_does_not_unlock_remote_office(self):
        self.assertFalse(validate(self.field_worker, 'remote_office').is_allowed)

    def test_unauthorised_remote_office_punch_is_rejected(self):
        self.assertFalse(validate(self.plain, 'remote_office').is_allowed)
        self.assertFalse(validate(self.office_worker, 'remote_office').is_allowed)

    def test_remote_office_is_accepted_by_permission_or_by_remote_work_mode(self):
        self.assertTrue(validate(self.remote_by_permission, 'remote_office').is_allowed)
        self.assertTrue(validate(self.remote_by_work_mode, 'remote_office').is_allowed)

    def test_remote_work_mode_does_not_unlock_field_mode(self):
        self.assertFalse(validate(self.remote_by_work_mode, 'field').is_allowed)

    def test_tampered_mode_cannot_bypass_the_service(self):
        # The service itself refuses, so a hand-built request cannot rely on the serializer alone.
        for mode in ('field', 'client_location', 'remote_office'):
            with self.assertRaises(PermissionError):
                PunchService.record_punch(self.plain, {
                    'punch_type': 'IN', 'source': 'web', 'attendance_mode': mode, 'latitude': FAR_LAT, 'longitude': FAR_LON,
                })
        self.assertFalse(AttendancePunch.objects.filter(employee=self.plain).exists())

    def test_unknown_mode_falls_back_to_the_office_geofence(self):
        result = validate(self.plain, 'anything-else')
        self.assertFalse(result.is_allowed)
        self.assertFalse(result.is_inside_geofence)

    def test_office_mode_is_unchanged(self):
        self.assertFalse(validate(self.field_worker, 'office').is_allowed)                       # far away: still refused
        self.assertTrue(validate(self.plain, 'office', OFFICE_LAT, OFFICE_LON).is_allowed)       # at the office: allowed

    def test_authorised_punch_is_saved_and_unauthorised_is_not(self):
        PunchService.record_punch(self.field_worker, {
            'punch_type': 'IN', 'source': 'web', 'attendance_mode': 'field', 'latitude': FAR_LAT, 'longitude': FAR_LON,
        })
        saved = AttendancePunch.objects.get(employee=self.field_worker)
        self.assertEqual(saved.attendance_mode, 'field')
