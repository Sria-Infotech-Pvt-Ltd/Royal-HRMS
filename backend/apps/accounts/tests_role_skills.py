"""Skills usual in a role: recognising the role, comparing the employee with it, and the names a skill box offers."""
from __future__ import annotations

import datetime

from django.core.cache import cache
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import EmployeeSkill, OrgUnit, Placement, Position, SkillMaster
from apps.accounts.role_skill_catalogue import RELATED_SKILLS, ROLE_FAMILIES, SKILL_ALIASES
from apps.accounts.services_role_skills import related_skills, role_family, role_skills, skill_key


class RoleMatchingTests(SimpleTestCase):
    def test_the_job_title_decides_then_the_org_unit(self):
        cases = {
            ('Senior SAP Basis Specialist',): 'SAP Basis Administration', ('AI & ML Associate',): 'Python', ('Web Associate',): 'HTML',
            ('Branch HR',): 'HR Operations', ('Talent Acquisition Associate',): 'Recruitment', ('Product QA Associate II',): 'Manual Testing',
            ('Associate', '', 'Finance & Accounts'): 'Accounting', ('Consultant', '', 'SAP'): 'SAP S/4HANA', ('Consultant', '', ''): 'Requirements Gathering',
            ('Sales Associate', '', 'SAP'): 'Client Communication', ('Chief Financial Officer',): 'Leadership', ('Associate',): 'Communication',
        }
        for texts, first in cases.items():
            self.assertEqual(role_family(*texts).usual[0].split('|')[0], first, texts)

    def test_leading_a_team_adds_leadership_and_seniority_mentoring(self):
        lead = role_skills('Lead — Cloud & DevOps')
        self.assertIn(('Leadership', ['Team Management']), [(row['skill_name'], row['alternatives']) for row in lead if row['importance'] == 'required'])
        plain, senior = role_skills('Mobile Associate'), role_skills('Senior Mobile Associate')
        self.assertEqual({row['skill_name'] for row in senior} - {row['skill_name'] for row in plain}, {'Mentoring'})

    def test_different_spellings_are_one_skill_but_not_different_skills(self):
        for left, right in (('ReactJS', 'react'), ('React.js', 'React'), ('MS Excel', 'Microsoft Excel'), ('Node JS', 'node.js'), ('postgres', 'PostgreSQL')):
            self.assertEqual(skill_key(left), skill_key(right), left)
        self.assertEqual(len({skill_key(name) for name in ('C', 'C++', 'C#', 'React', 'React Native', 'Java', 'JavaScript')}), 7)
        self.assertNotEqual(skill_key('हिन्दी'), skill_key('हिन्दू'))
        self.assertTrue(skill_key('***'))

    def test_the_catalogue_names_every_skill_once_per_role(self):
        for family in ROLE_FAMILIES:
            keys = [skill_key(name) for names in (*family.usual, *family.helpful) for name in names.split('|')]
            self.assertEqual(len(keys), len(set(keys)), family.words)
        for name, related in RELATED_SKILLS.items():
            self.assertNotIn(skill_key(name), {skill_key(other) for other in related}, name)
        for alias, name in SKILL_ALIASES.items():
            self.assertEqual(skill_key(alias), skill_key(name), alias)

    def test_related_skills_take_turns_and_leave_out_what_is_held(self):
        found = related_skills(['Python', 'ReactJS', 'Django', 'Pottery'])
        self.assertEqual(found[:3], [('FastAPI', 'Python'), ('TypeScript', 'ReactJS'), ('Django REST Framework', 'Django')])
        self.assertEqual(related_skills(['Pottery']), [])


