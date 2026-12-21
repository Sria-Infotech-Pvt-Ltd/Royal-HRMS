"""Organization > Admin Changed Employee Passwords (views_password_management, services_password_history).

Covers: a successful Change Password writes one history row with the employee's details and who changed it, in the same
transaction, and a failed change writes none; no password is stored or returned in any form; the page lists only employees an
administrator changed, each once with their latest change, however many there were; the name-or-ID search and the company code,
department and employee type filters, alone and together; whether the assigned password is still the employee's; one employee's
history (latest and previous); access (account administrators only) and scope (company code, superuser rows).
"""
from __future__ import annotations

from datetime import date, timedelta
from unittest import mock

from django.core.cache import cache
from django.core.mail import get_connection
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import AuditLog, EmployeePasswordChange, OrgUnit, Placement, Position

NEW_PASSWORD = 'Assigned#Pass2026'
BRANCH = 'Pwd Branch'
OTHER_BRANCH = 'Other Branch'
SMTP = 'apps.accounts.utils._get_smtp_connection'
ADMIN_PERMISSIONS = ['employees.view', 'employees.edit', 'employees.reset_password']


def _api(user) -> APIClient:
    client = APIClient()
    client.force_authenticate(user=user)
    return client


def _smtp_to_outbox():
    return (get_connection('django.core.mail.backends.locmem.EmailBackend'), 'hr@test.invalid', None)


class PasswordManagementBase(TestCase):
    def setUp(self):
        cache.clear()
        role = make_role('pm_hr', permission_codenames=ADMIN_PERMISSIONS)
        self.admin = make_user('pm_admin@test.com', role=role, employee_id='PM-ADM', branch=BRANCH, full_name='Pwd Admin')
        self.plain = plain = make_role('pm_plain')
        self.target = make_user('pm_target@test.com', role=plain, employee_id='PM-T1', branch=BRANCH, full_name='Pwd Target',
                                department='Finance', designation='Analyst', employee_type='Permanent')
        self.elsewhere = make_user('pm_far@test.com', role=plain, employee_id='PM-T2', branch=OTHER_BRANCH, full_name='Far Away',
                                   department='Sales', designation='Lead', employee_type='Contract')

    def change(self, employee, password=NEW_PASSWORD, confirm=None, actor=None):
        body = {'password': password, 'confirm_password': password if confirm is None else confirm}
        with mock.patch(SMTP, _smtp_to_outbox):
            return _api(actor or self.admin).post(reverse('employee-change-password', args=[employee.pk]), body, format='json')

    def listing(self, actor=None, **params):
        return _api(actor or self.admin).get(reverse('employee-password-list'), params)

    def rows(self, actor=None, **params) -> dict[str, dict]:
        """The listed rows by employee ID, in page order; fails when an employee is listed twice."""
        response = self.listing(actor, **params)
        self.assertEqual(response.status_code, 200, response.content)
        results = response.data['data']['results']
        by_code = {row['employee_code']: row for row in results}
        self.assertEqual(len(by_code), len(results), 'An employee is listed more than once.')
        return by_code

    def history(self, employee, actor=None):
        return _api(actor or self.admin).get(reverse('employee-password-history', args=[employee.pk]))


class RecordingTests(PasswordManagementBase):
    def test_a_successful_change_writes_one_row_with_the_employee_details(self):
        response = self.change(self.target)
        self.assertEqual(response.status_code, 200, response.content)
        row = EmployeePasswordChange.objects.get()
        self.assertEqual(
            (row.employee, row.employee_code, row.employee_name, row.branch, row.department, row.designation),
            (self.target, 'PM-T1', 'Pwd Target', BRANCH, 'Finance', 'Analyst'),
        )
        self.assertEqual((row.changed_by, row.changed_by_name), (self.admin, 'Pwd Admin'))
        self.assertEqual(row.audit_log.action, 'password_changed_by_admin')
        self.assertLess(abs(timezone.now() - row.changed_at), timedelta(minutes=1))

    def test_no_password_is_stored_or_returned(self):
        response = self.change(self.target)
        self.assertNotIn(NEW_PASSWORD, str(response.data))
        stored = ' '.join(str(value) for value in EmployeePasswordChange.objects.values().get().values())
        self.assertNotIn(NEW_PASSWORD, stored)
        self.assertNotIn('password', {field.name for field in EmployeePasswordChange._meta.get_fields()})
        self.assertNotIn(NEW_PASSWORD, str(self.listing().data) + str(self.history(self.target).data))
        self.target.refresh_from_db()
        self.assertNotIn(self.target.password, str(self.listing().data), 'The hash is never sent either.')

    def test_a_failed_change_writes_no_row(self):
        self.assertEqual(self.change(self.target, confirm='Different#Pass2026').status_code, 400)
        self.assertEqual(self.change(self.target, password='short').status_code, 400)
        self.assertFalse(EmployeePasswordChange.objects.exists())

    def test_previous_changes_are_kept(self):
        self.change(self.target)
        self.change(self.target, password=NEW_PASSWORD + 'x')
        self.assertEqual(EmployeePasswordChange.objects.filter(employee=self.target).count(), 2)

    def test_details_stay_as_they_were_after_a_transfer(self):
        self.change(self.target)
        self.target.branch, self.target.department = OTHER_BRANCH, 'Ops'
        self.target.save(update_fields=['branch', 'department'])
        row = EmployeePasswordChange.objects.get()
        self.assertEqual((row.branch, row.department), (BRANCH, 'Finance'))


