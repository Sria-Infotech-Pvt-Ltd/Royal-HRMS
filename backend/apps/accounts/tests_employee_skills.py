"""Primary and secondary skills on the employee record (services_employee_skills, views_employee_skills).

Covers: HR adds, edits and removes both lists; trimming, empty, length, case-insensitive duplicates within and across the
lists; who may read and write; the audit entry; the record and its detail payload; existing employees with no skills; the
Hire workflow saving them; employees managing their own skills without approval.
"""
from __future__ import annotations

from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import AuditLog, EmployeeSkill, HireAction, SkillMaster
from apps.accounts.services_hire_draft_fields import validate_draft_fields
from apps.accounts.tests_hire_wizard import HireWizardTestCase

BRANCH = 'Skills Branch'


def _api(user) -> APIClient:
    client = APIClient()
    client.force_authenticate(user=user)
    return client


class SkillsBase(TestCase):
    def setUp(self):
        cache.clear()
        self.hr = make_user('sk_hr@test.com', role=make_role('sk_hr', permission_codenames=['employees.view', 'employees.edit']),
                            employee_id='SK-HR', branch=BRANCH)
        self.viewer = make_user('sk_view@test.com', role=make_role('sk_view', permission_codenames=['employees.view']),
                                employee_id='SK-V', branch=BRANCH)
        self.employee = make_user('sk_emp@test.com', role=make_role('sk_plain'), employee_id='SK-E1', branch=BRANCH)
        self.url = f'/api/employees/{self.employee.pk}/skills/'

    def _put(self, primary, secondary, user=None):
        return _api(user or self.hr).put(self.url, {'primary_skills': primary, 'secondary_skills': secondary}, format='json')


class SaveAndReadTests(SkillsBase):
    def test_hr_adds_several_of_each_and_reads_them_back(self):
        response = self._put(['Python', 'Django', 'SAP ABAP'], ['SQL', 'Git'])
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.data['data'], {'primary_skills': ['Python', 'Django', 'SAP ABAP'], 'secondary_skills': ['SQL', 'Git']})
        read = _api(self.hr).get(self.url).data['data']
        self.assertEqual((read['primary_skills'], read['secondary_skills']), (['Python', 'Django', 'SAP ABAP'], ['SQL', 'Git']))
        self.assertTrue(read['can_edit'])

    def test_edit_moves_and_removes_keeping_the_moved_row(self):
        self._put(['Python', 'Flutter'], ['Leadership'])
        moved_id = EmployeeSkill.objects.get(employee=self.employee, skill_text='Leadership').pk
        response = self._put(['Python', 'Leadership'], [])
        self.assertEqual(response.data['data'], {'primary_skills': ['Python', 'Leadership'], 'secondary_skills': []})
        self.assertFalse(EmployeeSkill.objects.filter(employee=self.employee, skill_text='Flutter').exists())
        row = EmployeeSkill.objects.get(employee=self.employee, skill_text='Leadership')
        self.assertEqual(row.pk, moved_id, 'Moving a skill between the lists keeps its row (and any certificate on it).')
        self.assertTrue(row.is_primary)

    def test_clearing_both_lists_removes_every_skill(self):
        self._put(['Python'], ['SQL'])
        self.assertEqual(self._put([], []).data['data'], {'primary_skills': [], 'secondary_skills': []})
        self.assertFalse(EmployeeSkill.objects.filter(employee=self.employee).exists())

    def test_whitespace_is_trimmed_and_the_skill_master_is_linked(self):
        master = SkillMaster.objects.create(code='FIN-ACC', name='Financial Accounting')
        response = self._put(['  financial   accounting  '], [' Microsoft  Excel '])
        self.assertEqual(response.data['data']['secondary_skills'], ['Microsoft Excel'])
        row = EmployeeSkill.objects.get(employee=self.employee, is_primary=True)
        self.assertEqual(row.skill_id, master.pk)
        self.assertEqual(response.data['data']['primary_skills'], ['Financial Accounting'])

    def test_change_is_audited_with_before_and_after(self):
        self._put(['Python'], [])
        self._put(['Python', 'Java'], ['SQL'])
        entry = AuditLog.objects.filter(action='employee_skills_updated', object_id=str(self.employee.pk)).latest('created_at')
        self.assertEqual(entry.module, 'employees')
        self.assertEqual(entry.changes['primary_skills'], {'from': ['Python'], 'to': ['Python', 'Java']})
        self.assertEqual(entry.changes['secondary_skills'], {'from': [], 'to': ['SQL']})

    def test_saving_the_same_lists_writes_no_audit_entry(self):
        self._put(['Python'], ['SQL'])
        self._put(['Python'], ['SQL'])
        self.assertEqual(AuditLog.objects.filter(action='employee_skills_updated').count(), 1)

    def test_employee_detail_carries_the_lists_and_an_employee_without_skills_gets_empty_ones(self):
        detail = _api(self.hr).get(f'/api/employees/{self.employee.employee_id}/').data['data']
        self.assertEqual((detail['primary_skills'], detail['secondary_skills']), ([], []))
        self._put(['Python'], ['Git'])
        detail = _api(self.hr).get(f'/api/employees/{self.employee.employee_id}/').data['data']
        self.assertEqual((detail['primary_skills'], detail['secondary_skills']), (['Python'], ['Git']))


