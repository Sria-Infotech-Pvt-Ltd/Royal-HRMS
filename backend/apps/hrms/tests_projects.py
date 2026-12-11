"""Projects, project assignment and shift-based timesheets ('projects' module)."""
from __future__ import annotations

import datetime
from unittest import mock

from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import AuditLog
from apps.accounts.tests import _login
from apps.attendance.models import (
    AttendanceCorrection, AttendancePunch, AttendanceRecord, EmployeeShiftAssignment, EmployeeWeeklyOffAssignment,
    InvalidPunch, WeeklyDayPolicy, WorkingHoursPolicy,
)
from apps.hrms.models import Holiday, LeaveRequest, Project, ProjectMember, ProjectSettings, Timesheet
from apps.hrms.views import projects as pv
from apps.notifications.models import Notification

TODAY = timezone.localdate()
MONDAY = TODAY - datetime.timedelta(days=TODAY.weekday() + 14)     # a Monday two weeks back
WED, THU, FRI, SAT = (MONDAY + datetime.timedelta(days=n) for n in (2, 3, 4, 5))
ALL = ['projects.view', 'projects.manage', 'projects.assign', 'projects.manage_settings', 'timesheets.approve']


def only_modules(*on):
    return mock.patch('apps.tenants.models.Client.has_module', side_effect=lambda key: key in on)


class Base(TestCase):
    def setUp(self):
        cache.clear()
        p = mock.patch('apps.tenants.models.Client.has_module', side_effect=lambda key: True)
        p.start()
        self.addCleanup(p.stop)
        kw = {'onboarding_status': 'complete', 'date_of_joining': MONDAY - datetime.timedelta(days=365)}
        hr_role = make_role('pj_hr', permission_codenames=ALL)
        ba_role = make_role('pj_branch', permission_codenames=ALL)
        ba_role.can_manage_branch = True
        ba_role.save()
        mgr_role = make_role('pj_mgr', can_manage_team=True)
        emp_role = make_role('pj_emp')
        self.hr = make_user('pj.hr@test.com', role=hr_role, full_name='HR', branch='North', employee_id='JH', **kw)
        self.badmin = make_user('pj.ba@test.com', role=ba_role, full_name='BA', branch='South', employee_id='JB', **kw)
        self.mgr = make_user('pj.mgr@test.com', role=mgr_role, full_name='Manager', branch='North',
                             employee_id='JM', **kw)
        self.emp = make_user('pj.emp@test.com', role=emp_role, full_name='Asha', branch='North', employee_id='JE1',
                             reporting_manager=self.mgr, **kw)
        self.emp2 = make_user('pj.emp2@test.com', role=emp_role, full_name='Ravi', branch='North',
                              employee_id='JE2', **kw)          # no reporting manager → HR approves
        self.south = make_user('pj.south@test.com', role=emp_role, full_name='Kiran', branch='South',
                               employee_id='JE3', **kw)
        self.outsider = make_user('pj.out@test.com', role=emp_role, full_name='Other', branch='North',
                                  employee_id='JE4', **kw)
        # Monday–Friday working week for everyone used below; 09:00–18:00 with a 1 h break.
        week = WeeklyDayPolicy.objects.create(name='Mon-Fri', policy_code='PJ-WK')
        Holiday.objects.update(is_active=False)   # keep the test week free of any seeded holidays
        self.day_shift = self.shift('PJ-DAY', 9, 18, 60)
        for u in (self.emp, self.emp2, self.south, self.outsider):
            EmployeeWeeklyOffAssignment.objects.create(employee=u, policy=week, effective_from=kw['date_of_joining'])
            EmployeeShiftAssignment.objects.create(employee=u, policy=self.day_shift,
                                                   effective_from=kw['date_of_joining'])
        self.clients = {}

    def shift(self, code, start, end, brk, start_min=0):
        return WorkingHoursPolicy.objects.create(name=code, policy_code=code, start_time=datetime.time(start, start_min),
                                                 end_time=datetime.time(end, 0), break_duration=brk)

    def api(self, user):
        if user.pk not in self.clients:
            cl = APIClient()
            _login(cl, user.email)
            self.clients[user.pk] = cl
        return self.clients[user.pk]

    def create(self, name, user=None, **extra):
        return self.api(user or self.hr).post(reverse('project-list'), {'name': name, **extra}, format='json')

    def project(self, name='Career Buddy', **extra):
        r = self.create(name, **extra)
        self.assertEqual(r.status_code, 201, r.data)
        return Project.objects.get(pk=r.data['data']['id'])

    def assign(self, project, *users, start=None, end=None, by=None):
        body = {'employee_ids': [str(u.pk) for u in users], 'start_date': (start or MONDAY).isoformat()}
        if end:
            body['end_date'] = end.isoformat()
        return self.api(by or self.hr).post(reverse('project-members', args=[project.pk]), body, format='json')

    # Defaults satisfy the submit-time rules (work description; attendance justification, since most
    # tests have no attendance record); the attendance tests pass their own values.
    def save_day(self, user, day, entries, reason='', justification='Worked at the client site', desc='Work done'):
        return self.api(user).put(reverse('timesheet-day'), {
            'date': day.isoformat(), 'additional_reason': reason, 'discrepancy_reason': justification,
            'entries': [{'project': str(p.pk), 'hours': h, 'description': desc} for p, h in entries]}, format='json')

    def act(self, user, ts_id, action, remarks=''):
        return self.api(user).post(reverse('timesheet-action', args=[ts_id, action]), {'remarks': remarks},
                                   format='json')