class OneRowPerEmployeeTests(PasswordManagementBase):
    def test_only_employees_an_administrator_changed_are_listed(self):
        self.assertEqual(self.rows(), {}, 'Nobody has been changed yet.')
        AuditLog.objects.create(user=self.target, action='password_changed', module='accounts')
        self.assertEqual(self.rows(), {}, 'A password the employee chose does not add them.')
        self.assertEqual(self.history(self.target).status_code, 404)
        self.assertEqual(self.change(self.target, password='short').status_code, 400)
        self.assertEqual(self.rows(), {}, 'A refused change does not add them.')
        self.change(self.target)
        rows = self.rows()
        self.assertEqual(list(rows), ['PM-T1'])
        self.assertEqual((rows['PM-T1']['employee_type'], rows['PM-T1']['can_change_password']), ('Permanent', True))

    def test_nobody_changes_their_own_password_here(self):
        EmployeePasswordChange.objects.create(employee=self.admin, employee_code='PM-ADM', branch=BRANCH)
        self.assertFalse(self.rows()['PM-ADM']['can_change_password'])

    def test_changing_again_updates_the_same_row_and_keeps_the_earlier_change_in_history(self):
        first = self.change(self.target).data['data']['change_id']
        second = self.change(self.target, password=NEW_PASSWORD + 'x').data['data']['change_id']
        row = self.rows()['PM-T1']
        self.assertEqual(row['change_id'], second)
        self.assertEqual(row['changed_by_name'], 'Pwd Admin')
        self.assertTrue(row['is_assigned_password_current'])
        history = self.history(self.target).data['data']
        self.assertEqual([(item['id'], item['is_latest']) for item in history['results']], [(second, True), (first, False)])
        self.assertEqual(set(history['results'][0]), {'id', 'changed_by_name', 'changed_at', 'is_latest'})

    def test_the_most_recent_change_comes_first(self):
        colleague = make_user('pm_a@test.com', role=self.plain, employee_id='PM-A', branch=BRANCH, full_name='Aaa First')
        self.change(self.target)
        self.change(colleague)
        self.assertEqual(list(self.rows()), ['PM-A', 'PM-T1'])
        self.change(self.target, password=NEW_PASSWORD + 'x')
        self.assertEqual(list(self.rows()), ['PM-T1', 'PM-A'])

    def test_the_row_shows_where_the_employee_is_now(self):
        self.change(self.target)
        self.target.department = 'Operations'
        self.target.save(update_fields=['department'])
        self.assertEqual((self.rows()['PM-T1']['branch'], self.rows()['PM-T1']['department']), (BRANCH, 'Operations'))
        seat = Position.objects.create(org_unit=OrgUnit.objects.create(name='Pwd AI Unit'), title='Pwd Engineer')
        Placement.objects.create(position=seat, employee=self.target, effective_from=date(2021, 1, 1))
        self.assertEqual(self.rows()['PM-T1']['department'], 'Pwd AI Unit', 'The seat they hold wins, as in the directory.')

    def test_a_password_the_employee_chose_since_is_not_the_assigned_one(self):
        self.change(self.target)
        AuditLog.objects.create(user=self.target, action='password_changed', module='accounts')
        self.assertFalse(self.rows()['PM-T1']['is_assigned_password_current'])

    def test_someone_who_left_keeps_their_record_and_cannot_be_changed(self):
        self.change(self.target)
        self.target.is_active = False
        self.target.save(update_fields=['is_active'])
        row = self.rows()['PM-T1']
        self.assertEqual((row['is_active'], row['can_change_password']), (False, False))
        self.assertFalse(row['is_assigned_password_current'])


