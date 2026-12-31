"""A colleague's face must not be accepted for this employee's punch (services_face_colleagues).

Distances are exact: vectors differ from the employee's registration in one component, or along the line to the colleague."""
from __future__ import annotations

import datetime
from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.test import override_settings

from apps.accounts.factories import make_role, make_user
from apps.attendance import services_face_colleagues
from apps.attendance.models import AttendancePunch, FaceRegistrationRequest, FaceVerificationAttempt
from apps.attendance.tests_face_templates import REGISTERED, FaceUpgradeTestBase, _capture


class ColleagueFaceTests(FaceUpgradeTestBase):
    def _colleague(self, distance: float, email: str = 'colleague@test.com', **fields):
        """Another employee whose registered face is `distance` away from this employee's."""
        user = make_user(email, role=make_role('employee'), password='TestPass123!', date_of_joining=datetime.date(2020, 1, 1))
        defaults = {'status': FaceRegistrationRequest.STATUS_APPROVED, 'is_active': True}
        FaceRegistrationRequest.objects.create(
            employee=user, face_embedding=_capture(distance), liveness_passed=True, liveness_score=0.9, **{**defaults, **fields},
        )
        return user

    def _assert_refused(self, resp):
        self.assertEqual(resp.status_code, 403, resp.data)
        self.assertFalse(AttendancePunch.objects.filter(employee=self.employee).exists())
        attempt = FaceVerificationAttempt.objects.get(employee=self.employee)
        self.assertFalse(attempt.is_match)
        self.assertEqual(attempt.rejection_reason, FaceVerificationAttempt.REJECTION_FITS_SOMEONE_ELSE)

    def test_a_colleagues_face_within_the_limit_is_refused(self):
        """The production bug: 0.50 from this employee passes the 0.55 limit, but it is plainly the colleague (0.02 away)."""
        colleague = self._colleague(0.52)
        resp = self._face_punch(_capture(0.50))
        self._assert_refused(resp)
        self.assertNotIn(colleague.full_name, str(resp.data))    # never says whose face it was

    @override_settings(FACE_COLLEAGUE_CHECK=False)
    def test_the_same_face_was_accepted_without_the_check(self):
        self._colleague(0.52)
        self.assertEqual(self._face_punch(_capture(0.50)).status_code, 200)

    def test_punching_out_is_protected_too(self):
        self.assertEqual(self._face_punch(_capture(0.10)).status_code, 200)
        self._colleague(0.52)
        self.assertEqual(self._face_punch(_capture(0.50), punch_type='OUT').status_code, 403)

    def test_the_employees_own_face_is_still_accepted(self):
        self._colleague(0.80)
        self.assertEqual(self._face_punch(_capture(0.35)).status_code, 200)       # 0.35 from own, 0.45 from the colleague

    def test_too_close_to_call_is_refused(self):
        self._colleague(0.81)
        self._assert_refused(self._face_punch(_capture(0.40)))                    # 0.40 against 0.41

    def test_only_usable_registrations_of_active_employees_count(self):
        self._colleague(0.52, 'old@test.com', is_active=False)
        self._colleague(0.52, 'pending@test.com', status=FaceRegistrationRequest.STATUS_PENDING, is_active=False)
        left = self._colleague(0.52, 'left@test.com')
        left.is_active = False
        left.save()
        self.assertEqual(self._face_punch(_capture(0.50)).status_code, 200)

    def test_one_person_with_two_accounts_can_still_punch(self):
        self._colleague(0.30)
        self.assertEqual(self._face_punch(_capture(0.25)).status_code, 200)

    def test_a_registration_made_after_the_first_check_is_seen_at_once(self):
        self.assertEqual(self._face_punch(_capture(0.10)).status_code, 200)       # fills the in-memory references
        colleague = self._colleague(0.52)
        self.assertEqual(self._face_punch(_capture(0.50), punch_type='OUT').status_code, 403)
        FaceRegistrationRequest.objects.filter(employee=colleague).delete()
        self.assertEqual(self._face_punch(_capture(0.501), punch_type='OUT').status_code, 200)

    def test_only_the_changed_registration_is_decrypted_again(self):
        """Or every punch that learns a template would make the next one wait for the whole company's faces."""
        first = self._colleague(0.52)
        services_face_colleagues.active_references()
        second = self._colleague(0.60, 'second@test.com')
        with mock.patch.object(services_face_colleagues, 'Reference', wraps=services_face_colleagues.Reference) as decrypted:
            references = services_face_colleagues.active_references()
        self.assertEqual(decrypted.call_count, 1)
        self.assertEqual({ref.employee_id for ref in references}, {self.employee.pk, first.pk, second.pk})

    @override_settings(FACE_MULTI_TEMPLATE_MATCHING=True)
    def test_an_extra_reference_does_not_let_the_colleague_in(self):
        self._template(0.40, axis=0)
        self._colleague(0.70)
        self._assert_refused(self._face_punch(_capture(0.68)))                    # 0.28 from the extra reference, 0.02 from the colleague

    def test_a_far_face_stays_an_ordinary_mismatch(self):
        self._colleague(0.90)
        self.assertEqual(self._face_punch(_capture(0.88)).status_code, 403)
        attempt = FaceVerificationAttempt.objects.get(employee=self.employee)
        self.assertEqual(attempt.rejection_reason, FaceVerificationAttempt.REJECTION_MISMATCH)

    def test_the_duplicate_report_lists_employee_ids_only(self):
        self._colleague(0.30)
        self._colleague(3.0, 'far@test.com')
        out = StringIO()
        call_command('face_duplicate_registrations', stdout=out)
        self.assertIn('Active Face IDs: 3; pairs within 0.5: 1', out.getvalue())
        self.assertNotIn('@', out.getvalue())
        self.assertEqual(len(REGISTERED), 128)
