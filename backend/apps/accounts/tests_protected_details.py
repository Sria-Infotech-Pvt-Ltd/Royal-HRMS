"""
Protected details of an employee whose onboarding is complete: they cannot be edited directly by anybody, and change only through a name
correction (with a reason) or an employment change (with a reason and an effective date).
"""
from __future__ import annotations

import datetime

from django.contrib.admin.sites import site
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.factories import TEST_BRANCH_NAME, make_role, make_user
from apps.accounts.models import AuditLog, EmployeeCodeSeries, EmployeeProfile, EmploymentAction, User
from apps.accounts.tasks import apply_scheduled_employment_actions
from apps.branch.models import Branch, City, State

OTHER_BRANCH = 'Second Test Branch'
HR_RIGHTS = ['employees.view', 'employees.edit', 'employees.approve', 'employees.confirm']


class _Protected(TestCase):
    def setUp(self):
        cache.clear()
        state, _ = State.objects.get_or_create(code='TG', defaults={'name': 'Telangana'})
        city, _ = City.objects.get_or_create(name='Hyderabad', state=state)
        for number, name in enumerate((TEST_BRANCH_NAME, OTHER_BRANCH)):
            Branch.objects.get_or_create(branch_name=name, defaults={'branch_code': f'TB{number}', 'address': f'{name} Road', 'state': state, 'city': city})
        EmployeeCodeSeries.objects.update_or_create(employment_type='Permanent', defaults={
            'range_start': 7700000, 'range_end': 7709999, 'next_sequence': 7700001})
        self.hr = self.person('hr', HR_RIGHTS)
        self.editor = self.person('editor', ['employees.view', 'employees.edit'])
        self.admin = make_user('protected-admin@example.com', branch=TEST_BRANCH_NAME, employee_id='PDADMIN', is_superuser=True)
        self.employee = make_user(
            'protected-employee@example.com', branch=TEST_BRANCH_NAME, employee_id='33000001', full_name='Asha Devi Verma', employee_type='Contract',
            date_of_joining=datetime.date(2024, 5, 6), onboarding_status=User.ONBOARDING_COMPLETE, work_location=f'{TEST_BRANCH_NAME} Road',
        )
        EmployeeProfile.objects.update_or_create(user=self.employee, defaults={'middle_name': 'Devi', 'salutation': 'Ms.', 'display_name': 'Ms. Asha Devi Verma'})
        self.today = timezone.localdate()

    def person(self, name: str, rights: list[str], branch: str = TEST_BRANCH_NAME) -> User:
        return make_user(f'protected-{name}@example.com', role=make_role(f'protected_{name}', permission_codenames=rights), branch=branch,
                         employee_id=f'PD{name[:5].upper()}', full_name=f'{name.title()} Person')

    def send(self, user: User | None, tail: str, body: dict, employee: User | None = None):
        client = APIClient()
        if user is not None:
            client.force_authenticate(user=user)
        return client.post(f'/api/employees/{(employee or self.employee).employee_id}/{tail}', body, format='json')

    def put(self, user: User, body: dict):
        client = APIClient()
        client.force_authenticate(user=user)
        return client.put(reverse('employee-detail', args=[self.employee.employee_id]), body, format='json')

    def saved(self) -> User:
        return User.objects.get(pk=self.employee.pk)

    def audit(self, action: str) -> dict:
        return AuditLog.objects.get(action=action, object_id=str(self.employee.pk)).changes