class ProjectIdTests(Base):
    def test_prefix_rules(self):
        cases = {'Career Buddy': 'CB', 'Royal HRMS': 'RH', 'Smart Check': 'SC', 'Project Management System': 'PMS',
                 '  Smart   Check  ': 'SC', 'Payroll': 'PAY', 'AI': 'AI', 'Bank of India': 'BI',
                 'Smart-Check 2026!': 'SC', 'The Office': 'OFF', '2026': 'PRJ', 'Of The And': 'OTA'}
        for name, prefix in cases.items():
            self.assertEqual(pv.code_prefix(name), prefix, name)

    def test_company_sequence_across_names(self):
        codes = [self.project(n).project_code for n in ('Career Buddy', 'Royal HRMS', 'Smart Check',
                                                         'Project Management System')]
        self.assertEqual(codes, ['CB001', 'RH002', 'SC003', 'PMS004'])
        self.assertEqual(ProjectSettings.get().next_sequence, 5)

    def test_suffix_formats_apply_only_to_new_projects(self):
        first = self.project('Career Buddy')
        r = self.api(self.hr).patch(reverse('project-settings'), {'suffix_digits': 4}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(self.project('Royal HRMS').project_code, 'RH0002')
        self.api(self.hr).patch(reverse('project-settings'), {'suffix_digits': 5}, format='json')
        self.assertEqual(self.project('Smart Check').project_code, 'SC00003')
        first.refresh_from_db()
        self.assertEqual(first.project_code, 'CB001')                 # existing IDs untouched
        self.assertEqual(ProjectSettings.get().next_sequence, 4)      # never reset

    def test_settings_validation_and_access(self):
        url = reverse('project-settings')
        self.assertEqual(self.api(self.hr).patch(url, {'suffix_digits': 6}, format='json').status_code, 400)
        self.assertEqual(self.api(self.hr).patch(url, {'suffix_digits': 'x'}, format='json').status_code, 400)
        self.assertEqual(self.api(self.hr).patch(url, {'next_sequence': 1}, format='json').status_code, 400)
        self.assertEqual(self.api(self.hr).patch(url, {'require_full_hours_to_submit': 'yes'},
                                                 format='json').status_code, 400)
        self.assertEqual(self.api(self.emp).patch(url, {'suffix_digits': 4}, format='json').status_code, 403)
        self.assertEqual(self.api(self.badmin).patch(url, {'suffix_digits': 4}, format='json').status_code, 403)
        self.assertEqual(ProjectSettings.get().suffix_digits, 3)
        self.assertFalse(AuditLog.objects.filter(action='project_settings_updated').exists())

    def test_suggestion_is_a_preview(self):
        r = self.api(self.hr).get(reverse('project-suggest-code'), {'name': 'Royal HRMS'})
        self.assertEqual(r.data['data']['suggested_code'], 'RH001')
        self.api(self.hr).get(reverse('project-suggest-code'), {'name': 'Royal HRMS'})
        self.assertEqual(ProjectSettings.get().next_sequence, 1)
        self.assertEqual(self.api(self.hr).get(reverse('project-suggest-code'), {'name': ' '}).status_code, 400)
        self.assertEqual(self.api(self.emp).get(reverse('project-suggest-code'), {'name': 'X'}).status_code, 403)

    def test_manual_ids(self):
        p = self.project('Career Buddy', code_mode='manual', project_code='  career001 ')
        self.assertEqual(p.project_code, 'CAREER001')
        self.assertIsNone(p.sequence_number)
        self.assertEqual(ProjectSettings.get().next_sequence, 1)      # a manual ID uses no number
        dup = self.create('Other', code_mode='manual', project_code='Career001')
        self.assertEqual(dup.status_code, 400)
        self.assertIn('already exists', dup.data['message'])
        for bad in ('', 'A', 'RH 2026', '-RH', 'RH_01', 'X' * 31):
            self.assertEqual(self.create('Bad', code_mode='manual', project_code=bad).status_code, 400, bad)
        self.assertEqual(self.create('Bad', code_mode='weird').status_code, 400)

    def test_auto_skips_manual_ids_and_overflows_without_truncation(self):
        self.project('Something', code_mode='manual', project_code='SC001')
        self.assertEqual(self.project('Smart Check').project_code, 'SC002')
        s = ProjectSettings.get()
        s.next_sequence = 999
        s.save()
        self.assertEqual(self.project('Career Buddy').project_code, 'CB999')
        self.assertEqual(self.project('Royal HRMS').project_code, 'RH1000')

    def test_case_insensitive_unique_constraint(self):
        self.project('Career Buddy')
        with self.assertRaises(IntegrityError), transaction.atomic():
            Project.objects.create(project_code='cb001', name='Clash')

    def test_concurrent_creation_uses_the_locked_sequence(self):
        # Simulate a second request that took number 1 between the preview and the save.
        Project.objects.create(project_code='CB001', name='Taken', code_mode='auto', sequence_number=1)
        p = self.project('Career Buddy')
        self.assertEqual(p.project_code, 'CB002')
        self.assertEqual(ProjectSettings.get().next_sequence, 3)

    def test_name_change_keeps_id_and_id_is_read_only(self):
        p = self.project('Career Buddy')
        url = reverse('project-detail', args=[p.pk])
        r = self.api(self.hr).patch(url, {'name': 'Career Buddy 2'}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data['data']['project_code'], 'CB001')
        self.assertEqual(self.api(self.hr).patch(url, {'project_code': 'NEW1'}, format='json').status_code, 400)
        self.assertEqual(self.api(self.hr).patch(url, {'end_date': (MONDAY - datetime.timedelta(days=400)).isoformat(),
                                                       'start_date': MONDAY.isoformat()}, format='json').status_code,
                         400)

    def test_project_validation_and_permissions(self):
        self.assertEqual(self.create('  ').status_code, 400)
        self.assertEqual(self.create('X' * 151).status_code, 400)
        self.assertEqual(self.create('Ok', status='weird').status_code, 400)
        self.assertEqual(self.create('Ok', user=self.emp).status_code, 403)
        self.assertEqual(self.create('Ok', user=self.badmin).status_code, 403)   # branch-limited role
        self.assertEqual(self.create('Ok', user=self.mgr).status_code, 403)

    def test_module_gate(self):
        with only_modules('attendance'):
            self.assertEqual(self.api(self.hr).get(reverse('project-list')).status_code, 403)
            self.assertEqual(self.api(self.emp).get(reverse('timesheet-day')).status_code, 403)


class AssignmentTests(Base):
    def test_assign_many_and_multiple_projects(self):
        a, b = self.project('Career Buddy'), self.project('Royal HRMS')
        r = self.assign(a, self.emp, self.emp2)
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(self.assign(b, self.emp).status_code, 201)
        self.assertEqual(ProjectMember.objects.filter(employee=self.emp).count(), 2)
        self.assertTrue(Notification.objects.filter(user=self.emp, notification_type='project_assigned').exists())
        mine = self.api(self.emp).get(reverse('project-list'))
        self.assertEqual(sorted(p['project_code'] for p in mine.data['data']['results']), ['CB001', 'RH002'])
        self.assertEqual(self.api(self.outsider).get(reverse('project-list')).data['data']['count'], 0)
        members = self.api(self.hr).get(reverse('project-members', args=[a.pk]), {'state': 'active'})
        self.assertEqual(members.data['data']['count'], 2)

    def test_picker_marks_assigned_and_list_shows_upcoming(self):
        p = self.project()
        later = TODAY + datetime.timedelta(days=5)
        self.assertEqual(self.assign(p, self.emp, start=later).status_code, 201)     # starts in the future
        rows = {e['employee_id']: e for e in
                self.api(self.hr).get(reverse('project-employees'), {'project': str(p.pk)}).data['data']}
        self.assertEqual(rows['JE1']['assignment'], {'start_date': later.isoformat(), 'end_date': None})
        self.assertIsNone(rows['JE2']['assignment'])
        self.assertNotIn('assignment', self.api(self.hr).get(reverse('project-employees')).data['data'][0])
        url = reverse('project-members', args=[p.pk])
        self.assertEqual(self.api(self.hr).get(url, {'state': 'active'}).data['data']['count'], 0)
        self.assertEqual(self.api(self.hr).get(url, {'state': 'current'}).data['data']['count'], 1)
        self.assertEqual(self.api(self.hr).get(url, {'state': 'ended'}).data['data']['count'], 0)
        row = self.api(self.hr).get(reverse('project-list')).data['data']['results'][0]
        self.assertEqual((row['members'], row['active_members']), (1, 0))      # upcoming counts as a member
        r = self.api(self.hr).patch(reverse('project-detail', args=[p.pk]), {'status': 'on_hold'}, format='json')
        self.assertEqual(r.data['data']['status'], 'on_hold')                  # shown as "Inactive"
        d = self.api(self.emp).get(reverse('timesheet-day')).data['data']
        self.assertEqual(d['projects'], [])
        self.assertEqual([(o['project_code'], o['reason']) for o in d['other_assignments']],
                         [(p.project_code, 'starts_later')])

    def test_overlapping_assignment_rejected(self):
        p = self.project()
        self.assertEqual(self.assign(p, self.emp, end=WED).status_code, 201)
        r = self.assign(p, self.emp, start=WED)
        self.assertEqual(r.status_code, 400)
        self.assertIn('Already assigned', r.data['message'])
        self.assertEqual(self.assign(p, self.emp, start=THU).status_code, 201)   # after the first one ends

    def test_assignment_validation(self):
        p = self.project(start_date=MONDAY.isoformat(), end_date=FRI.isoformat())
        self.assertEqual(self.assign(p, self.emp, start=MONDAY - datetime.timedelta(days=1), end=WED).status_code,
                         400)
        self.assertEqual(self.assign(p, self.emp, start=WED).status_code, 400)       # open-ended past project end
        self.assertEqual(self.assign(p, self.emp, start=WED, end=MONDAY).status_code, 400)
        url = reverse('project-members', args=[p.pk])
        self.assertEqual(self.api(self.hr).post(url, {'employee_ids': [], 'start_date': WED.isoformat()},
                                                format='json').status_code, 400)
        self.assertEqual(self.api(self.hr).post(url, {'employee_ids': ['nope'], 'start_date': WED.isoformat()},
                                                format='json').status_code, 400)
        p.status = Project.STATUS_COMPLETED
        p.save()
        self.assertEqual(self.assign(p, self.emp, start=WED, end=FRI).status_code, 400)

    def test_branch_and_role_restrictions(self):
        p = self.project()
        self.assertEqual(self.assign(p, self.emp, by=self.badmin).status_code, 403)     # North employee
        self.assertEqual(self.assign(p, self.south, by=self.badmin).status_code, 201)
        self.assertEqual(self.assign(p, self.emp2, by=self.emp).status_code, 403)
        listed = self.api(self.badmin).get(reverse('project-employees')).data['data']
        self.assertEqual({e['branch'] for e in listed}, {'South'})
        self.assign(p, self.emp)
        seen = self.api(self.badmin).get(reverse('project-members', args=[p.pk])).data['data']['results']
        self.assertEqual([m['employee']['employee_id'] for m in seen], ['JE3'])

    def test_end_and_delete_keep_history(self):
        p = self.project()
        m = ProjectMember.objects.get(pk=self.assign(p, self.emp).data['data'][0]['id'])
        self.assertEqual(self.save_day(self.emp, WED, [(p, '8')]).status_code, 200)
        url = reverse('project-member-detail', args=[m.pk])
        self.assertEqual(self.api(self.hr).delete(url).status_code, 400)       # hours logged → end it instead
        self.assertEqual(self.api(self.hr).patch(url, {'end_date': (MONDAY - datetime.timedelta(days=1)).isoformat()},
                                                 format='json').status_code, 400)
        r = self.api(self.hr).patch(url, {'end_date': THU.isoformat()}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertTrue(Timesheet.objects.filter(employee=self.emp, work_date=WED).exists())
        self.assertEqual(self.save_day(self.emp, FRI, [(p, '8')]).status_code, 403)   # after the end date
        other = self.project('Royal HRMS')
        unused = ProjectMember.objects.get(pk=self.assign(other, self.emp2).data['data'][0]['id'])
        self.assertEqual(self.api(self.hr).delete(reverse('project-member-detail', args=[unused.pk])).status_code, 200)


class ExpectedHoursTests(Base):
    def info(self, user, day):
        return pv.day_info(user, day)

    def test_shift_minus_break(self):
        self.assertEqual(self.info(self.emp, WED)['expected_minutes'], 480)            # 09–18, 1 h break
        for code, (s, e, brk, smin), expected in (('PJ-10', (10, 19, 30, 0), 510), ('PJ-SHORT', (9, 15, 0, 0), 360),
                                                  ('PJ-NIGHT', (22, 6, 30, 0), 450)):
            pol = self.shift(code, s, e, brk, smin)
            EmployeeShiftAssignment.objects.filter(employee=self.emp2).update(effective_to=MONDAY)
            EmployeeShiftAssignment.objects.filter(employee=self.emp2, effective_from__gt=MONDAY).delete()
            EmployeeShiftAssignment.objects.create(employee=self.emp2, policy=pol,
                                                   effective_from=MONDAY + datetime.timedelta(days=1))
            self.assertEqual(self.info(self.emp2, WED)['expected_minutes'], expected, code)

    def test_historical_shift_on_the_date(self):
        EmployeeShiftAssignment.objects.filter(employee=self.emp).update(effective_to=WED)
        EmployeeShiftAssignment.objects.create(employee=self.emp, policy=self.shift('PJ-6', 9, 15, 0),
                                               effective_from=THU)
        self.assertEqual(self.info(self.emp, WED)['expected_minutes'], 480)
        self.assertEqual(self.info(self.emp, THU)['expected_minutes'], 360)

    def test_company_working_hours_when_no_shift_assigned(self):
        from types import SimpleNamespace as NS
        EmployeeShiftAssignment.objects.filter(employee=self.emp).delete()
        company = NS(working_hours=NS(shift_start=datetime.time(10), shift_end=datetime.time(19),
                                      grace_period_minutes=10, break_duration_minutes=30))
        with mock.patch('core.cache_service.AttendanceSettingsCacheService.get', return_value=company):
            info = self.info(self.emp, WED)
        self.assertEqual((info['shift_code'], info['break_minutes'], info['expected_minutes']), ('', 30, 510))

    def test_no_working_hours_at_all_is_a_clear_error(self):
        EmployeeShiftAssignment.objects.filter(employee=self.emp).delete()
        with mock.patch('core.cache_service.AttendanceSettingsCacheService.get', return_value=None):
            with self.assertRaises(pv.ProjectError) as ctx:
                self.info(self.emp, WED)
        self.assertIn('No shift', str(ctx.exception))

    def test_weekly_off_holiday_and_leave(self):
        self.assertEqual(self.info(self.emp, SAT)['day_type'], Timesheet.DAY_WEEKLY_OFF)
        Holiday.objects.create(name='Festival', date=THU)
        cache.clear()
        info = self.info(self.emp, THU)
        self.assertEqual((info['day_type'], info['expected_minutes'], info['holiday_name']),
                         (Timesheet.DAY_HOLIDAY, 0, 'Festival'))
        LeaveRequest.objects.create(employee=self.emp, leave_type='casual', start_date=WED, end_date=WED,
                                    total_days=1, reason='x', status='approved')
        self.assertEqual(self.info(self.emp, WED)['expected_minutes'], 0)
        LeaveRequest.objects.create(employee=self.emp, leave_type='casual', duration='half_morning', start_date=FRI,
                                    end_date=FRI, total_days=0.5, reason='x', status='approved')
        info = self.info(self.emp, FRI)
        self.assertEqual((info['day_type'], info['expected_minutes']), (Timesheet.DAY_HALF_LEAVE, 240))
        LeaveRequest.objects.create(employee=self.emp, leave_type='casual', start_date=MONDAY, end_date=MONDAY,
                                    total_days=1, reason='x', status='pending')
        self.assertEqual(self.info(self.emp, MONDAY)['day_type'], Timesheet.DAY_WORKING)


class TimesheetTests(Base):
    def setUp(self):
        super().setUp()
        self.cb, self.rh, self.sc = self.project('Career Buddy'), self.project('Royal HRMS'), self.project('Smart Check')
        for p in (self.cb, self.rh, self.sc):
            self.assign(p, self.emp, self.emp2)

    def test_day_view_and_distribution(self):
        r = self.api(self.emp).get(reverse('timesheet-day'), {'date': WED.isoformat()})
        d = r.data['data']
        self.assertEqual((d['shift_start'], d['shift_end'], d['break_minutes'], d['expected_hours']),
                         ('09:00', '18:00', 60, '8.00'))
        self.assertEqual(len(d['projects']), 3)
        r = self.save_day(self.emp, WED, [(self.cb, '3'), (self.rh, '4:00'), (self.sc, 1)])
        self.assertEqual(r.status_code, 200, r.data)
        t = r.data['data']
        self.assertEqual((t['total_hours'], t['remaining_hours'], t['additional_minutes']), ('8.00', '0.00', 0))
        r = self.act(self.emp, t['id'], 'submit')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data['data']['approver']['employee_id'], 'JM')
        self.assertTrue(Notification.objects.filter(user=self.mgr, notification_type='timesheet_submitted').exists())
        week = self.api(self.emp).get(reverse('timesheet-day'), {'date': WED.isoformat()}).data['data']['week']
        self.assertEqual((week['expected_minutes'], week['logged_minutes']), (5 * 480, 480))

    def test_partial_day_allowed_unless_company_requires_full_hours(self):
        t = self.save_day(self.emp, WED, [(self.cb, '2.5')]).data['data']
        self.assertEqual(t['remaining_hours'], '5.50')
        s = ProjectSettings.get()
        s.require_full_hours_to_submit = True
        s.save()
        r = self.act(self.emp, t['id'], 'submit')
        self.assertEqual(r.status_code, 400)
        s.require_full_hours_to_submit = False
        s.save()
        self.assertEqual(self.act(self.emp, t['id'], 'submit').status_code, 200)

    def test_additional_hours_need_a_reason(self):
        t = self.save_day(self.emp, WED, [(self.cb, '6'), (self.rh, '3.5')]).data['data']
        self.assertEqual(t['additional_hours'], '1.50')
        self.assertEqual(self.act(self.emp, t['id'], 'submit').status_code, 400)
        t = self.save_day(self.emp, WED, [(self.cb, '6'), (self.rh, '3.5')], reason='Release night').data['data']
        self.assertEqual(self.act(self.emp, t['id'], 'submit').status_code, 200)

    def test_weekly_off_and_holiday_hours_are_additional(self):
        t = self.save_day(self.emp, SAT, [(self.cb, '2')]).data['data']
        self.assertEqual((t['day_type'], t['expected_minutes'], t['additional_hours']), ('weekly_off', 0, '2.00'))
        self.assertEqual(self.act(self.emp, t['id'], 'submit').status_code, 400)
        Holiday.objects.create(name='Festival', date=THU)
        cache.clear()
        t = self.save_day(self.emp, THU, [(self.cb, '1')], reason='Hotfix').data['data']
        self.assertEqual(t['day_type'], 'holiday')
        self.assertEqual(self.act(self.emp, t['id'], 'submit').status_code, 200)

    def test_entry_validation(self):
        bad = [[(self.cb, '0')], [(self.cb, '-1')], [(self.cb, 'abc')], [(self.cb, '2:75')], [(self.cb, '1.333')],
               [(self.cb, '0.01')], [(self.cb, '25')], [(self.cb, '13'), (self.rh, '12')], [(self.cb, '1'), (self.cb, '2')],
               [(self.cb, True)]]
        for entries in bad:
            self.assertEqual(self.save_day(self.emp, WED, entries).status_code, 400, entries)
        future = TODAY + datetime.timedelta(days=1)
        self.assertEqual(self.save_day(self.emp, future, [(self.cb, '1')]).status_code, 400)
        r = self.api(self.emp).put(reverse('timesheet-day'), {'date': 'not-a-date', 'entries': []}, format='json')
        self.assertEqual(r.status_code, 400)
        r = self.api(self.emp).put(reverse('timesheet-day'), {'date': WED.isoformat(),
                                                              'entries': [{'project': 'x', 'hours': 1}]}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.save_day(self.emp, MONDAY - datetime.timedelta(days=400), [(self.cb, '1')]).status_code,
                         400)                                    # before date of joining

    def test_unauthorized_and_closed_projects(self):
        other = self.project('Hidden Project')
        self.assertEqual(self.save_day(self.emp, WED, [(other, '1')]).status_code, 403)
        self.assertEqual(self.save_day(self.outsider, WED, [(self.cb, '1')]).status_code, 403)
        late = self.project('Late Start')
        self.assign(late, self.emp, start=THU)
        self.assertEqual(self.save_day(self.emp, WED, [(late, '1')]).status_code, 403)
        self.assertEqual(self.save_day(self.emp, THU, [(late, '1')]).status_code, 200)
        self.cb.status = Project.STATUS_COMPLETED
        self.cb.save()
        self.assertEqual(self.save_day(self.emp, WED, [(self.cb, '1')]).status_code, 403)
        self.cb.allow_entries_when_inactive = True
        self.cb.save()
        self.assertEqual(self.save_day(self.emp, WED, [(self.cb, '1')]).status_code, 200)

    def test_project_closed_after_draft_blocks_submit(self):
        t = self.save_day(self.emp, WED, [(self.cb, '8')]).data['data']
        self.cb.status = Project.STATUS_ON_HOLD
        self.cb.save()
        self.assertEqual(self.act(self.emp, t['id'], 'submit').status_code, 400)

    def test_manager_approval_and_locking(self):
        t = self.save_day(self.emp, WED, [(self.cb, '8')]).data['data']
        self.act(self.emp, t['id'], 'submit')
        self.assertEqual(self.act(self.emp, t['id'], 'submit').status_code, 409)          # no duplicate submission
        self.assertEqual(self.save_day(self.emp, WED, [(self.cb, '7')]).status_code, 409)  # locked once submitted
        self.assertEqual(self.act(self.hr, t['id'], 'approve').status_code, 403)          # manager exists → not HR
        self.assertEqual(self.act(self.outsider, t['id'], 'approve').status_code, 404)
        self.assertEqual(self.act(self.emp, t['id'], 'approve').status_code, 403)
        approvals = self.api(self.mgr).get(reverse('timesheet-list'), {'view': 'approvals'}).data['data']
        self.assertEqual(approvals['count'], 1)
        self.assertTrue(approvals['results'][0]['can_approve'])
        self.assertEqual(self.act(self.mgr, t['id'], 'return').status_code, 400)          # reason required
        self.assertEqual(self.act(self.mgr, t['id'], 'return', 'Split across projects').status_code, 200)
        self.assertEqual(self.save_day(self.emp, WED, [(self.cb, '4'), (self.rh, '4')]).status_code, 200)
        self.assertEqual(Timesheet.objects.get(pk=t['id']).status, 'returned')          # until resubmitted
        self.assertEqual(self.act(self.emp, t['id'], 'submit').status_code, 200)
        r = self.act(self.mgr, t['id'], 'approve')
        self.assertEqual(r.data['data']['status'], 'approved')
        self.assertEqual(self.save_day(self.emp, WED, [(self.cb, '1')]).status_code, 409)
        self.assertTrue(Notification.objects.filter(user=self.emp, notification_type='timesheet_approved').exists())

    def test_hr_fallback_without_reporting_manager(self):
        t = self.save_day(self.emp2, WED, [(self.cb, '8')]).data['data']
        r = self.act(self.emp2, t['id'], 'submit')
        self.assertIsNone(r.data['data']['approver'])
        self.assertTrue(Notification.objects.filter(user=self.hr, notification_type='timesheet_submitted').exists())
        self.assertEqual(self.act(self.badmin, t['id'], 'approve').status_code, 404)      # other branch
        self.assertEqual(self.act(self.hr, t['id'], 'approve').status_code, 200)

    def test_inactive_manager_falls_back_to_hr(self):
        t = self.save_day(self.emp, WED, [(self.cb, '8')]).data['data']
        self.act(self.emp, t['id'], 'submit')
        self.mgr.is_active = False
        self.mgr.save()
        self.assertEqual(self.act(self.hr, t['id'], 'approve').status_code, 200)

    def test_shift_change_after_submission_keeps_snapshot(self):
        t = self.save_day(self.emp, WED, [(self.cb, '8')]).data['data']
        self.act(self.emp, t['id'], 'submit')
        EmployeeShiftAssignment.objects.filter(employee=self.emp).delete()
        EmployeeShiftAssignment.objects.create(employee=self.emp, policy=self.shift('PJ-6', 9, 15, 0),
                                               effective_from=MONDAY)
        d = self.api(self.emp).get(reverse('timesheet-day'), {'date': WED.isoformat()}).data['data']
        self.assertEqual((d['expected_minutes'], d['shift_code']), (480, 'PJ-DAY'))

    def test_visibility(self):
        t = self.save_day(self.emp, WED, [(self.cb, '8')]).data['data']
        url = reverse('timesheet-detail', args=[t['id']])
        self.assertEqual(self.api(self.mgr).get(url).status_code, 200)
        self.assertEqual(self.api(self.hr).get(url).status_code, 200)
        self.assertEqual(self.api(self.outsider).get(url).status_code, 404)
        self.assertEqual(self.api(self.badmin).get(url).status_code, 404)
        mine = self.api(self.emp).get(reverse('timesheet-list')).data['data']
        self.assertEqual(mine['count'], 1)
        self.assertEqual(self.api(self.outsider).get(reverse('timesheet-list'), {'view': 'all'}).data['data']['count'],
                         0)
        self.assertEqual(self.api(self.hr).get(reverse('timesheet-list'), {'view': 'bad'}).status_code, 400)

    def test_timesheets_do_not_touch_attendance(self):
        from apps.attendance.models import AttendanceOvertime, AttendanceRecord
        before = (AttendanceRecord.objects.count(), AttendanceOvertime.objects.count())
        t = self.save_day(self.emp, WED, [(self.cb, '10')], reason='Go-live').data['data']
        self.act(self.emp, t['id'], 'submit')
        self.act(self.mgr, t['id'], 'approve')
        self.assertEqual((AttendanceRecord.objects.count(), AttendanceOvertime.objects.count()), before)


class AttendanceValidationTests(Base):
    """Timesheet hours against recorded attendance, descriptions, return / reject / reopen, backdating."""

    def setUp(self):
        super().setUp()
        self.cb, self.rh = self.project('Career Buddy'), self.project('Royal HRMS')
        for p in (self.cb, self.rh):
            self.assign(p, self.emp, self.emp2)

    def punch(self, user, kind, when):
        return AttendancePunch.objects.create(employee=user, punch_type=kind, punched_at=timezone.make_aware(when))

    def att(self, user, day, minutes, status='present', out=True, mode='office', brk=60, start=datetime.time(9)):
        """Punches worth `minutes` of work after the shift break (IN, and OUT unless out=False)."""
        AttendanceRecord.objects.update_or_create(employee=user, date=day, defaults={
            'status': status, 'work_mode': mode, 'first_punch_in': start, 'total_working_minutes': minutes})
        t_in = datetime.datetime.combine(day, start)
        self.punch(user, 'IN', t_in)
        return self.punch(user, 'OUT', t_in + datetime.timedelta(minutes=minutes + brk)) if out else None

    def submit(self, entries, reason='', justification='', desc='Built the attendance API', user=None, day=WED):
        user = user or self.emp
        r = self.save_day(user, day, entries, reason=reason, justification=justification, desc=desc)
        self.assertEqual(r.status_code, 200, r.data)
        return r.data['data']['id'], self.act(user, r.data['data']['id'], 'submit')

    def settings(self, **kw):
        s = ProjectSettings.get()
        for k, v in kw.items():
            setattr(s, k, v)
        s.save()

    def test_hours_match_attendance(self):
        self.att(self.emp, WED, 480)
        _, r = self.submit([(self.cb, '5'), (self.rh, '3')])
        self.assertEqual(r.status_code, 200, r.data)
        d = r.data['data']
        self.assertEqual((d['attendance_status'], d['attendance_minutes'], d['discrepancy_minutes'], d['flagged']),
                         ('verified', 480, 0, False))

    def test_fewer_hours_than_shift_and_attendance(self):
        self.att(self.emp, WED, 480)
        _, r = self.submit([(self.cb, '4')])
        self.assertEqual((r.status_code, r.data['data']['flagged']), (200, False))

    def test_hours_above_attendance_need_justification(self):
        self.att(self.emp, WED, 300)
        day = self.api(self.emp).get(reverse('timesheet-day'), {'date': WED.isoformat()}).data['data']
        self.assertEqual((day['attendance']['status'], day['attendance']['minutes']), ('verified', 300))
        _, r = self.submit([(self.cb, '8')])
        self.assertEqual(r.status_code, 400)
        self.assertIn('exceed your recorded attendance working hours by 3h', r.data['message'])
        self.assertIn('discrepancy_reason', r.data['data'])
        _, r = self.submit([(self.cb, '8')], justification='Client visit after punching out')
        d = r.data['data']
        self.assertEqual((r.status_code, d['discrepancy_minutes'], d['flagged']), (200, 180, True))
        self.assertEqual(d['additional_minutes'], 0)                       # separate from additional hours

    def test_additional_and_discrepancy_are_separate(self):
        self.att(self.emp, WED, 600)                                     # attendance covers 10h
        _, r = self.submit([(self.cb, '10')])
        self.assertEqual(r.status_code, 400)                             # additional-hours reason only
        self.assertIn('additional hours', r.data['message'])
        _, r = self.submit([(self.cb, '10')], reason='Release night')
        d = r.data['data']
        self.assertEqual((d['additional_minutes'], d['discrepancy_minutes'], d['flagged']), (120, 0, False))
        self.att(self.emp2, WED, 300)
        _, r = self.submit([(self.cb, '10')], reason='Release night', user=self.emp2)
        self.assertEqual(r.status_code, 400)                             # both reasons needed
        _, r = self.submit([(self.cb, '10')], reason='Release night', justification='Worked from home after 6',
                           user=self.emp2)
        d = r.data['data']
        self.assertEqual((d['additional_minutes'], d['discrepancy_minutes'], d['flagged']), (120, 300, True))

    def test_missing_incomplete_pending_and_invalid_attendance(self):
        _, r = self.submit([(self.cb, '8')])
        self.assertEqual(r.status_code, 400)                             # no attendance at all
        self.assertIn('missing', r.data['message'])
        _, r = self.submit([(self.cb, '8')], justification='Forgot to punch')
        self.assertEqual((r.data['data']['attendance_status'], r.data['data']['flagged']), ('missing', True))
        self.att(self.emp2, WED, 0, status='incomplete', out=False)
        info = pv.day_info(self.emp2, WED)
        self.assertEqual(pv.attendance_state(self.emp2, WED, info)['status'], 'incomplete')
        AttendanceCorrection.objects.create(employee=self.emp2, date=WED, punch_type='OUT', reason='forgot_to_punch',
                                            requested_out_time=datetime.time(18), status='pending')
        self.assertEqual(pv.attendance_state(self.emp2, WED, info)['status'], 'pending_correction')
        AttendanceCorrection.objects.filter(employee=self.emp2).delete()
        punch = AttendancePunch.objects.filter(employee=self.emp2).first()
        InvalidPunch.objects.create(punch=punch)
        self.assertEqual(pv.attendance_state(self.emp2, WED, info)['status'], 'invalid_punch')

    def test_attendance_corrected_after_submission_and_after_approval(self):
        out = self.att(self.emp, WED, 300)
        tid, _ = self.submit([(self.cb, '8')], justification='Missed punch')
        out.punched_at += datetime.timedelta(minutes=180)                 # corrected clock-out
        out.save()
        d = self.api(self.mgr).get(reverse('timesheet-detail', args=[tid])).data['data']
        self.assertTrue(d['attendance_changed'])
        self.assertEqual((d['attendance_now']['discrepancy_minutes'], d['discrepancy_minutes']), (0, 180))
        self.act(self.mgr, tid, 'approve')
        out.punched_at -= datetime.timedelta(minutes=300)
        out.save()
        d = self.api(self.mgr).get(reverse('timesheet-detail', args=[tid])).data['data']
        self.assertNotIn('attendance_now', d)                            # approved record stays as approved
        self.assertEqual((d['attendance_minutes'], d['discrepancy_minutes']), (300, 180))

    def test_holiday_weekly_off_and_leave_need_one_reason(self):
        _, r = self.submit([(self.cb, '2')], day=SAT)                   # weekly off, no punches
        self.assertEqual(r.status_code, 400)
        self.assertIn('additional hours', r.data['message'])
        _, r = self.submit([(self.cb, '2')], reason='Hotfix', day=SAT)
        d = r.data['data']
        self.assertEqual((r.status_code, d['attendance_status'], d['additional_minutes']), (200, 'not_expected', 120))
        LeaveRequest.objects.create(employee=self.emp2, leave_type='casual', start_date=WED, end_date=WED,
                                    total_days=1, reason='x', status='approved')
        _, r = self.submit([(self.cb, '1')], reason='Urgent call', user=self.emp2)
        self.assertEqual((r.status_code, r.data['data']['day_type']), (200, 'leave'))
        LeaveRequest.objects.create(employee=self.emp2, leave_type='casual', duration='half_morning', start_date=THU,
                                    end_date=THU, total_days=0.5, reason='x', status='approved')
        self.att(self.emp2, THU, 240)
        _, r = self.submit([(self.cb, '4')], user=self.emp2, day=THU)
        self.assertEqual((r.status_code, r.data['data']['expected_minutes'], r.data['data']['flagged']),
                         (200, 240, False))

    def night(self, until=None):
        night = self.shift('PJ-NIGHT', 22, 6, 30)
        EmployeeShiftAssignment.objects.filter(employee=self.emp).delete()
        EmployeeShiftAssignment.objects.create(employee=self.emp, policy=night, effective_from=MONDAY, effective_to=until)

    def test_overnight_shift_uses_next_morning_clock_out(self):
        self.night()
        self.punch(self.emp, 'IN', datetime.datetime.combine(WED, datetime.time(22)))
        self.punch(self.emp, 'OUT', datetime.datetime.combine(THU, datetime.time(6)))      # next calendar date
        _, r = self.submit([(self.cb, '7.5')])
        d = r.data['data']
        self.assertEqual((r.status_code, d['attendance_status'], d['attendance_minutes'], d['flagged']),
                         (200, 'verified', 450, False))                 # 8h minus the shift's 30 min break

    def test_overnight_missing_clock_out_and_next_day_punches(self):
        self.night()
        self.punch(self.emp, 'IN', datetime.datetime.combine(WED, datetime.time(22)))
        _, r = self.submit([(self.cb, '7.5')])
        self.assertEqual(r.status_code, 400)                             # genuinely no clock-out
        self.assertIn('incomplete', r.data['message'])
        # The next night's punches (THU 22:00 → FRI 06:00) belong to THU, never to WED.
        self.punch(self.emp, 'IN', datetime.datetime.combine(THU, datetime.time(22)))
        self.punch(self.emp, 'OUT', datetime.datetime.combine(FRI, datetime.time(6)))
        info = pv.day_info(self.emp, WED)
        self.assertEqual(pv.attendance_state(self.emp, WED, info)['status'], 'incomplete')
        self.assertEqual(pv.attendance_state(self.emp, THU, pv.day_info(self.emp, THU))['minutes'], 450)

    def test_overnight_clock_out_after_the_window_is_incomplete(self):
        self.night()
        self.punch(self.emp, 'IN', datetime.datetime.combine(WED, datetime.time(22)))
        self.punch(self.emp, 'OUT', datetime.datetime.combine(THU, datetime.time(20)))     # 22h later
        st = pv.attendance_state(self.emp, WED, pv.day_info(self.emp, WED))
        self.assertEqual((st['status'], st['minutes']), ('incomplete', None))   # no hours guessed
        self.assertEqual(AttendancePunch.objects.filter(employee=self.emp).count(), 2)  # nothing discarded
        _, r = self.submit([(self.cb, '7.5')], justification='Stayed for the release; clocked out late')
        d = r.data['data']
        self.assertEqual((r.status_code, d['attendance_status'], d['flagged']), (200, 'incomplete', True))

    def test_overnight_then_day_shift_and_overlap(self):
        self.night(until=WED)
        day = self.shift('PJ-EARLY', 9, 18, 60)
        EmployeeShiftAssignment.objects.create(employee=self.emp, policy=day, effective_from=THU)
        self.punch(self.emp, 'IN', datetime.datetime.combine(WED, datetime.time(22)))
        self.punch(self.emp, 'OUT', datetime.datetime.combine(THU, datetime.time(6)))
        self.punch(self.emp, 'IN', datetime.datetime.combine(THU, datetime.time(9)))      # THU's own shift
        self.punch(self.emp, 'OUT', datetime.datetime.combine(THU, datetime.time(18)))
        st = pv.attendance_state(self.emp, WED, pv.day_info(self.emp, WED))
        self.assertEqual((st['status'], st['minutes']), ('verified', 450))
        st = pv.attendance_state(self.emp, THU, pv.day_info(self.emp, THU))
        self.assertEqual((st['status'], st['minutes']), ('verified', 480))     # the 06:00 OUT is ignored
        EmployeeShiftAssignment.objects.filter(policy=day).delete()
        EmployeeShiftAssignment.objects.create(employee=self.emp, policy=self.shift('PJ-DAWN', 5, 13, 0),
                                               effective_from=THU)    # starts before the night shift ends
        _, r = self.submit([(self.cb, '7.5')])
        d = r.data['data']
        self.assertEqual((r.status_code, d['attendance_status'], d['flagged']), (200, 'unverifiable', True))

    def test_shift_break_is_deducted_once(self):
        ten = self.shift('PJ-10', 10, 19, 30)                            # 30 min break (company may differ)
        EmployeeShiftAssignment.objects.filter(employee=self.emp).delete()
        EmployeeShiftAssignment.objects.create(employee=self.emp, policy=ten, effective_from=MONDAY)
        self.att(self.emp, WED, 510, brk=30, start=datetime.time(10))   # 10:00 → 19:00
        st = pv.attendance_state(self.emp, WED, pv.day_info(self.emp, WED))
        self.assertEqual((st['status'], st['minutes'], st['source']), ('verified', 510, 'punches'))
        _, r = self.submit([(self.cb, '8.5')])
        self.assertEqual((r.status_code, r.data['data']['discrepancy_minutes']), (200, 0))
        # Historical shift: an earlier date still uses the 1 h break of the shift in force then.
        EmployeeShiftAssignment.objects.filter(employee=self.emp).update(effective_from=THU)
        EmployeeShiftAssignment.objects.create(employee=self.emp, policy=self.day_shift, effective_from=MONDAY,
                                               effective_to=WED)
        self.assertEqual(pv.attendance_state(self.emp, WED, pv.day_info(self.emp, WED))['minutes'], 480)

    def test_hr_entered_record_without_punches(self):
        AttendanceRecord.objects.create(employee=self.emp, date=WED, status='present', first_punch_in=datetime.time(9),
                                        last_punch_out=datetime.time(18), total_working_minutes=540)
        st = pv.attendance_state(self.emp, WED, pv.day_info(self.emp, WED))
        self.assertEqual((st['status'], st['minutes'], st['source'], st['recorded_minutes']),
                         ('verified', 480, 'record', 540))

    def test_history_for_authorised_users_only(self):
        self.att(self.emp, WED, 480)
        tid, _ = self.submit([(self.cb, '8')])
        self.act(self.mgr, tid, 'return', 'Add details')
        self.submit([(self.cb, '8')], desc='Built and tested the attendance API')
        self.act(self.mgr, tid, 'approve')
        url = reverse('timesheet-history', args=[tid])
        rows = self.api(self.mgr).get(url).data['data']
        self.assertEqual([r['action'] for r in rows], ['timesheet_submitted', 'timesheet_returned',
                                                       'timesheet_resubmitted', 'timesheet_approved'])
        self.assertEqual(rows[1]['reason'], 'Add details')
        self.assertNotIn('ip_address', rows[0])
        self.assertEqual(self.api(self.hr).get(url).status_code, 200)
        self.assertEqual(self.api(self.emp).get(url).status_code, 403)           # not the employee
        self.assertEqual(self.api(self.outsider).get(url).status_code, 404)
        self.assertEqual(self.api(self.badmin).get(url).status_code, 404)        # other branch
        d = self.api(self.mgr).get(reverse('timesheet-detail', args=[tid])).data['data']
        self.assertTrue(d['can_view_history'])

    def test_tolerance_and_not_tracked(self):
        self.settings(discrepancy_tolerance_minutes=30)
        self.att(self.emp, WED, 450)
        _, r = self.submit([(self.cb, '8')])
        d = r.data['data']
        self.assertEqual((r.status_code, d['discrepancy_minutes'], d['flagged']), (200, 30, False))  # shown, not flagged
        with only_modules('projects'):
            _, r = self.submit([(self.cb, '8')], user=self.emp2)
            self.assertEqual((r.status_code, r.data['data']['attendance_status']), (200, 'not_tracked'))

    def test_description_required_on_submit_only(self):
        self.att(self.emp, WED, 480)
        r = self.save_day(self.emp, WED, [(self.cb, '8')], desc='   ')
        self.assertEqual(r.status_code, 200)                             # drafts may be incomplete
        r = self.act(self.emp, r.data['data']['id'], 'submit')
        self.assertEqual(r.status_code, 400)
        self.assertIn('description', r.data['data'])
        self.assertEqual(self.save_day(self.emp, WED, [(self.cb, '8')], desc='x' * 1001).status_code, 400)

    def test_return_resubmit_and_audit(self):
        self.att(self.emp, WED, 480)
        tid, _ = self.submit([(self.cb, '8')])
        self.assertEqual(self.act(self.mgr, tid, 'return', 'Split it per project').status_code, 200)
        self.assertTrue(Notification.objects.filter(user=self.emp, notification_type='timesheet_returned').exists())
        _, r = self.submit([(self.cb, '5'), (self.rh, '3')])
        self.assertEqual(r.status_code, 200, r.data)
        self.assertTrue(Notification.objects.filter(user=self.mgr, notification_type='timesheet_resubmitted').exists())
        log = AuditLog.objects.filter(module='projects', object_id=tid, action='timesheet_resubmitted').get()
        self.assertEqual([e['minutes'] for e in log.changes['previous_entries']], [480])
        self.assertEqual(len(log.changes['entries']), 2)
        self.assertTrue(AuditLog.objects.filter(object_id=tid, action='timesheet_returned').exists())

    def test_rejection_is_final(self):
        self.att(self.emp, WED, 480)
        tid, _ = self.submit([(self.cb, '8')])
        self.assertEqual(self.act(self.mgr, tid, 'reject').status_code, 400)
        self.assertEqual(self.act(self.mgr, tid, 'reject', 'Not project work').status_code, 200)
        self.assertEqual(self.save_day(self.emp, WED, [(self.cb, '8')]).status_code, 409)
        self.assertEqual(self.act(self.emp, tid, 'submit').status_code, 409)
        self.assertEqual(Timesheet.objects.filter(employee=self.emp, work_date=WED).count(), 1)

    def test_reopen_approved(self):
        self.att(self.emp, WED, 480)
        tid, _ = self.submit([(self.cb, '8')])
        self.act(self.mgr, tid, 'approve')
        self.assertEqual(self.act(self.mgr, tid, 'reopen', 'x').status_code, 403)      # manager: no permission
        self.assertEqual(self.act(self.hr, tid, 'reopen').status_code, 400)            # reason required
        r = self.act(self.hr, tid, 'reopen', 'Wrong project')
        self.assertEqual((r.status_code, r.data['data']['status']), (200, 'returned'))
        log = AuditLog.objects.get(object_id=tid, action='timesheet_reopened')
        self.assertEqual(log.changes['previous_approval']['approved_by'], 'JM')
        _, r = self.submit([(self.cb, '8')])
        self.assertEqual(r.data['data']['status'], 'submitted')                        # fresh approval needed
        self.assertEqual(self.act(self.hr, tid, 'approve').status_code, 403)           # manager still decides

    def test_backdating_limit(self):
        self.att(self.emp, WED, 480)
        tid, _ = self.submit([(self.cb, '8')])                          # WED is about two weeks back
        self.act(self.mgr, tid, 'return', 'Fix it')
        self.settings(backdate_limit_days=3)
        self.assertEqual(self.save_day(self.emp2, WED, [(self.cb, '8')]).status_code, 400)
        _, r = self.submit([(self.cb, '8')])                            # a returned one may still be fixed
        self.assertEqual(r.status_code, 200, r.data)
        self.settings(backdate_limit_days=None)
        self.assertEqual(self.save_day(self.emp2, WED, [(self.cb, '8')]).status_code, 200)

    def test_settings_validation(self):
        url = reverse('project-settings')
        for bad in ({'discrepancy_tolerance_minutes': -1}, {'discrepancy_tolerance_minutes': 241},
                    {'discrepancy_tolerance_minutes': '1.5'}, {'discrepancy_tolerance_minutes': True},
                    {'backdate_limit_days': 0}, {'backdate_limit_days': 366}, {'backdate_limit_days': 'x'}):
            self.assertEqual(self.api(self.hr).patch(url, bad, format='json').status_code, 400, bad)
        r = self.api(self.hr).patch(url, {'discrepancy_tolerance_minutes': 15, 'backdate_limit_days': 30},
                                    format='json')
        self.assertEqual((r.data['data']['discrepancy_tolerance_minutes'], r.data['data']['backdate_limit_days']),
                         (15, 30))
        r = self.api(self.hr).patch(url, {'backdate_limit_days': None}, format='json')
        self.assertIsNone(r.data['data']['backdate_limit_days'])
        self.assertEqual(self.api(self.emp).patch(url, {'backdate_limit_days': 5}, format='json').status_code, 403)


class ProjectDeletionTests(Base):
    """Only unused projects (no recorded hours) can be deleted; used ones must be archived."""

    def url(self, p):
        return reverse('project-detail', args=[p.pk])

    def delete(self, p, user=None):
        return self.api(user or self.hr).delete(self.url(p))

    def logged(self, p, user=None, status='draft'):
        user = user or self.emp
        self.assign(p, user)
        r = self.save_day(user, WED, [(p, '8')])
        self.assertEqual(r.status_code, 200, r.data)
        Timesheet.objects.filter(pk=r.data['data']['id']).update(status=status)

    def test_unused_project_is_deleted_with_assignments_and_audited(self):
        p = self.project('Career Buddy', description='Pilot')
        self.assign(p, self.emp, self.emp2)
        detail = self.api(self.hr).get(self.url(p)).data['data']
        self.assertFalse(detail['has_recorded_hours'])
        r = self.delete(p)
        self.assertEqual(r.status_code, 200, r.data)
        self.assertIn(p.project_code, r.data['message'])
        self.assertFalse(Project.objects.filter(pk=p.pk).exists())
        self.assertFalse(ProjectMember.objects.filter(project_id=p.pk).exists())
        log = AuditLog.objects.get(action='project_deleted', object_id=str(p.pk))
        self.assertEqual(log.user, self.hr)
        c = log.changes
        self.assertEqual((c['project_code'], c['name'], c['status'], c['description']),
                         (p.project_code, 'Career Buddy', 'active', 'Pilot'))
        self.assertEqual(c['assignments_removed'], 2)
        self.assertEqual(len(c['assigned_employees']), 2)
        self.assertEqual(c['deleted_by'], 'HR')
        self.assertTrue(c['deleted_at'])
        listed = self.api(self.hr).get(reverse('project-list')).data['data']['results']
        self.assertNotIn(str(p.pk), {x['id'] for x in listed})

    def test_archived_unused_project_can_be_deleted(self):
        p = self.project()
        self.assertEqual(self.api(self.hr).patch(self.url(p), {'status': 'archived'}, format='json').status_code, 200)
        self.assertEqual(self.delete(p).status_code, 200)
        self.assertFalse(Project.objects.filter(pk=p.pk).exists())

    def test_project_with_hours_in_any_timesheet_status_is_not_deleted(self):
        for st in ('draft', 'submitted', 'approved', 'rejected', 'returned'):
            with self.subTest(status=st):
                p = self.project(f'Used {st}')
                self.logged(p, status=st)
                self.assertTrue(self.api(self.hr).get(self.url(p)).data['data']['has_recorded_hours'])
                r = self.delete(p)
                self.assertEqual(r.status_code, 409, r.data)
                self.assertIn('Archive it instead', r.data['message'])
                self.assertTrue(Project.objects.filter(pk=p.pk).exists())
                self.assertTrue(ProjectMember.objects.filter(project=p).exists())
                self.assertTrue(pv.TimesheetEntry.objects.filter(project=p).exists())
                self.assertFalse(AuditLog.objects.filter(action='project_deleted', object_id=str(p.pk)).exists())
                Timesheet.objects.filter(employee=self.emp, work_date=WED).delete()   # free the day for the next one

    def test_archived_project_with_hours_is_not_deleted(self):
        p = self.project()
        self.logged(p, status='approved')
        Project.objects.filter(pk=p.pk).update(status='archived')
        self.assertEqual(self.delete(p).status_code, 409)
        self.assertTrue(Project.objects.filter(pk=p.pk).exists())

    def test_permissions(self):
        p = self.project()
        view_assign = make_role('pj_view_assign', permission_codenames=['projects.view', 'projects.assign'])
        va = make_user('pj.va@test.com', role=view_assign, full_name='VA', branch='North', employee_id='JVA')
        for user in (self.badmin, va, self.mgr, self.emp, self.outsider):   # branch-limited, no manage, employees
            with self.subTest(user=user.email):
                self.assertEqual(self.delete(p, user).status_code, 403)
        self.assertTrue(Project.objects.filter(pk=p.pk).exists())
        admin_role = make_role('pj_settings', permission_codenames=['settings.edit'])
        admin = make_user('pj.admin@test.com', role=admin_role, full_name='Admin', employee_id='JAD')
        self.assertEqual(self.delete(p, admin).status_code, 200)                              # System Admin
        q = self.project('Second')
        su = make_user('pj.su@test.com', full_name='Super', employee_id='JSU', is_superuser=True, is_staff=True)
        self.assertEqual(self.delete(q, su).status_code, 200)

    def test_already_deleted_and_unknown_project(self):
        p = self.project()
        self.assertEqual(self.delete(p).status_code, 200)
        r = self.delete(p)
        self.assertEqual(r.status_code, 404)
        self.assertIn('already have been deleted', r.data['message'])

    def test_hours_recorded_while_waiting_for_the_lock(self):
        """Hours committed by another request before the lock is granted are seen by the re-check."""
        p, other = self.project('Target'), self.project('Other')
        self.assign(p, self.emp)
        self.logged(other)
        entry = pv.TimesheetEntry.objects.get(project=other)
        real = Project.objects.select_for_update

        def lock(*a, **kw):
            pv.TimesheetEntry.objects.filter(pk=entry.pk).update(project=p)   # the "concurrent" save lands first
            return real(*a, **kw)

        with mock.patch.object(Project.objects, 'select_for_update', side_effect=lock):
            r = self.delete(p)
        self.assertEqual(r.status_code, 409, r.data)
        self.assertTrue(Project.objects.filter(pk=p.pk).exists())
        self.assertTrue(ProjectMember.objects.filter(project=p).exists())

    def test_hours_recorded_after_the_check_are_protected_by_the_database(self):
        """If hours slip in after the check, the PROTECT foreign key stops the delete and nothing is removed."""
        p = self.project()
        self.logged(p)
        fake = mock.MagicMock()
        fake.objects.filter.return_value.values.return_value.distinct.return_value.count.return_value = 0
        with mock.patch.object(pv, 'TimesheetEntry', fake):
            r = self.delete(p)
        self.assertEqual(r.status_code, 409, r.data)
        self.assertIn('was not deleted', r.data['message'])
        self.assertTrue(Project.objects.filter(pk=p.pk).exists())
        self.assertTrue(ProjectMember.objects.filter(project=p).exists())             # rolled back
        self.assertFalse(AuditLog.objects.filter(action='project_deleted').exists())


class ProjectAssignmentStatusTests(Base):
    """New assignments only to Active projects (single and bulk, and reopening an
    ended one); existing assignments survive status changes; deletion messages."""

    def status(self, p, st):
        r = self.api(self.hr).patch(reverse('project-detail', args=[p.pk]), {'status': st}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        return r.data['data']

    def detail(self, p):
        return self.api(self.hr).get(reverse('project-detail', args=[p.pk])).data['data']

    def test_only_active_projects_take_new_assignments_single_and_bulk(self):
        for st, label in (('on_hold', 'Inactive'), ('completed', 'Completed'), ('archived', 'Archived')):
            with self.subTest(status=st):
                p = self.project(f'Status {st}')
                self.status(p, st)
                self.assertFalse(self.detail(p)['can_assign'])
                for users in ((self.emp,), (self.emp, self.emp2)):              # single and bulk
                    r = self.assign(p, *users)
                    self.assertEqual(r.status_code, 400, r.data)
                    self.assertIn(f'is {label}', r.data['message'])
                    self.assertIn('only to an Active project', r.data['message'])
                self.assertFalse(ProjectMember.objects.filter(project=p).exists())
        p = self.project('Live')
        self.assertTrue(self.detail(p)['can_assign'])
        self.assertEqual(self.assign(p, self.emp, self.emp2).status_code, 201)
        self.assertEqual(ProjectMember.objects.filter(project=p).count(), 2)

    def test_assignments_are_kept_when_inactive_and_new_ones_allowed_when_active_again(self):
        p = self.project()
        self.assertEqual(self.assign(p, self.emp, self.emp2).status_code, 201)
        before = list(ProjectMember.objects.filter(project=p).values_list('pk', 'start_date', 'end_date'))
        self.status(p, 'on_hold')
        after = list(ProjectMember.objects.filter(project=p).values_list('pk', 'start_date', 'end_date'))
        self.assertEqual(after, before)                                           # untouched
        self.assertEqual(self.detail(p)['members'], 2)
        self.assertEqual(self.assign(p, self.outsider).status_code, 400)
        self.status(p, 'active')
        self.assertEqual(self.assign(p, self.outsider).status_code, 201)
        self.assertEqual(ProjectMember.objects.filter(project=p).count(), 3)

    def test_reopening_an_ended_assignment_needs_an_active_project_ending_does_not(self):
        p = self.project()
        self.assign(p, self.emp)
        m = ProjectMember.objects.get(project=p)
        url = reverse('project-member-detail', args=[m.pk])
        self.assertEqual(self.api(self.hr).patch(url, {'end_date': FRI.isoformat()}, format='json').status_code, 200)
        self.status(p, 'on_hold')
        for end in (None, (FRI + datetime.timedelta(days=7)).isoformat()):     # reopen / extend
            r = self.api(self.hr).patch(url, {'end_date': end}, format='json')
            self.assertEqual(r.status_code, 400, r.data)
            self.assertIn('only to an Active project', r.data['message'])
        r = self.api(self.hr).patch(url, {'end_date': WED.isoformat()}, format='json')   # shorten: allowed
        self.assertEqual(r.status_code, 200, r.data)
        self.status(p, 'active')
        self.assertEqual(self.api(self.hr).patch(url, {'end_date': None}, format='json').status_code, 200)

    def test_permissions_unchanged(self):
        p = self.project()
        self.assertEqual(self.assign(p, self.emp2, by=self.emp).status_code, 403)          # employee
        self.assertEqual(self.assign(p, self.emp, by=self.badmin).status_code, 403)        # other branch
        self.assertEqual(self.assign(p, self.south, by=self.badmin).status_code, 201)
        self.status(p, 'on_hold')
        self.assertEqual(self.assign(p, self.emp2, by=self.emp).status_code, 403)          # still 403, not 400

    def test_delete_reports_every_assignment_and_a_clear_reason_when_refused(self):
        p = self.project('With people')
        self.assign(p, self.emp, self.emp2)
        m = ProjectMember.objects.get(project=p, employee=self.emp)
        self.api(self.hr).patch(reverse('project-member-detail', args=[m.pk]), {'end_date': MONDAY.isoformat()},
                                format='json')
        d = self.detail(p)
        self.assertEqual((d['assignments_total'], d['has_recorded_hours']), (2, False))   # ended one included
        r = self.api(self.hr).delete(reverse('project-detail', args=[p.pk]))
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data['message'], f'Project {p.project_code} \u2014 With people was deleted.')
        self.assertFalse(ProjectMember.objects.filter(project_id=p.pk).exists())
        used = self.project('Used')
        self.assign(used, self.emp2)
        self.assertEqual(self.save_day(self.emp2, WED, [(used, '4')]).status_code, 200)
        self.status(used, 'on_hold')
        r = self.api(self.hr).delete(reverse('project-detail', args=[used.pk]))
        self.assertEqual(r.status_code, 409)
        self.assertIn(f'Hours were recorded against {used.project_code} on 1 timesheet day(s)', r.data['message'])
        self.assertEqual(ProjectMember.objects.filter(project=used).count(), 1)          # nothing removed
