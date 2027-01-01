"""
"Edit full record" for somebody whose onboarding is complete: everything the form sends is stored, or nothing is.

Covers the fields that used to be dropped silently, the exact success message, a refused save leaving the record untouched, the
work setup, the audit of old and new values, and access (no login, no permission, another branch).
"""
from __future__ import annotations

import datetime

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.factories import TEST_BRANCH_NAME, make_role, make_user
from apps.accounts.models import AuditLog, EmployeeProfile, User
from apps.attendance.models import EmployeeWeeklyOffAssignment, WeeklyDayPolicy

SAVED = 'Employee details updated successfully.'
# What the screen sends for the parts of the record that live on the profile (made-up values).
PROFILE = {
    'salutation': 'Ms.', 'display_name': 'Asha Verma', 'nationality': 'Indian', 'place_of_birth': 'Hyderabad', 'gender': 'female',
    'marital_status': 'single', 'blood_group': 'B+', 'father_name': 'Ravi Verma', 'mother_name': 'Sita Verma', 'languages_known': 'English, Hindi',
    'current_address': '12 Sample Street', 'current_address_line2': 'Near the park', 'current_village': 'Kondapur', 'current_district': 'Hyderabad',
    'current_state': 'Telangana', 'current_pin_code': '500084', 'permanent_address': '9 Old Road', 'permanent_address_line2': 'First floor',
    'permanent_village': 'Miyapur', 'permanent_district': 'Hyderabad', 'permanent_state': 'Telangana', 'permanent_pin_code': '500049',
    'is_disabled': True, 'is_international_worker': True, 'passport_number': 'P1234567', 'passport_issue_date': '2020-01-01',
    'passport_expiry': '2030-01-01', 'passport_place_of_issue': 'Hyderabad', 'passport_country_of_issue': 'India',
    'emergency_name': 'Ravi Verma', 'emergency_relationship': 'Father', 'emergency_phone': '9876500001',
}


class _Record(TestCase):
    def setUp(self):
        cache.clear()
        self.hr = make_user('edit-hr@example.com', role=make_role('edit_hr', permission_codenames=['employees.view', 'employees.edit', 'attendance.create']),
                            branch=TEST_BRANCH_NAME, employee_id='32000001', full_name='Hr Person')
        self.manager = make_user('edit-manager@example.com', role=make_role('edit_manager', permission_codenames=['leave.approve']), branch=TEST_BRANCH_NAME, employee_id='32000002', full_name='Manager Person')
        self.employee = make_user('edit-employee@example.com', branch=TEST_BRANCH_NAME, employee_id='32000003', full_name='Asha Devi Verma',
                                  date_of_joining=datetime.date(2024, 5, 6), onboarding_status=User.ONBOARDING_COMPLETE)
        EmployeeProfile.objects.update_or_create(user=self.employee, defaults={'middle_name': 'Devi'})
        self.client = APIClient()
        self.client.force_authenticate(user=self.hr)
        self.url = reverse('employee-detail', args=[self.employee.employee_id])

    def _put(self, body, user=None):
        if user is not None:
            self.client.force_authenticate(user=user)
        return self.client.put(self.url, body, format='json')

    def _audit(self):
        return AuditLog.objects.get(action='employee_updated', object_id=str(self.employee.pk)).changes