class DirectEditTests(_Protected):
    def test_nobody_edits_a_protected_field_directly_not_even_a_superuser(self):
        wanted = {
            'employee_type': 'Consultant', 'branch': OTHER_BRANCH, 'work_location': 'Elsewhere', 'date_of_joining': '2023-01-01', 'employee_id': '33000009',
            'full_name': 'Another Name',
        }
        for user in (self.hr, self.admin):
            for field, value in wanted.items():
                with self.subTest(user=user.employee_id, field=field):
                    response = self.put(user, {field: value})
                    self.assertEqual(response.status_code, 409, response.data)
                    self.assertIn(field, response.data['data'])
        self.assertEqual(User.objects.filter(pk=self.employee.pk).values(*wanted).get(), {
            'employee_type': 'Contract', 'branch': TEST_BRANCH_NAME, 'work_location': f'{TEST_BRANCH_NAME} Road', 'full_name': 'Asha Devi Verma',
            'date_of_joining': datetime.date(2024, 5, 6), 'employee_id': '33000001'})

    def test_a_refused_field_leaves_the_rest_of_the_edit_unsaved(self):
        self.put(self.hr, {'work_mode': 'remote', 'employee_type': 'Consultant'})
        self.assertEqual(self.saved().work_mode, '')

    def test_the_same_values_sent_back_are_not_a_change(self):
        response = self.put(self.hr, {'employee_type': 'contract', 'branch': TEST_BRANCH_NAME, 'date_of_joining': '2024-05-06', 'work_mode': 'remote'})
        self.assertEqual(response.status_code, 200, response.data)

    def test_they_may_still_be_corrected_while_onboarding_is_open(self):
        User.objects.filter(pk=self.employee.pk).update(onboarding_status=User.ONBOARDING_PENDING)
        response = self.put(self.hr, {'employee_type': 'Consultant', 'date_of_joining': '2024-06-01', 'full_name': 'Asha Verma'})
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual((self.saved().employee_type, self.saved().full_name), ('Consultant', 'Asha Verma'))

    def test_the_django_admin_shows_them_read_only(self):
        read_only = site._registry[User].get_readonly_fields(None, self.employee)
        for field in ('email', 'full_name', 'employee_id', 'employee_type', 'branch', 'date_of_joining', 'designation'):
            self.assertIn(field, read_only)


class NameCorrectionTests(_Protected):
    BODY = {'first_name': 'Asha', 'middle_name': '', 'last_name': 'sharma', 'reason': 'Spelling as on the passport'}

    def test_an_authorised_person_corrects_the_name_with_a_reason(self):
        response = self.send(self.hr, 'name-correction/', self.BODY)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual((response.data['data']['full_name'], response.data['data']['last_name']), ('Asha Sharma', 'Sharma'))
        profile = EmployeeProfile.objects.get(user=self.employee)
        self.assertEqual((self.saved().full_name, profile.middle_name, profile.display_name), ('Asha Sharma', '', 'Ms. Asha Sharma'))
        self.assertEqual(self.audit('employee_name_corrected'), {
            'employee_id': '33000001', 'name': {'from': 'Asha Devi Verma', 'to': 'Asha Sharma'}, 'reason': 'Spelling as on the passport'})

    def test_a_display_name_somebody_chose_stays(self):
        EmployeeProfile.objects.filter(user=self.employee).update(display_name='Ash')
        self.send(self.hr, 'name-correction/', self.BODY)
        self.assertEqual(EmployeeProfile.objects.get(user=self.employee).display_name, 'Ash')

    def test_the_reason_is_required(self):
        for reason in ('', '   ', 'typo'):
            response = self.send(self.hr, 'name-correction/', {**self.BODY, 'reason': reason})
            self.assertEqual(response.status_code, 400)
            self.assertIn('reason', response.data['data'])
        self.assertEqual(self.saved().full_name, 'Asha Devi Verma')

    def test_a_name_must_be_a_name(self):
        for field, value in (('first_name', ''), ('last_name', '<b>x</b>'), ('first_name', 'A5ha'), ('last_name', 'x' * 101)):
            response = self.send(self.hr, 'name-correction/', {**self.BODY, field: value})
            self.assertEqual(response.status_code, 400, value)
            self.assertIn(field, response.data['data'])
        self.assertEqual(self.send(self.hr, 'name-correction/', {**self.BODY, 'first_name': 'ఆశా', 'last_name': "D'Souza-Rao"}).status_code, 200)

    def test_nothing_changed_is_said(self):
        body = {'first_name': 'Asha', 'middle_name': 'Devi', 'last_name': 'Verma', 'reason': 'Checking the name'}
        self.assertEqual(self.send(self.hr, 'name-correction/', body).status_code, 400)

    def test_who_may_correct_a_name(self):
        outsider = self.person('other', HR_RIGHTS, branch=OTHER_BRANCH)
        for user, expected in ((None, 401), (self.employee, 403), (self.editor, 403), (outsider, 404), (self.admin, 200)):
            with self.subTest(user=user and user.employee_id):
                self.assertEqual(self.send(user, 'name-correction/', self.BODY).status_code, expected)

    def test_nobody_corrects_their_own_name(self):
        self.assertEqual(self.send(self.hr, 'name-correction/', self.BODY, employee=self.hr).status_code, 403)