class FilterTests(PasswordManagementBase):
    def setUp(self):
        super().setUp()
        # A full administrator (settings.edit) acts on both company codes.
        role = make_role('pm_full_admin', permission_codenames=ADMIN_PERMISSIONS + ['settings.edit'])
        self.admin = make_user('pm_full_admin@test.com', role=role, employee_id='PM-FULL', branch=BRANCH, full_name='Full Admin')

        self.colleague = make_user('pm_never@test.com', role=self.plain, employee_id='PM-T3', branch=BRANCH, full_name='Pwd Never',
                                   department='Legal', employee_type='Intern')
        self.change(self.target)
        self.change(self.elsewhere)

    def test_one_box_searches_the_name_and_the_employee_id(self):
        self.assertEqual(list(self.rows(search='pwd tar')), ['PM-T1'])
        self.assertEqual(list(self.rows(search=' m-t2 ')), ['PM-T2'])
        self.assertEqual(list(self.rows(search='PM-T3')), [], 'Never changed by an administrator.')

    def test_each_filter_narrows_the_changed_employees(self):
        self.assertEqual(list(self.rows(branch=OTHER_BRANCH)), ['PM-T2'])
        self.assertEqual(list(self.rows(department='Finance')), ['PM-T1'])
        self.assertEqual(list(self.rows(department='Legal')), [], 'Never changed by an administrator.')
        self.assertEqual(list(self.rows(employee_type='Contract')), ['PM-T2'])
        self.assertEqual(list(self.rows(employee_type='Intern')), [], 'Never changed by an administrator.')

    def test_the_filters_work_together(self):
        everything = {'search': 'far', 'branch': OTHER_BRANCH, 'department': 'Sales', 'employee_type': 'Contract'}
        self.assertEqual(list(self.rows(**everything)), ['PM-T2'])
        for key, value in {'search': 'pwd', 'branch': BRANCH, 'department': 'Finance', 'employee_type': 'Permanent'}.items():
            self.assertEqual(list(self.rows(**{**everything, key: value})), [], key)

    def test_the_department_filter_follows_the_seat_and_never_repeats_an_employee(self):
        unit = OrgUnit.objects.create(name='Pwd AI Unit')
        for start, end in ((date(2020, 1, 1), date(2020, 12, 31)), (date(2021, 1, 1), None)):
            seat = Position.objects.create(org_unit=unit, title=f'Pwd Engineer {start.year}')
            Placement.objects.create(position=seat, employee=self.target, effective_from=start, effective_to=end)
        self.assertEqual(list(self.rows(department='Pwd AI Unit')), ['PM-T1'])
        self.assertEqual(list(self.rows(department='Finance')), [], 'What is filtered is what the column shows.')

    def test_people_without_an_employment_type_can_be_found(self):
        self.target.employee_type = ''
        self.target.save(update_fields=['employee_type'])
        self.assertEqual(list(self.rows(employee_type='unassigned')), ['PM-T1'])

    def test_an_unknown_employment_type_is_refused(self):
        response = self.listing(employee_type='Robot')
        self.assertEqual(response.status_code, 400)
        self.assertIn('employee_type must be one of', response.data['message'])

    def test_the_choices_are_the_configured_ones_and_do_not_shrink_with_the_filters(self):
        data = self.listing(branch=OTHER_BRANCH, department='Sales').data['data']
        self.assertLessEqual({BRANCH, OTHER_BRANCH}, set(data['branches']))
        self.assertLessEqual({'Finance', 'Sales', 'Legal'}, set(data['departments']))
        self.assertEqual(data['employee_types'][:2], ['Permanent', 'Contract'])

    def test_pages(self):
        data = self.listing(page_size=1, page=2).data['data']
        self.assertEqual((data['count'], data['total_pages'], data['page'], len(data['results'])), (2, 2, 2, 1))


class AccessTests(PasswordManagementBase):
    def test_people_who_cannot_manage_accounts_are_refused(self):
        for codenames in ([], ['employees.view'], ['employees.reset_password'], ['employees.edit']):
            role = make_role(f'pm_{"_".join(codenames) or "none"}'.replace('.', '_'), permission_codenames=codenames)
            person = make_user(f'pm_{len(codenames)}_{role.name}@test.com', role=role, branch=BRANCH)
            self.assertEqual(self.listing(actor=person).status_code, 403, codenames)
            self.assertEqual(self.history(self.target, actor=person).status_code, 403, codenames)

    def record(self, *employees):
        for employee in employees:
            EmployeePasswordChange.objects.create(employee=employee, employee_code=employee.employee_id, branch=employee.branch)

    def test_a_branch_administrator_sees_only_their_company_code(self):
        self.record(self.target, self.elsewhere)
        self.assertEqual(list(self.rows()), ['PM-T1'])
        self.assertEqual(list(self.rows(branch=OTHER_BRANCH)), [], 'The filter cannot widen the scope.')
        data = self.listing().data['data']
        self.assertEqual(data['branches'], [BRANCH])
        self.assertNotIn('Sales', data['departments'], 'Departments of other company codes are not offered.')
        self.assertEqual(self.history(self.elsewhere).status_code, 404)

    def test_a_full_administrator_sees_every_company_code(self):
        role = make_role('pm_full', permission_codenames=ADMIN_PERMISSIONS + ['settings.edit'])
        full = make_user('pm_full@test.com', role=role, branch=BRANCH, employee_id='PM-F')
        self.record(self.target, self.elsewhere)
        self.assertEqual(set(self.rows(actor=full)), {'PM-T1', 'PM-T2'})

    def test_a_superuser_is_hidden_from_other_administrators(self):
        root = make_user('pm_root@test.com', is_superuser=True, is_staff=True, branch=BRANCH, employee_id='PM-ROOT')
        self.record(root)
        self.assertNotIn('PM-ROOT', self.rows())
        self.assertEqual(self.history(root).status_code, 404)
