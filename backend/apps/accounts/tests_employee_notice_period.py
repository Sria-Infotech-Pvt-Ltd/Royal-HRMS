"""
Employee notice period (User.notice_period_days, Settings → Notice Period):
HR assigns it through the employee API (employees.edit + branch scope, audited),
the employee sees it on their profile, the bulk import accepts an optional
column, and Separation & Exit uses it for the request and the expected last
working day without changing the assigned value.
"""
from __future__ import annotations

import datetime

from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import AuditLog, Department, Designation, User
from apps.accounts.notice_period import expected_last_working_day, parse_notice_period_days
from apps.accounts.tests import _login
from apps.assets.tests import _make_branch
from apps.hrms.models import SeparationRequest

HYD, MUM = 'Hyd NP', 'Mum NP'


class ParseTests(SimpleTestCase):
    def test_values(self):
        self.assertEqual(parse_notice_period_days('30'), (None, 30))
        self.assertEqual(parse_notice_period_days(60), (None, 60))
        self.assertEqual(parse_notice_period_days('90.0'), (None, 90))      # Excel cell
        self.assertEqual(parse_notice_period_days(''), (None, None))
        self.assertEqual(parse_notice_period_days(None), (None, None))
        for bad in ('-1', '366', 'abc', '30.5'):
            self.assertIsNotNone(parse_notice_period_days(bad)[0], bad)

    def test_expected_last_working_day(self):
        self.assertEqual(expected_last_working_day(datetime.date(2026, 10, 1), 30), datetime.date(2026, 10, 31))
        self.assertIsNone(expected_last_working_day(datetime.date(2026, 10, 1), None))


class NoticeFixture(TestCase):
    def setUp(self):
        cache.clear()
        hr_role = make_role('np_hr', permission_codenames=['employees.view', 'employees.edit', 'separation.approve'])
        self.hr_hyd = make_user('np.hr@test.com', role=hr_role, employee_id='NPHR1', full_name='HR Hyd', branch=HYD)
        self.viewer = make_user('np.viewer@test.com', role=make_role('np_viewer', permission_codenames=['employees.view']),
                                employee_id='NPV1', full_name='Viewer', branch=HYD)
        self.staff = make_role('np_staff')
        self.emp = self.employee('np.emp@test.com', 'NPE1', 'Hyd Emp', HYD)
        self.emp_mum = self.employee('np.mum@test.com', 'NPM1', 'Mum Emp', MUM)

    def employee(self, email, code, name, branch, **extra):
        return make_user(email, role=self.staff, employee_id=code, full_name=name, branch=branch,
                         department='Ops', onboarding_status='complete', assessment_status='complete', **extra)

    def api(self, user):
        client = APIClient()
        _login(client, user.email)
        return client

    def put(self, user, employee, value):
        return self.api(user).put(reverse('employee-detail', kwargs={'employee_id': employee.employee_id}),
                                  {'notice_period_days': value}, format='json')


