"""The notice period: 30 days on probation, 60 after confirmation, changeable by an administrator, and used by a resignation."""
from __future__ import annotations

import datetime
from unittest import mock

from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.factories import TEST_BRANCH_NAME, make_role, make_user
from apps.accounts.models import AuditLog, User
from apps.accounts.services_employment_defaults import default_terms
from apps.accounts.services_notice_period import notice_days
from apps.hrms.models import SeparationActivity, SeparationRequest

RULE_URL = '/api/employees/notice-rule/'
MISSING = 'apps.accounts.services_notice_period.has_table'


class _Notice(TestCase):
    def setUp(self):
        cache.clear()
        self.hr = make_user('notice-hr@example.com', role=make_role('notice_hr', permission_codenames=['employees.view', 'employees.edit']),
                            branch=TEST_BRANCH_NAME, employee_id='NPHR', onboarding_status=User.ONBOARDING_COMPLETE)
        self.admin = make_user('notice-admin@example.com', role=make_role('notice_admin', permission_codenames=['settings.edit']),
                               branch=TEST_BRANCH_NAME, employee_id='NPADM', onboarding_status=User.ONBOARDING_COMPLETE)
        self.employee = make_user('notice-employee@example.com', branch=TEST_BRANCH_NAME, employee_id='NP1', employment_status='probation',
                                  onboarding_status=User.ONBOARDING_COMPLETE)

    def api(self, user: User | None) -> APIClient:
        client = APIClient()
        if user is not None:
            client.force_authenticate(user=user)
        return client

    def confirm(self, **extra) -> None:
        User.objects.filter(pk=self.employee.pk).update(employment_status='confirmed', **extra)
        self.employee.refresh_from_db()


class RuleTests(_Notice):
    def test_thirty_days_on_probation_and_sixty_after_confirmation(self):
        self.assertEqual(notice_days(self.employee), 30)
        self.confirm()
        self.assertEqual(notice_days(self.employee), 60)

    def test_an_agreed_number_applies_after_confirmation_only(self):
        self.employee.notice_period_days = 90
        self.assertEqual(notice_days(self.employee), 30)
        self.confirm(notice_period_days=90)
        self.assertEqual(notice_days(self.employee), 90)

    def test_an_administrator_changes_the_company_numbers(self):
        response = self.api(self.admin).put(RULE_URL, {'probation_notice_days': 15, 'confirmed_notice_days': 45}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual((notice_days(self.employee), default_terms()['notice_period_days']), (15, 45))
        self.assertEqual(AuditLog.objects.get(action='notice_rule_updated').changes['confirmed_notice_days'], {'from': 60, 'to': 45})

    def test_only_whole_numbers_up_to_a_year(self):
        for value in ('', -1, 366, 'soon', 1.5, None):
            response = self.api(self.admin).put(RULE_URL, {'probation_notice_days': value, 'confirmed_notice_days': 60}, format='json')
            self.assertEqual((response.status_code, list(response.data['data'])), (400, ['probation_notice_days']), value)

    def test_who_may_read_and_change_it(self):
        body = {'probation_notice_days': 1, 'confirmed_notice_days': 1}
        for user, read, change in ((None, 401, 401), (self.employee, 403, 403), (self.hr, 200, 403), (self.admin, 200, 200)):
            self.assertEqual((self.api(user).get(RULE_URL).status_code, self.api(user).put(RULE_URL, body, format='json').status_code), (read, change))

    def test_the_starting_numbers_apply_until_the_database_is_updated(self):
        with mock.patch(MISSING, return_value=False), mock.patch('apps.accounts.views_employment_change.has_table', return_value=False):
            self.assertEqual(notice_days(self.employee), 30)
            response = self.api(self.admin).put(RULE_URL, {'probation_notice_days': 15, 'confirmed_notice_days': 45}, format='json')
            self.assertEqual(response.status_code, 409)
            self.assertFalse(self.api(self.admin).get(RULE_URL).data['data']['is_ready'])


class ResignationTests(_Notice):
    def file(self, user: User, **changes):
        today = timezone.localdate()
        body = {'separation_type': 'resignation', 'reason': 'other', 'reason_note': 'Moving to another city', 'request_date': today.isoformat(),
                'proposed_last_working_day': (today + datetime.timedelta(days=30)).isoformat(), **changes}
        return self.api(user).post('/api/separation/requests/', body, format='json')

    def test_a_resignation_takes_the_notice_from_the_terms_whatever_the_form_says(self):
        response = self.file(self.employee, notice_period_days=1)
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(SeparationRequest.objects.get(employee=self.employee).notice_period_days, 30)

    def test_after_confirmation_it_is_sixty(self):
        self.confirm()
        self.file(self.employee)
        self.assertEqual(SeparationRequest.objects.get(employee=self.employee).notice_period_days, 60)

    def test_the_employee_cannot_change_it_later(self):
        self.file(self.employee)
        request = SeparationRequest.objects.get(employee=self.employee)
        response = self.api(self.employee).patch(f'/api/separation/requests/{request.pk}/', {'notice_period_days': 0, 'comments': 'Hello'}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        request.refresh_from_db()
        self.assertEqual((request.notice_period_days, request.comments), (30, 'Hello'))

    def test_hr_may_agree_on_another_number_and_the_history_says_so(self):
        response = self.file(self.hr, employee_id='NP1', notice_period_days=10)
        self.assertEqual(response.status_code, 201, response.data)
        request = SeparationRequest.objects.get(employee=self.employee)
        self.assertEqual(request.notice_period_days, 10)
        self.assertTrue(SeparationActivity.objects.filter(request=request, message__contains='10 days').exists())

    def test_the_form_can_ask_for_the_notice(self):
        url = '/api/separation/notice-period/'
        self.assertEqual(self.api(self.employee).get(url).data['data']['current_days'], 30)
        self.assertEqual(self.api(self.hr).get(url, {'employee_id': 'NP1'}).data['data']['current_days'], 30)
        outsider = make_user('notice-outside@example.com', role=make_role('notice_out', permission_codenames=['employees.view']),
                             branch='Somewhere Else', employee_id='NPOUT', onboarding_status=User.ONBOARDING_COMPLETE)
        for user, expected in ((None, 401), (self.employee, 403), (outsider, 404)):
            self.assertEqual(self.api(user).get(url, {'employee_id': 'NPHR'}).status_code, expected)