class OwnRecordTests(_Record):
    """Who decides about one's own requests, and the notice one owes, is set by somebody else."""

    def setUp(self):
        super().setUp()
        User.objects.filter(pk=self.hr.pk).update(onboarding_status=User.ONBOARDING_COMPLETE, notice_period_days=60)
        self.hr.refresh_from_db()
        self.own = reverse('employee-detail', args=[self.hr.employee_id])

    def test_own_approvers_and_notice_are_refused_and_nothing_is_saved(self):
        for body in ({'dotted_line_manager_id': str(self.manager.pk)}, {'reporting_approver_id': str(self.manager.pk)},
                     {'hr_id': str(self.manager.pk)}, {'notice_period_days': 15}):
            with self.subTest(body=list(body)):
                response = self.client.put(self.own, {**body, 'phone': '9876500009'}, format='json')
                self.assertEqual(response.status_code, 403, response.data)
        after = User.objects.get(pk=self.hr.pk)
        self.assertEqual((after.dotted_line_manager, after.reporting_approver, after.notice_period_days), (None, None, 60))
        self.assertNotEqual(after.phone, '9876500009')

    def test_other_details_and_unchanged_values_are_still_saved(self):
        response = self.client.put(self.own, {'phone': '9876500009', 'notice_period_days': 60}, format='json')
        self.assertEqual(response.status_code, 200, response.data)

    def test_the_bulk_screen_leaves_out_the_person_who_uses_it(self):
        body = {'employee_ids': [self.hr.employee_id, self.employee.employee_id], 'manager_id': self.manager.employee_id}
        data = self.client.post(reverse('employee-bulk-assign-manager'), body, format='json').data['data']
        self.assertEqual(data['assigned'], [self.employee.employee_id])
        self.assertEqual([row['employee_id'] for row in data['skipped']], [self.hr.employee_id])


class SaveTests(_Record):
    def test_every_profile_field_the_form_sends_is_stored(self):
        response = self._put({**PROFILE, 'date_of_joining': '2024-05-06', 'employee_id': '32000003'})
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['message'], SAVED)
        profile = EmployeeProfile.objects.get(user=self.employee)
        stored = {field: getattr(profile, field) for field in PROFILE}
        stored = {field: value.isoformat() if isinstance(value, datetime.date) else value for field, value in stored.items()}
        self.assertEqual(stored, PROFILE)

    def test_the_saved_values_come_back_when_the_form_is_opened_again(self):
        self._put(PROFILE)
        data = self.client.get(self.url).data['data']
        self.assertEqual((data['first_name'], data['middle_name'], data['last_name']), ('Asha', 'Devi', 'Verma'))
        self.assertEqual(data['profile']['current_address'], '12 Sample Street')
        self.assertEqual(data['profile']['passport_place_of_issue'], 'Hyderabad')
        self.assertTrue(data['profile']['is_disabled'])
        self.assertNotIn('P1234567', str(data))   # the passport number itself is never returned

    def test_employment_terms_and_scheme_are_stored_and_audited_with_old_and_new_values(self):
        response = self._put({'probation_period_months': '1', 'notice_period_days': '60', 'attendance_scheme': 'flexible'})
        self.assertEqual(response.status_code, 200, response.data)
        self.employee.refresh_from_db()
        self.assertEqual((self.employee.probation_period_months, self.employee.notice_period_days, self.employee.attendance_scheme), (1, 60, 'flexible'))
        self.assertEqual(self._audit()['notice_period_days'], {'from': None, 'to': 60})

    def test_reporting_changes_are_audited_with_the_previous_and_the_new_person(self):
        self.assertEqual(self._put({'dotted_line_manager_id': str(self.manager.pk)}).status_code, 200)
        self.assertEqual(self._audit()['dotted_line_manager'], {'from': '', 'to': '32000002'})

    def test_a_reporting_manager_cannot_be_picked_by_hand(self):
        response = self._put({'reporting_manager_id': str(self.manager.pk), 'work_mode': 'remote'})
        self.assertEqual(response.status_code, 400)
        self.assertIn('organisation chart', response.data['message'])
        self.employee.refresh_from_db()
        self.assertEqual((self.employee.reporting_manager_id, self.employee.work_mode), (None, ''))

    def test_the_audit_names_changed_personal_fields_but_never_their_values(self):
        self._put({'place_of_birth': 'Warangal', 'gender': ''})
        changes = self._audit()
        self.assertEqual(changes['profile_fields'], ['place_of_birth'])
        self.assertNotIn('Warangal', str(changes))

    def test_a_manager_from_the_org_chart_sent_back_unchanged_stays_automatic(self):
        User.objects.filter(pk=self.employee.pk).update(reporting_manager=self.manager, reporting_manager_from_org_chart=True)
        self._put({'reporting_manager_id': str(self.manager.pk), 'place_of_birth': 'Warangal'})
        self.employee.refresh_from_db()
        self.assertTrue(self.employee.reporting_manager_from_org_chart)