class RoleSkillApiTests(TestCase):
    def setUp(self):
        cache.clear()
        self.hr = self._person('rs-hr@example.com', 'RS001', ['employees.view', 'employees.edit'])
        self.other_hr = self._person('rs-hr2@example.com', 'RS002', ['employees.view', 'employees.edit'], branch='South Branch')
        self.colleague = self._person('rs-colleague@example.com', 'RS003', [])
        self.employee = make_user('rs-emp@example.com', employee_id='RS010', branch='North Branch')
        position = Position.objects.create(org_unit=OrgUnit.objects.create(name='RS Automation'), title='Automation Associate')
        Placement.objects.create(position=position, employee=self.employee, effective_from=datetime.date(2024, 1, 1))
        self.url = reverse('employee-skills', args=[self.employee.pk])

    def _person(self, email, code, keys, branch='North Branch'):
        return make_user(email, employee_id=code, branch=branch, role=make_role(f'role_{code}', permission_codenames=keys))

    def _api(self, user) -> APIClient:
        client = APIClient()
        client.force_authenticate(user=user)
        return client

    def _offer(self, user, **params) -> list[str]:
        response = self._api(user).get('/api/skills/suggestions/', params)
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()['data']['results']

    def test_the_record_shows_gaps_and_what_to_learn_next_for_the_job_title(self):
        for name, is_primary in (('Python', True), ('git', False)):
            EmployeeSkill.objects.create(employee=self.employee, skill_text=name, is_primary=is_primary)
        role = self._api(self.hr).get(self.url).json()['data']['role']
        self.assertEqual((role['source'], role['position'], role['met_count'], role['required_count']), ('job_title', 'Automation Associate', 2, 5))
        self.assertEqual([(row['skill_name'], row['alternatives']) for row in role['gaps']],
                         [('Selenium', ['Playwright', 'Cypress']), ('Test Automation', []), ('API Testing', [])])
        self.assertEqual(role['strengthen'], [], 'Being a secondary skill is fine while nobody has written that it is required.')
        self.assertIn(('Django', 'Python'), [(row['skill_name'], row['builds_on']) for row in role['next_steps']])
        self.assertEqual(len(role['next_steps']), 6)

    def test_who_may_see_and_change_them(self):
        self.assertIn(APIClient().get(self.url).status_code, (401, 403))
        self.assertEqual(self._api(self.colleague).get(self.url).status_code, 403)
        self.assertEqual(self._api(self.other_hr).get(self.url).status_code, 404)
        self.assertTrue(self._api(self.hr).get(self.url).json()['data']['can_edit'])
        body = {'primary_skills': ['Selenium'], 'secondary_skills': []}
        for user, status in ((self.colleague, 403), (self.other_hr, 404), (self.hr, 200)):
            self.assertEqual(self._api(user).put(self.url, body, format='json').status_code, status)

    def test_the_box_offers_the_roles_skills_before_anything_is_typed(self):
        offered = self._offer(self.hr, role='Automation Associate', having=['playwright', 'Python'])
        self.assertEqual(offered[:3], ['Selenium', 'Cypress', 'Java'])
        self.assertIn('Django', offered)
        self.assertNotIn('Python', offered)
        self.assertIn('Communication', self._offer(self.colleague))   # no role known: general skills
        self.assertIn(APIClient().get('/api/skills/suggestions/').status_code, (401, 403))

    def test_the_company_spelling_wins_and_other_peoples_words_stay_private(self):
        SkillMaster.objects.create(code='SEL', name='selenium')
        EmployeeSkill.objects.create(employee=self.employee, skill_text='Selenium with Kotlin', is_primary=False)
        self.assertEqual(self._offer(self.hr, q='sel', role='Automation Associate'), ['selenium', 'Selenium with Kotlin'])
        self.assertEqual(self._offer(self.colleague, q='sel', role='Automation Associate'), ['selenium'])

    def test_long_or_odd_input_is_harmless(self):
        for params in ({'q': 'x' * 5000}, {'role': "'; DROP TABLE x; --" * 100}, {'having': ['y' * 3000] * 80}, {'q': '%_\\'}):
            self._offer(self.colleague, **params)
