"""An account an administrator disabled (Employee Directory > Actions > Disable Employee) is left out of everything that runs: the Project
Budgeting employee list, attendance, leave credit, headcount, notices, pickers and approvals. Their records stay, and enabling the
account brings them back. Payroll has its own tests: apps/payroll/tests_disabled_account_payroll.py."""
from __future__ import annotations

import datetime
import hashlib
from decimal import Decimal

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import AuditLog, ExternalAPIKey, OrgUnit, Placement, Position, User
from apps.accounts.services_account_access import disable_login, enable_login
from apps.accounts.services_approver_assignment import approver_refusal, KIND_DOTTED_LINE
from apps.accounts.services_headcount import current_workforce, get_headcount
from apps.accounts.services_hr_partner import branch_hr_partner
from apps.accounts.services_lifecycle_status import attendance_eligible_q
from apps.accounts.services_reporting_line import resolve_manager
from apps.hrms.models import LeaveBalance, LeavePolicy
from apps.hrms.tasks import reset_annual_leave_balances
from apps.notifications.models import Notification
from apps.notifications.signals import _notify

BRANCH = 'Left Out Branch'
API_KEY = 'eak_left_out_key'


def reload(user: User) -> User:
    return User.objects.get(pk=user.pk)


class LeftOutBase(TestCase):
    def setUp(self):
        cache.clear()
        self.admin = make_user('left-admin@test.com', employee_id='LFT-ADM', branch=BRANCH, is_superuser=True)
        self.person = make_user('left-person@test.com', employee_id='LFT-1', branch=BRANCH, full_name='Left Out')
        self.colleague = make_user('left-colleague@test.com', employee_id='LFT-2', branch=BRANCH)

    def disable(self, user: User) -> User:
        with self.captureOnCommitCallbacks(execute=True):
            disable_login(user, self.admin, 'Security review')
        return reload(user)

    def enable(self, user: User) -> User:
        with self.captureOnCommitCallbacks(execute=True):
            enable_login(user, self.admin, 'Review closed')
        return reload(user)


class ProjectBudgetingTests(LeftOutBase):
    def setUp(self):
        super().setUp()
        ExternalAPIKey.objects.create(name='budgeting', key_hash=hashlib.sha256(API_KEY.encode()).hexdigest(), is_active=True)

    def fetch(self, url: str, **params) -> dict:
        response = APIClient().get(url, params, HTTP_X_API_KEY=API_KEY)
        self.assertEqual(response.status_code, 200, response.data)
        return response.data['data']

    def listed(self, **params) -> dict:
        rows = self.fetch(reverse('external-employee-list'), page_size=100, **params)['results']
        return {row['employee_id']: row for row in rows}

    def test_a_disabled_person_is_not_in_the_list_budgeting_fetches_and_returns_when_enabled(self):
        self.assertIn('LFT-1', self.listed())
        self.disable(self.person)
        self.assertNotIn('LFT-1', self.listed())
        self.assertIn('LFT-2', self.listed())
        self.enable(self.person)
        self.assertIn('LFT-1', self.listed())

    def test_the_full_list_and_the_single_lookup_say_not_active_without_an_exit_date(self):
        self.disable(self.person)
        single = self.fetch(reverse('external-employee-detail', args=['LFT-1']))
        for row in (self.listed(include_inactive='true')['LFT-1'], single):
            self.assertEqual((row['is_active'], row['exit_date']), (False, None))

    def test_a_change_feed_reports_the_person_as_not_active(self):
        since = timezone.now().isoformat()
        self.disable(self.person)
        self.assertFalse(self.listed(include_inactive='true', updated_since=since)['LFT-1']['is_active'])

    def test_the_list_still_needs_the_key(self):
        self.assertEqual(APIClient().get(reverse('external-employee-list')).status_code, 401)


class DailyWorkTests(LeftOutBase):
    def test_not_expected_at_work_and_not_counted_until_enabled_again(self):
        self.disable(self.person)
        people = User.objects.filter(branch=BRANCH)
        self.assertNotIn(self.person, people.filter(attendance_eligible_q()))
        self.assertNotIn(self.person, current_workforce(BRANCH))
        counts = get_headcount(branch=BRANCH)
        self.assertEqual((counts['total'], counts['disabled'], counts['exited']), (2, 1, 0))
        self.enable(self.person)
        self.assertIn(self.person, people.filter(attendance_eligible_q()))
        self.assertEqual(get_headcount(branch=BRANCH)['total'], 3)

    def test_the_directory_still_lists_them_but_not_as_active(self):
        self.disable(self.person)
        client = APIClient()
        client.force_authenticate(user=self.admin)

        def ids(**params) -> set:
            rows = client.get('/api/employees/', {'page_size': 100, 'branch': BRANCH, **params}).data['data']['results']
            return {row['employee_id'] for row in rows}

        self.assertIn('LFT-1', ids())
        self.assertEqual(ids(account_access='disabled'), {'LFT-1'})
        self.assertNotIn('LFT-1', ids(status='onboarding') | ids(status='active'))

    def test_no_notices_while_disabled(self):
        person = self.disable(self.person)
        _notify(person, 'Title', 'Message', 'system', 'system')
        _notify(self.colleague, 'Title', 'Message', 'system', 'system')
        self.assertEqual(list(Notification.objects.filter(title='Title').values_list('user_id', flat=True)), [self.colleague.pk])


