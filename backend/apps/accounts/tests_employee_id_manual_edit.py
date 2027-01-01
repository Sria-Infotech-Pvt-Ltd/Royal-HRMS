"""
Manual employee_id correction on EmployeeDetailView PUT/PATCH
(_update_fields in apps/accounts/views/employees_detail.py) — locked behind
settings.edit (not the plain employees.edit this view otherwise requires),
validated as unique and numeric. A Permanent ID must sit in the 7-digit
90-series range and a higher number moves the series on; every other type
keeps the 8-digit rule and is only warned (never blocked) when the new ID
falls outside its configured range.

All of that only while onboarding is still open: once it is complete the ID
is permanent and nobody can change it here (user decision, 30 Dec 2026).
"""
from __future__ import annotations

import datetime

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user, TEST_BRANCH_NAME
from apps.accounts.models import AuditLog, EmployeeCodeSeries, HireAction, OrgUnit, Position, User


class EmployeeIdManualEditTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.admin_role = make_role('id_edit_admin', permission_codenames=['employees.edit', 'employees.view', 'settings.edit'])
        self.admin = make_user('id-edit-admin@test.com', role=self.admin_role, branch=TEST_BRANCH_NAME)
        self.hr_role = make_role('id_edit_hr', permission_codenames=['employees.edit', 'employees.view'])
        self.hr_only = make_user('id-edit-hr@test.com', role=self.hr_role, branch=TEST_BRANCH_NAME)
        # An existing Permanent employee still on the old 8-digit number, about to be corrected to the payroll sheet.
        self.employee = make_user('id-edit-target@test.com', employee_type='Permanent', employee_id='10000050', branch=TEST_BRANCH_NAME,
                                  onboarding_status=User.ONBOARDING_PENDING)
        self.permanent, _ = EmployeeCodeSeries.objects.update_or_create(
            employment_type='Permanent',
            defaults={'range_start': 9000000, 'range_end': 9099999, 'next_sequence': 9000072},
        )
        EmployeeCodeSeries.objects.update_or_create(
            employment_type='Contract',
            defaults={'range_start': 20000000, 'range_end': 29999999, 'next_sequence': 20000001},
        )
        self.client.force_authenticate(user=self.admin)

    def _set_id(self, employee, new_id):
        return self.client.patch(reverse('employee-detail', args=[employee.employee_id]), {'employee_id': new_id}, format='json')

    def test_settings_edit_holder_can_correct_an_employee_id(self):
        resp = self._set_id(self.employee, '9000024')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.employee.refresh_from_db()
        self.assertEqual(self.employee.employee_id, '9000024')

    def test_once_onboarding_is_complete_nobody_can_change_the_id(self):
        User.objects.filter(pk=self.employee.pk).update(onboarding_status=User.ONBOARDING_COMPLETE)
        for person in (self.admin, self.hr_only):
            with self.subTest(person=person.email):
                self.client.force_authenticate(user=person)
                resp = self._set_id(self.employee, '9000024')
                self.assertEqual(resp.status_code, 409)
                self.assertIn('permanent', resp.data['data']['employee_id'])
        self.employee.refresh_from_db()
        self.permanent.refresh_from_db()
        self.assertEqual((self.employee.employee_id, self.permanent.next_sequence), ('10000050', 9000072))

    def test_audit_log_keeps_previous_and_updated_number(self):
        self._set_id(self.employee, '9000024')
        log = AuditLog.objects.get(action='employee_updated', object_id=str(self.employee.id))
        self.assertEqual(log.changes['employee_id'], {'from': '10000050', 'to': '9000024'})

    def test_primary_key_and_linked_records_are_untouched(self):
        report = make_user('id-edit-report@test.com', reporting_manager=self.employee, branch=TEST_BRANCH_NAME)
        pk_before = self.employee.pk
        self._set_id(self.employee, '9000024')
        self.employee.refresh_from_db()
        report.refresh_from_db()
        self.assertEqual(self.employee.pk, pk_before)
        self.assertEqual(report.reporting_manager_id, pk_before)
        self.assertEqual(self.employee.email, 'id-edit-target@test.com')

    def test_plain_employees_edit_without_settings_edit_is_forbidden(self):
        self.client.force_authenticate(user=self.hr_only)
        resp = self._set_id(self.employee, '9000024')
        self.assertEqual(resp.status_code, 403)
        self.employee.refresh_from_db()
        self.assertEqual(self.employee.employee_id, '10000050')

    def test_alphabetic_value_rejected(self):
        self.assertEqual(self._set_id(self.employee, 'EMP123').status_code, 400)

    def test_permanent_id_outside_the_90_series_is_refused(self):
        for bad in ('90000024', '9100024', '1234567', '09000024', '900024'):
            with self.subTest(bad=bad):
                resp = self._set_id(self.employee, bad)
                self.assertEqual(resp.status_code, 400)
                self.assertIn('9000001', resp.data['message'])
        self.employee.refresh_from_db()
        self.assertEqual(self.employee.employee_id, '10000050')

    def test_90_series_is_refused_for_other_employment_types(self):
        contractor = make_user('id-edit-contract@test.com', employee_type='Contract', employee_id='20000005', branch=TEST_BRANCH_NAME,
                               onboarding_status=User.ONBOARDING_PENDING)
        self.assertEqual(self._set_id(contractor, '9000024').status_code, 400)

    def test_duplicate_id_rejected(self):
        make_user('id-edit-other@test.com', employee_id='9000037', employee_type='Permanent', branch=TEST_BRANCH_NAME)
        self.assertEqual(self._set_id(self.employee, '9000037').status_code, 400)

    def test_duplicate_of_an_inactive_employee_rejected(self):
        make_user('id-edit-left@test.com', employee_id='9000037', employee_type='Permanent', is_active=False, branch=TEST_BRANCH_NAME)
        self.assertEqual(self._set_id(self.employee, '9000037').status_code, 400)

    def test_number_reserved_by_a_hire_in_progress_rejected(self):
        position = Position.objects.create(org_unit=OrgUnit.objects.create(name='Ops'), title='Analyst', grade='L1')
        HireAction.objects.create(
            reason=HireAction.REASON_NEW_POSITION, effective_from=datetime.date.today(), position=position,
            employment_type='Permanent', reserved_employee_id='9000072',
        )
        resp = self._set_id(self.employee, '9000072')
        self.assertEqual(resp.status_code, 400)
        self.assertIn('reserved', resp.data['message'].lower())

    def test_higher_manual_number_advances_the_series(self):
        self._set_id(self.employee, '9000080')
        self.permanent.refresh_from_db()
        self.assertEqual(self.permanent.next_sequence, 9000081)
        self.assertEqual(EmployeeCodeSeries.generate_employee_id_for_type('Permanent'), '9000081')

    def test_number_inside_an_existing_gap_leaves_the_series_alone(self):
        self._set_id(self.employee, '9000024')
        self.permanent.refresh_from_db()
        self.assertEqual(self.permanent.next_sequence, 9000072)

    def test_a_higher_number_changed_back_is_never_issued_again(self):
        self._set_id(self.employee, '9000080')
        self.employee.refresh_from_db()
        self._set_id(self.employee, '9000024')
        self.assertEqual(EmployeeCodeSeries.generate_employee_id_for_type('Permanent'), '9000081')

    def test_id_outside_other_worker_types_range_is_warned_not_blocked(self):
        contractor = make_user('id-edit-contract2@test.com', employee_type='Contract', employee_id='20000006', branch=TEST_BRANCH_NAME,
                               onboarding_status=User.ONBOARDING_PENDING)
        resp = self._set_id(contractor, '50000001')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertIn('outside', resp.data['message'].lower())
        contractor.refresh_from_db()
        self.assertEqual(contractor.employee_id, '50000001')

    def test_other_worker_types_still_need_8_digits(self):
        contractor = make_user('id-edit-contract3@test.com', employee_type='Contract', employee_id='20000007', branch=TEST_BRANCH_NAME,
                               onboarding_status=User.ONBOARDING_PENDING)
        self.assertEqual(self._set_id(contractor, '2000008').status_code, 400)

    def test_unchanged_id_is_rejected_as_no_updatable_fields(self):
        # Same convention as every other field here (e.g. phone/email):
        # resubmitting the current value with nothing else in the payload
        # isn't a real update.
        self.assertEqual(self._set_id(self.employee, self.employee.employee_id).status_code, 400)