class AssignmentTests(NoticeFixture):
    def test_hr_assigns_updates_and_clears_with_audit(self):
        self.assertEqual(self.put(self.hr_hyd, self.emp, 60).status_code, 200)
        self.emp.refresh_from_db()
        self.assertEqual(self.emp.notice_period_days, 60)
        log = AuditLog.objects.filter(action='employee_updated', object_id=str(self.emp.pk)).latest('id')
        self.assertEqual(log.changes.get('notice_period_days'), {'from': None, 'to': 60})
        self.assertEqual(self.put(self.hr_hyd, self.emp, 90).status_code, 200)
        self.assertEqual(self.put(self.hr_hyd, self.emp, '').status_code, 200)
        self.emp.refresh_from_db()
        self.assertIsNone(self.emp.notice_period_days)

    def test_invalid_values_rejected(self):
        for bad in (-1, 366, 'abc', 30.5):
            self.assertEqual(self.put(self.hr_hyd, self.emp, bad).status_code, 400, bad)
        self.emp.refresh_from_db()
        self.assertIsNone(self.emp.notice_period_days)

    def test_unauthorised_and_other_branch_cannot_change(self):
        self.assertEqual(self.put(self.viewer, self.emp, 30).status_code, 403)       # no employees.edit
        self.assertEqual(self.put(self.emp, self.emp, 30).status_code, 403)          # employee, own record
        self.assertEqual(self.put(self.hr_hyd, self.emp_mum, 30).status_code, 404)   # other branch
        self.emp.refresh_from_db()
        self.emp_mum.refresh_from_db()
        self.assertEqual((self.emp.notice_period_days, self.emp_mum.notice_period_days), (None, None))

    def test_list_and_own_profile_show_it(self):
        User.objects.filter(pk=self.emp.pk).update(notice_period_days=45)
        rows = self.api(self.hr_hyd).get(reverse('employee-list-create'), {'search': 'NPE1'}).data['data']['results']
        self.assertEqual(rows[0]['notice_period_days'], 45)
        me = self.api(self.emp).get(reverse('my-profile')).data['data']
        self.assertEqual(me['notice_period_days'], 45)


class BulkImportTests(NoticeFixture):
    def setUp(self):
        super().setUp()
        self.branch = _make_branch('NP Import Branch')
        dept = Department.objects.create(name='NP Dept')
        Designation.objects.create(name='NP Engineer', department=dept)
        self.importer = make_user('np.imp@test.com', role=make_role('np_imp', permission_codenames=[
            'employees.create', 'settings.edit']), employee_id='NPIMP', branch=self.branch.branch_name)

    def upload(self, header_extra='', row_extra=''):
        b = self.branch.branch_name
        text = (f'First Name,Last Name,Work Email,Role,Department,Designation,Branch,Date of Joining{header_extra}\n'
                f'Imp,One,np.imp1@test.com,np_staff,NP Dept,NP Engineer,{b},2026-04-01{row_extra}\n')
        return self.api(self.importer).post(
            reverse('employee-bulk-import'),
            {'file': SimpleUploadedFile('emp.csv', text.encode(), content_type='text/csv')}, format='multipart')

    def test_column_saved(self):
        resp = self.upload(',Notice Period (days)', ',60')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(User.objects.get(email='np.imp1@test.com').notice_period_days, 60)

    def test_old_template_without_column_still_imports(self):
        resp = self.upload()
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertIsNone(User.objects.get(email='np.imp1@test.com').notice_period_days)

    def test_blank_value_means_not_assigned(self):
        self.upload(',Notice Period', ',')
        self.assertIsNone(User.objects.get(email='np.imp1@test.com').notice_period_days)

    def test_invalid_value_is_a_row_error(self):
        resp = self.upload(',Notice Period', ',ninety')
        self.assertFalse(User.objects.filter(email='np.imp1@test.com').exists())
        body = str(resp.data)
        self.assertIn('notice_period_days', body)
        self.assertIn('whole number', body)

    def test_columns_saved(self):
        resp = self.upload(',Employee Type,Employment Type', ',probation,Part Time')
        self.assertEqual(resp.status_code, 200, resp.data)
        user = User.objects.get(email='np.imp1@test.com')
        self.assertEqual(user.employee_type, 'Probation')
        self.assertEqual([(c.employment_type, c.effective_from) for c in user.employment_type_changes.all()],
                         [('Part-time', datetime.date(2026, 4, 1))])

    def test_invalid_employment_type_is_a_row_error(self):
        resp = self.upload(',Employment Type', ',Weekend')
        self.assertFalse(User.objects.filter(email='np.imp1@test.com').exists())
        self.assertIn('Invalid Employment Type', str(resp.data))