class ValidationTests(SkillsBase):
    def _error(self, primary, secondary) -> str:
        response = self._put(primary, secondary)
        self.assertEqual(response.status_code, 400, response.content)
        return response.data['message']

    def test_duplicates_ignoring_case_are_refused(self):
        self.assertIn('listed twice', self._error(['Python', 'python'], []))
        self.assertIn('both a primary and a secondary', self._error(['Python'], ['PYTHON']))

    def test_empty_too_long_and_wrong_types_are_refused(self):
        self.assertIn('cannot be empty', self._error(['   '], []))
        self.assertIn('under 150 characters', self._error(['x' * 151], []))
        self._error('Python', [])
        self._error([42], [])

    def test_nothing_is_saved_when_a_list_is_invalid(self):
        self._put(['Python'], [])
        self._error(['Python', 'Java'], ['java'])
        self.assertEqual(list(EmployeeSkill.objects.filter(employee=self.employee).values_list('skill_text', flat=True)), ['Python'])

    def test_total_is_capped(self):
        self.assertIn('up to 50', self._error([f'Skill {n}' for n in range(30)], [f'Other {n}' for n in range(21)]))


class PermissionTests(SkillsBase):
    def test_viewers_and_colleagues_cannot_write(self):
        colleague = make_user('sk_peer@test.com', role=make_role('sk_peer'), employee_id='SK-P', branch=BRANCH)
        self.assertEqual(self._put(['Python'], [], user=self.viewer).status_code, 403)
        self.assertEqual(self._put(['Python'], [], user=colleague).status_code, 403)
        self.assertFalse(EmployeeSkill.objects.filter(employee=self.employee).exists())

    def test_the_employee_saves_their_own_lists_without_approval_and_it_is_audited(self):
        response = self._put(['Python'], ['SQL'], user=self.employee)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.data['data'], {'primary_skills': ['Python'], 'secondary_skills': ['SQL']})
        entry = AuditLog.objects.get(action='employee_skills_updated', object_id=str(self.employee.pk))
        self.assertEqual(entry.user_id, self.employee.pk)

    def test_the_employee_reads_their_own_but_not_others(self):
        self._put(['Python'], [])
        own = _api(self.employee).get(self.url)
        self.assertEqual(own.status_code, 200)
        self.assertTrue(own.data['data']['can_edit'])
        self.assertEqual(_api(self.employee).get(f'/api/employees/{self.hr.pk}/skills/').status_code, 403)

    def test_outside_the_branch_scope_is_not_found(self):
        far = make_user('sk_far@test.com', role=make_role('sk_plain2'), employee_id='SK-F', branch='Elsewhere')
        self.assertEqual(_api(self.hr).put(f'/api/employees/{far.pk}/skills/', {'primary_skills': ['Python']}, format='json').status_code, 404)

    def test_names_in_use_are_suggested_only_to_people_who_manage_records(self):
        SkillMaster.objects.create(code='PYT', name='PyTorch')
        self._put(['Python', 'PySpark'], [])
        response = _api(self.hr).get('/api/skills/suggestions/', {'q': 'py'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.data['data']['results']), {'PyTorch', 'Python', 'PySpark'})
        own = _api(self.employee).get('/api/skills/suggestions/', {'q': 'py'})   # the skill master and the built-in list only
        self.assertEqual((own.status_code, own.data['data']['results']), (200, ['PyTorch', 'Python']))