class RefusedSaveTests(_Record):
    def test_a_refused_edit_changes_nothing_at_all(self):
        # The manager is checked after the profile was written: without one transaction the address would have stayed changed.
        response = self._put({'current_address': 'Changed', 'work_mode': 'remote', 'reporting_manager_id': str(self.employee.pk)})
        self.assertEqual(response.status_code, 400)
        self.assertTrue(response.data['message'])
        self.employee.refresh_from_db()
        self.assertEqual(self.employee.work_mode, '')
        self.assertEqual(EmployeeProfile.objects.get(user=self.employee).current_address, '')
        self.assertFalse(AuditLog.objects.filter(action='employee_updated').exists())

    def test_a_wrong_value_names_its_field(self):
        for body in ({'probation_period_months': 'soon'}, {'notice_period_days': 900}, {'attendance_scheme': 'whenever'}, {'weekly_off_policy': 'nope'}):
            with self.subTest(body=body):
                response = self._put(body)
                self.assertEqual(response.status_code, 400)
                self.assertIn(next(iter(body)), response.data['data'])

    def test_joining_date_and_employee_id_are_protected(self):
        for body in ({'date_of_joining': '2023-05-06'}, {'employee_id': '32000099'}, {'employee_id': ''}):
            with self.subTest(body=body):
                response = self._put({**body, 'place_of_birth': 'Warangal'})
                self.assertEqual(response.status_code, 409)
                self.assertIn(next(iter(body)), response.data['data'])
        self.assertEqual(EmployeeProfile.objects.get(user=self.employee).place_of_birth, '')


class WeeklyOffTests(_Record):
    def setUp(self):
        super().setUp()
        self.first, self.second = (WeeklyDayPolicy.objects.create(name=f'Edit Policy {n}', policy_code=f'EDITP{n}') for n in (1, 2))
        EmployeeWeeklyOffAssignment.objects.create(employee=self.employee, policy=self.first, effective_from=datetime.date(2024, 5, 6))

    def test_a_new_pattern_starts_today_and_the_past_keeps_the_old_one(self):
        self.assertEqual(self.client.get(self.url).data['data']['weekly_off_policy'], str(self.first.pk))
        response = self._put({'weekly_off_policy': str(self.second.pk)})
        self.assertEqual(response.status_code, 200, response.data)
        rows = list(EmployeeWeeklyOffAssignment.objects.filter(employee=self.employee).order_by('effective_from').values_list('policy__name', 'effective_to'))
        self.assertEqual([name for name, _ in rows], ['Edit Policy 1', 'Edit Policy 2'])
        self.assertIsNotNone(rows[0][1])
        self.assertEqual(self._audit()['weekly_off_policy'], {'from': 'Edit Policy 1', 'to': 'Edit Policy 2'})

    def test_the_same_pattern_sent_back_creates_nothing_and_needs_no_attendance_permission(self):
        editor = make_user('edit-hr3@example.com', role=make_role('edit_hr3', permission_codenames=['employees.view', 'employees.edit']),
                           branch=TEST_BRANCH_NAME, employee_id='32000004')
        self.assertEqual(self._put({'weekly_off_policy': str(self.first.pk), 'place_of_birth': 'Warangal'}, editor).status_code, 200)
        self.assertEqual(EmployeeWeeklyOffAssignment.objects.filter(employee=self.employee).count(), 1)
        self.assertEqual(self._put({'weekly_off_policy': str(self.second.pk)}, editor).status_code, 400)


class AccessTests(_Record):
    def test_no_login_no_permission_and_another_branch(self):
        self.assertEqual(APIClient().put(self.url, {'place_of_birth': 'X'}, format='json').status_code, 401)
        self.assertEqual(self._put({'place_of_birth': 'X'}, self.employee).status_code, 403)
        far = make_user('edit-far@example.com', role=make_role('edit_far', permission_codenames=['employees.view', 'employees.edit']),
                        branch='Another Branch', employee_id='32000005')
        self.assertEqual(self._put({'place_of_birth': 'X'}, far).status_code, 404)