class SeparationTests(NoticeFixture):
    def payload(self, employee=None, notice=None):
        today = timezone.localdate()
        data = {'separation_type': 'resignation', 'reason': 'personal_reason', 'request_date': today.isoformat(),
                'proposed_last_working_day': (today + datetime.timedelta(days=60)).isoformat()}
        if employee is not None:
            data['employee_id'] = employee.employee_id
        if notice is not None:
            data['notice_period_days'] = notice
        return data

    def test_employee_cannot_shorten_assigned_notice(self):
        User.objects.filter(pk=self.emp.pk).update(notice_period_days=60)
        resp = self.api(self.emp).post(reverse('separation-request-list'), self.payload(notice=10), format='json')
        self.assertEqual(resp.status_code, 201, resp.data)
        data = resp.data['data']
        self.assertEqual((data['notice_period_days'], data['assigned_notice_period_days']), (60, 60))
        expected = (timezone.localdate() + datetime.timedelta(days=60)).isoformat()
        self.assertEqual(data['expected_last_working_day'], expected)
        self.emp.refresh_from_db()
        self.assertEqual(self.emp.notice_period_days, 60)            # assigned value untouched

    def test_hr_may_enter_a_different_value_or_default_to_assigned(self):
        User.objects.filter(pk=self.emp.pk).update(notice_period_days=60)
        resp = self.api(self.hr_hyd).post(reverse('separation-request-list'), self.payload(self.emp, notice=15), format='json')
        self.assertEqual(resp.data['data']['notice_period_days'], 15)
        SeparationRequest.objects.all().update(status='cancelled')
        resp = self.api(self.hr_hyd).post(reverse('separation-request-list'), self.payload(self.emp), format='json')
        self.assertEqual(resp.data['data']['notice_period_days'], 60)
        self.emp.refresh_from_db()
        self.assertEqual(self.emp.notice_period_days, 60)

    def test_without_assigned_notice_behaviour_unchanged(self):
        resp = self.api(self.emp).post(reverse('separation-request-list'), self.payload(notice=45), format='json')
        self.assertEqual(resp.status_code, 201, resp.data)
        self.assertEqual(resp.data['data']['notice_period_days'], 45)
        self.assertIsNone(resp.data['data']['assigned_notice_period_days'])

    def test_employee_edit_keeps_assigned_notice(self):
        User.objects.filter(pk=self.emp.pk).update(notice_period_days=60)
        created = self.api(self.emp).post(reverse('separation-request-list'), self.payload(), format='json').data['data']
        resp = self.api(self.emp).patch(reverse('separation-request-detail', kwargs={'request_id': created['id']}),
                                        {'action': 'update', 'notice_period_days': 5}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(resp.data['data']['notice_period_days'], 60)


class EmploymentTypeTests(NoticeFixture):
    """Employee Type (Permanent / Contract / Intern / Probation) and the
    effective-dated Full-time / Part-time on the Employee Profile."""

    def put_fields(self, **fields):
        return self.api(self.hr_hyd).put(
            reverse('employee-detail', kwargs={'employee_id': self.emp.employee_id}), fields, format='json')

    def get_emp(self):
        resp = self.api(self.hr_hyd).get(reverse('employee-detail', kwargs={'employee_id': self.emp.employee_id}))
        return resp.data['data']

    def test_existing_employee_shows_not_set(self):
        data = self.get_emp()
        self.assertEqual((data['employee_type'], data['employment_type'], data['employment_type_history']),
                         ('', '', []))

    def test_employee_type_saved_audited_and_validated(self):
        self.assertEqual(self.put_fields(employee_type='Probation').status_code, 200)
        self.emp.refresh_from_db()
        self.assertEqual(self.emp.employee_type, 'Probation')
        log = AuditLog.objects.filter(action='employee_updated', object_id=str(self.emp.pk)).latest('id')
        self.assertEqual(log.changes.get('employee_type'), {'from': '', 'to': 'Probation'})
        self.assertEqual(self.put_fields(employee_type='Seasonal').status_code, 400)

    def test_convert_to_part_time_and_back_keeps_history(self):
        today = timezone.localdate()
        dec1 = (today - datetime.timedelta(days=10)).isoformat()
        resp = self.put_fields(employment_type='Part-time', employment_type_effective_from=dec1,
                               employment_type_remarks='Second half only')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual((resp.data['data']['employment_type'], resp.data['data']['employment_type_effective_from']),
                         ('Part-time', dec1))
        log = AuditLog.objects.filter(action='employee_updated', object_id=str(self.emp.pk)).latest('id')
        self.assertEqual(log.changes['employment_type'], {'from': None, 'to': 'Part-time', 'effective_from': dec1})
        # Resending the same value (the profile form resends every field) is not a change.
        self.assertEqual(self.put_fields(employment_type='Part-time').status_code, 200)
        later = (today + datetime.timedelta(days=20)).isoformat()
        self.assertEqual(self.put_fields(employment_type='Full-time', employment_type_effective_from=later).status_code, 200)
        data = self.get_emp()
        self.assertEqual(data['employment_type'], 'Part-time')     # Full-time only from `later`
        self.assertEqual([(h['employment_type'], h['effective_from']) for h in data['employment_type_history']],
                         [('Part-time', dec1), ('Full-time', later)])

    def test_effective_date_rules(self):
        self.assertEqual(self.put_fields(employment_type='Contract').status_code, 400)
        self.assertEqual(self.put_fields(employment_type='Part-time', employment_type_effective_from='2026-13-01').status_code, 400)
        self.assertEqual(self.put_fields(employment_type='Part-time', employment_type_effective_from='2026-10-01').status_code, 200)
        resp = self.put_fields(employment_type='Full-time', employment_type_effective_from='2026-09-01')
        self.assertEqual(resp.status_code, 400)
        self.assertIn('cannot be before the last change', str(resp.data))

    def test_other_branch_and_viewer_cannot_change(self):
        url = reverse('employee-detail', kwargs={'employee_id': self.emp_mum.employee_id})
        self.assertEqual(self.api(self.hr_hyd).put(url, {'employment_type': 'Part-time'}, format='json').status_code, 404)
        url = reverse('employee-detail', kwargs={'employee_id': self.emp.employee_id})
        self.assertEqual(self.api(self.viewer).put(url, {'employment_type': 'Part-time'}, format='json').status_code, 403)
        self.assertFalse(self.emp.employment_type_changes.exists())

    def test_effective_date_inside_paid_payroll_rejected(self):
        from apps.payroll.models import PayrollCycle
        PayrollCycle.objects.create(cycle_start=datetime.date(2026, 11, 1), cycle_end=datetime.date(2026, 11, 30),
                                    pay_date=datetime.date(2026, 11, 30), status=PayrollCycle.STATUS_PAID,
                                    created_by=self.hr_hyd)
        resp = self.put_fields(employment_type='Part-time', employment_type_effective_from='2026-11-15')
        self.assertEqual(resp.status_code, 400)
        self.assertIn('locked', str(resp.data))
        self.assertFalse(self.emp.employment_type_changes.exists())

    def test_type_change_never_revises_salary_or_leave(self):
        from decimal import Decimal

        from apps.hrms.models import LeaveBalance
        from apps.payroll.models import EmployeeSalaryConfig
        LeaveBalance.objects.create(employee=self.emp, leave_type='casual', year=timezone.localdate().year,
                                    total_days=Decimal('12'), used_days=Decimal('2'))
        before = (EmployeeSalaryConfig.objects.filter(employee=self.emp).count(),
                  list(LeaveBalance.objects.filter(employee=self.emp).values_list('total_days', 'used_days')))
        self.assertEqual(self.put_fields(employment_type='Part-time').status_code, 200)
        self.assertEqual(self.put_fields(employment_type='Full-time',
                                         employment_type_effective_from=(timezone.localdate()
                                                                         + datetime.timedelta(days=1)).isoformat()
                                         ).status_code, 200)
        after = (EmployeeSalaryConfig.objects.filter(employee=self.emp).count(),
                 list(LeaveBalance.objects.filter(employee=self.emp).values_list('total_days', 'used_days')))
        self.assertEqual(before, after)