class SelfServiceTests(SkillsBase):
    def test_an_employee_without_any_permission_adds_and_removes_their_own_and_it_is_audited(self):
        response = _api(self.employee).post('/api/employees/me/skills/', {'skill_name': 'Go'}, format='json')
        self.assertEqual(response.status_code, 201, response.content)
        self.assertFalse(response.data['data']['is_primary'])
        skill_id = response.data['data']['id']
        self.assertEqual(_api(self.employee).delete(f'/api/employees/me/skills/{skill_id}/').status_code, 200)
        actions = set(AuditLog.objects.filter(object_id=str(self.employee.pk)).values_list('action', flat=True))
        self.assertLessEqual({'employee_skill_added', 'employee_skill_removed'}, actions)


class HireSkillsTests(HireWizardTestCase):
    def test_draft_validation_reports_the_field(self):
        accepted, rejected = validate_draft_fields({'primary_skills': ['Python'], 'secondary_skills': ['python']})
        self.assertIn('secondary_skills', rejected)
        self.assertNotIn('primary_skills', accepted)
        accepted, rejected = validate_draft_fields({'primary_skills': ['  Python '], 'secondary_skills': ['SQL']})
        self.assertEqual((accepted['primary_skills'], rejected), (['Python'], {}))

    def test_completing_a_hire_saves_the_skills(self):
        action = self._create_draft()
        self._set_employment_type(action, 'Permanent')
        draft = self._valid_full_draft()
        draft.update({'primary_skills': ['Python', 'Django'], 'secondary_skills': ['Communication']})
        self.assertEqual(self._patch(action, draft).status_code, 200)
        self._upload_all_required_docs(action)
        response = self._complete(action)
        self.assertEqual(response.status_code, 201, response.data)
        employee = HireAction.objects.get(pk=action.pk).created_employee
        self.assertEqual(
            sorted(EmployeeSkill.objects.filter(employee=employee, is_primary=True).values_list('skill_text', flat=True)),
            ['Django', 'Python'],
        )
        self.assertTrue(EmployeeSkill.objects.filter(employee=employee, is_primary=False, skill_text='Communication').exists())


class EditAndSaveWithRealSessionTests(SkillsBase):
    """Edit full record → Save with a real sign-in (cookies through CookieJWTAuthentication, not force_authenticate): saving
    the record and its skills keeps the administrator signed in, and their next request still works."""

    def test_saving_a_record_and_its_skills_never_signs_the_editor_out(self):
        from django.urls import reverse

        hr = make_user('sk_session@test.com', role=make_role('sk_session_hr', permission_codenames=['employees.view', 'employees.edit']),
                       password='SessionPass123!', employee_id='SK-SESS', branch=BRANCH, must_change_password=False)
        client = APIClient()
        login = client.post(reverse('login'), {'email': hr.email, 'password': 'SessionPass123!'}, format='json')
        self.assertEqual(login.status_code, 200, login.content)
        client.cookies['aira_access_token'] = login.cookies['aira_access_token'].value
        client.cookies['aira_refresh_token'] = login.cookies['aira_refresh_token'].value

        detail_url = f'/api/employees/{self.employee.employee_id}/'
        self.assertEqual(client.get(detail_url).status_code, 200)
        saved = client.put(detail_url, {'core_skills': 'Excel'}, format='json')
        self.assertEqual(saved.status_code, 200, saved.content)
        skills = client.put(self.url, {'primary_skills': ['Python'], 'secondary_skills': ['SQL']}, format='json')
        self.assertEqual(skills.status_code, 200, skills.content)
        self.assertEqual(client.get(detail_url).status_code, 200, 'The editor is still signed in after saving.')
        self.assertEqual(client.post(reverse('token-refresh')).status_code, 200, 'And their session still refreshes.')