class EmploymentChangeTests(_Protected):
    def body(self, **changes) -> dict:
        return {'change': 'employment_type', 'employee_type': 'Consultant', 'reason': 'contract_change', 'effective_date': self.today.isoformat(), **changes}

    def move(self, **changes) -> dict:
        return {'change': 'org_assignment', 'branch': OTHER_BRANCH, 'reason': 'location_transfer', 'effective_date': self.today.isoformat(), **changes}

    def history(self) -> list[dict]:
        client = APIClient()
        client.force_authenticate(user=self.hr)
        return client.get(f'/api/employees/{self.employee.employee_id}/action-history/').data['data']

    def test_the_type_changes_with_a_reason_and_a_date_and_is_in_the_history(self):
        response = self.send(self.hr, 'employment-changes/', self.body())
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual((self.saved().employee_type, self.saved().employee_id), ('Consultant', '33000001'))
        change = self.audit('employment_change_applied')
        self.assertEqual((change['employee_type'], change['reason']), ({'from': 'Contract', 'to': 'Consultant'}, 'contract_change'))
        self.assertEqual(self.history()[-1]['reason_display'], 'Contract → Consultant (New or changed contract)')

    def test_a_later_date_waits_for_that_day(self):
        later = self.today + datetime.timedelta(days=10)
        response = self.send(self.hr, 'employment-changes/', self.body(effective_date=later.isoformat()))
        self.assertFalse(response.data['data']['is_applied'])
        self.assertEqual(self.saved().employee_type, 'Contract')
        waiting = self.history()[-1]
        self.assertEqual((waiting['status_display'], waiting['is_current'], waiting['can_cancel']), ('Scheduled', False, True))
        apply_scheduled_employment_actions()
        self.assertEqual(self.saved().employee_type, 'Contract')
        EmploymentAction.objects.update(effective_date=self.today)
        apply_scheduled_employment_actions()
        self.assertEqual(self.saved().employee_type, 'Consultant')

    def test_only_one_change_waits_and_it_can_be_cancelled(self):
        later = (self.today + datetime.timedelta(days=10)).isoformat()
        self.send(self.hr, 'employment-changes/', self.body(effective_date=later))
        self.assertEqual(self.send(self.hr, 'employment-changes/', self.body(employee_type='Freelancer')).status_code, 409)
        change_id = self.history()[-1]['scheduled_change_id']
        self.assertEqual(self.send(self.editor, f'employment-changes/{change_id}/cancel/', {}).status_code, 403)
        self.assertEqual(self.send(self.hr, f'employment-changes/{change_id}/cancel/', {}).status_code, 200)
        self.assertEqual(self.send(self.hr, f'employment-changes/{change_id}/cancel/', {}).status_code, 409)
        self.assertEqual(EmploymentAction.objects.get(pk=change_id).status, EmploymentAction.STATUS_CANCELLED)

    def test_a_change_cancelled_while_the_job_runs_does_not_take_effect(self):
        from apps.accounts.services_actions import apply_employment_action
        self.send(self.hr, 'employment-changes/', self.body(effective_date=(self.today + datetime.timedelta(days=1)).isoformat()))
        before = User.objects.get(pk=self.employee.pk).employee_type
        read_by_the_job = EmploymentAction.objects.get(pk=self.history()[-1]['scheduled_change_id'])
        EmploymentAction.objects.filter(pk=read_by_the_job.pk).update(status=EmploymentAction.STATUS_CANCELLED)
        self.assertEqual(apply_employment_action(read_by_the_job).status, EmploymentAction.STATUS_CANCELLED)
        self.assertEqual(User.objects.get(pk=self.employee.pk).employee_type, before)

    def test_a_waiting_change_that_no_longer_fits_is_closed(self):
        self.send(self.hr, 'employment-changes/', self.body(effective_date=(self.today + datetime.timedelta(days=1)).isoformat()))
        User.objects.filter(pk=self.employee.pk).update(employee_type='Temporary')
        EmploymentAction.objects.update(effective_date=self.today)
        apply_scheduled_employment_actions()
        self.assertEqual(self.saved().employee_type, 'Temporary')
        self.assertIn('changed after', self.audit('employment_change_not_applied')['problem'])

    def test_what_is_not_accepted(self):
        far = self.today + datetime.timedelta(days=400)
        old = self.today - datetime.timedelta(days=100)
        for changes, field in (
            ({'employee_type': 'Astronaut'}, 'employee_type'), ({'employee_type': 'Contract'}, 'employee_type'), ({'employee_type': 'Permanent'}, 'employee_type'),
            ({'reason': ''}, 'reason'), ({'reason': 'other'}, 'reason_note'), ({'effective_date': ''}, 'effective_date'),
            ({'effective_date': far.isoformat()}, 'effective_date'), ({'effective_date': old.isoformat()}, 'effective_date'), ({'change': 'salary'}, 'change'),
        ):
            with self.subTest(**changes):
                response = self.send(self.hr, 'employment-changes/', self.body(**changes))
                self.assertEqual(response.status_code, 400, response.data)
                self.assertIn(field, response.data['data'])
        self.assertEqual(self.saved().employee_type, 'Contract')

    def test_permanent_is_a_correction_only_for_somebody_with_a_permanent_id(self):
        self.assertIn('Confirmation', self.send(self.hr, 'employment-changes/', self.body(employee_type='Permanent')).data['message'])
        User.objects.filter(pk=self.employee.pk).update(employee_id='7700001')
        self.employee.refresh_from_db()
        self.assertEqual(self.send(self.hr, 'employment-changes/', self.body(employee_type='Permanent', reason='correction')).status_code, 201)

    def test_an_open_internship_is_closed_first(self):
        User.objects.filter(pk=self.employee.pk).update(employee_type='Intern', internship_period_months=6)
        self.assertIn('internship', self.send(self.hr, 'employment-changes/', self.body()).data['message'])

    def test_a_new_company_code_moves_the_link_and_the_work_location(self):
        response = self.send(self.hr, 'employment-changes/', self.move())
        self.assertEqual(response.status_code, 201, response.data)
        saved = self.saved()
        self.assertEqual((saved.branch, saved.branch_fk.branch_name, saved.work_location), (OTHER_BRANCH, OTHER_BRANCH, f'{OTHER_BRANCH} Road'))
        self.assertEqual(self.audit('employment_change_applied')['work_location']['to'], f'{OTHER_BRANCH} Road')
        self.assertEqual(self.send(self.admin, 'employment-changes/', self.move(branch='No such place')).status_code, 400)

    def test_who_may_change_it(self):
        outsider = self.person('other', HR_RIGHTS, branch=OTHER_BRANCH)
        for user, expected in ((None, 401), (self.employee, 403), (self.editor, 403), (outsider, 404), (self.admin, 201)):
            with self.subTest(user=user and user.employee_id):
                self.assertEqual(self.send(user, 'employment-changes/', self.body()).status_code, expected)
        self.assertEqual(self.send(self.editor, 'employment-changes/', self.move()).status_code, 201)   # an org assignment needs employees.edit

    def test_nobody_changes_their_own_employment(self):
        self.assertEqual(self.send(self.hr, 'employment-changes/', self.body(), employee=self.hr).status_code, 403)
        self.assertEqual(self.send(self.admin, 'employment-changes/', self.body(), employee=self.admin).status_code, 403)

    def test_somebody_who_has_left_is_not_changed(self):
        User.objects.filter(pk=self.employee.pk).update(is_active=False)
        self.assertEqual(self.send(self.hr, 'employment-changes/', self.body()).status_code, 409)