class ApproverTests(LeftOutBase):
    def setUp(self):
        super().setUp()
        company = OrgUnit.objects.create(name='Left Out Company')
        department = OrgUnit.objects.create(name='Left Out Department', parent=company)
        self.head_above = make_user('left-above@test.com', employee_id='LFT-3', branch=BRANCH)
        self.head = make_user('left-head@test.com', employee_id='LFT-4', branch=BRANCH)
        with self.captureOnCommitCallbacks(execute=True):
            self.seat(company, 'Director', self.head_above, is_chief=True)
            self.seat(department, 'Head', self.head, is_chief=True)
            self.seat(department, 'Executive', self.person)

    @staticmethod
    def seat(unit: OrgUnit, title: str, holder: User, *, is_chief: bool = False) -> None:
        position = Position.objects.create(org_unit=unit, title=title, is_chief=is_chief, can_manage_team=is_chief)
        Placement.objects.create(position=position, employee=holder, effective_from=timezone.localdate() - datetime.timedelta(days=30))

    def test_the_team_reports_to_the_next_head_up_and_back_again(self):
        self.assertEqual(reload(self.person).reporting_manager, self.head)
        self.disable(self.head)
        person = reload(self.person)
        self.assertEqual((person.reporting_manager, resolve_manager(person)), (self.head_above, self.head_above))
        self.assertTrue(Placement.objects.filter(employee=self.head, effective_to__isnull=True).exists(), 'The seat stays theirs.')
        self.enable(self.head)
        self.assertEqual(reload(self.person).reporting_manager, self.head)

    def test_a_disabled_person_cannot_be_chosen_as_an_approver_or_found_as_hr(self):
        approver_role = make_role('left_hr', permission_codenames=['leave.approve', 'onboarding.approve', 'employees.edit'])
        hr_person = make_user('left-hr@test.com', role=approver_role, employee_id='LFT-5', branch='Left Out HR Branch')
        self.assertIsNone(approver_refusal(hr_person, self.person, KIND_DOTTED_LINE))
        self.assertEqual(branch_hr_partner('Left Out HR Branch'), hr_person)
        hr_person = self.disable(hr_person)
        self.assertIn('inactive', approver_refusal(hr_person, self.person, KIND_DOTTED_LINE))
        self.assertIsNone(branch_hr_partner('Left Out HR Branch'))

    def test_saving_an_employee_keeps_their_disabled_hr_person_but_a_new_one_is_refused(self):
        self.person.hr = self.head
        self.person.save(update_fields=['hr'])
        self.disable(self.head)
        client = APIClient()
        client.force_authenticate(user=self.admin)

        def save(employee: User) -> int:
            return client.patch(f'/api/employees/{employee.employee_id}/', {'hr_id': str(self.head.pk), 'phone': '9000000001'}, format='json').status_code

        self.assertEqual(save(self.person), 200)
        self.assertEqual(save(self.colleague), 400)


class LeaveCreditTests(LeftOutBase):
    def setUp(self):
        super().setUp()
        LeavePolicy.objects.all().delete()
        LeavePolicy.objects.create(leave_type='casual', annual_days=12, can_carry_forward=True, max_carry_forward_days=5)
        self.year = timezone.localdate().year
        LeaveBalance.objects.create(employee=self.person, leave_type='casual', year=self.year - 1, total_days=12, used_days=4)

    def balance(self) -> LeaveBalance | None:
        return LeaveBalance.objects.filter(employee=self.person, leave_type='casual', year=self.year).first()

    def test_the_yearly_job_leaves_a_disabled_person_out_and_enabling_gives_the_credit(self):
        self.disable(self.person)
        reset_annual_leave_balances()
        self.assertIsNone(self.balance())
        self.assertTrue(LeaveBalance.objects.filter(employee=self.colleague, year=self.year).exists())
        User.objects.filter(pk=self.person.pk).update(login_disabled_at=timezone.now() - datetime.timedelta(days=366))
        self.enable(self.person)
        balance = self.balance()
        self.assertEqual((balance.total_days, balance.carried_forward), (Decimal('17.0'), Decimal('5.0')))

    def test_enabling_within_the_same_year_changes_no_balance(self):
        self.disable(self.person)
        self.enable(self.person)
        self.assertIsNone(self.balance())

    def test_the_yearly_job_still_credits_everybody_else_as_before(self):
        reset_annual_leave_balances()
        balance = self.balance()
        self.assertEqual((balance.total_days, balance.carried_forward), (Decimal('17.0'), Decimal('5.0')))
        self.assertEqual(reset_annual_leave_balances()['created'], 0)


class WhoMayDisableTests(LeftOutBase):
    def url(self) -> str:
        return f'/api/employees/{self.person.pk}/account/disable/'

    def test_no_login_and_a_plain_employee_are_refused_and_nobody_is_left_out(self):
        self.assertEqual(APIClient().post(self.url(), {'reason': 'x'}, format='json').status_code, 401)
        client = APIClient()
        client.force_authenticate(user=self.colleague)
        self.assertEqual(client.post(self.url(), {'reason': 'x'}, format='json').status_code, 403)
        self.assertTrue(reload(self.person).is_available)
        self.assertFalse(AuditLog.objects.filter(action='employee_account_disabled').exists())

    def test_hr_of_another_branch_is_refused(self):
        role = make_role('left_far_hr', permission_codenames=['employees.view', 'employees.edit', 'employees.reset_password'])
        client = APIClient()
        client.force_authenticate(user=make_user('left-far@test.com', role=role, employee_id='LFT-9', branch='Elsewhere'))
        self.assertEqual(client.post(self.url(), {'reason': 'x'}, format='json').status_code, 404)
        self.assertTrue(reload(self.person).is_available)
