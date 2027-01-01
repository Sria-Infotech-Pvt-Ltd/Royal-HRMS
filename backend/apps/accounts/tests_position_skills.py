"""The skills a position needs, who may set them, and the gaps they show for the person in that position."""
from __future__ import annotations

import datetime
from unittest import mock

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import AuditLog, EmployeeSkill, OrgUnit, Placement, Position, PositionSkill

NEEDED = [
    {'skill_name': 'Tally', 'importance': 'required', 'responsibility': 'monthly payroll'},
    {'skill_name': 'Excel', 'importance': 'required', 'responsibility': ''},
    {'skill_name': 'Python', 'importance': 'required', 'responsibility': ''},
    {'skill_name': 'Power BI', 'importance': 'helpful', 'responsibility': ''},
]


class PositionSkillTests(TestCase):
    def setUp(self):
        cache.clear()
        self.admin = self._person('ps-admin@example.com', 'PS001', ['org_chart.view', 'org_structure.edit'])
        self.viewer = self._person('ps-viewer@example.com', 'PS002', ['org_chart.view'])
        self.hr = self._person('ps-hr@example.com', 'PS003', ['employees.view', 'employees.edit'])
        self.other_hr = self._person('ps-hr2@example.com', 'PS004', ['employees.view'], branch='South Branch')
        self.employee = make_user('ps-emp@example.com', employee_id='PS010', branch='North Branch')
        self.position = Position.objects.create(org_unit=OrgUnit.objects.create(name='PS Payroll'), title='Payroll Executive')
        Placement.objects.create(position=self.position, employee=self.employee, effective_from=datetime.date(2024, 1, 1))
        self.url = reverse('position-skills', args=[self.position.pk])

    def _person(self, email, code, keys, branch='North Branch'):
        return make_user(email, employee_id=code, branch=branch, role=make_role(f'role_{code}', permission_codenames=keys))

    def _api(self, user) -> APIClient:
        client = APIClient()
        client.force_authenticate(user=user)
        return client

    def _save(self, skills, user=None):
        return self._api(user or self.admin).put(self.url, {'skills': skills}, format='json')

    def _role(self, user) -> dict:
        response = self._api(user).get(reverse('employee-skills', args=[self.employee.pk]))
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()['data']['role']

    def test_the_list_is_kept_in_order_and_recorded_once(self):
        self.assertEqual(self._save(NEEDED).status_code, 200)
        self.assertEqual(self._api(self.viewer).get(self.url).json()['data']['skills'], NEEDED)
        self._save(NEEDED)   # nothing changed
        entry = AuditLog.objects.get(action='position_skills_updated')
        self.assertEqual((entry.user, entry.changes['after']), (self.admin, ['Tally', 'Excel', 'Python', 'Power BI']))
        self.assertEqual(self._save([]).status_code, 200)
        self.assertFalse(PositionSkill.objects.exists())

    def test_wrong_lists_are_refused(self):
        row = NEEDED[0]
        cases = {
            'listed twice': [row, {**row, 'skill_name': '  tally '}], 'no name': [{**row, 'skill_name': ' '}],
            'unknown importance': [{**row, 'importance': 'vital'}], 'too many': [{**row, 'skill_name': f'Skill {n}'} for n in range(31)],
        }
        for label, skills in cases.items():
            self.assertEqual(self._save(skills).status_code, 400, label)
        self.assertFalse(PositionSkill.objects.exists())

    def test_no_login_and_wrong_role(self):
        self.assertIn(APIClient().get(self.url).status_code, (401, 403))
        self.assertEqual(self._save(NEEDED, self.viewer).status_code, 403)
        self.assertEqual(self._api(self.employee).get(self.url).status_code, 403)

    def test_the_employee_record_shows_what_is_missing_what_to_strengthen_and_what_is_next(self):
        self._save(NEEDED)
        EmployeeSkill.objects.create(employee=self.employee, skill_text='python', is_primary=True)
        EmployeeSkill.objects.create(employee=self.employee, skill_text='EXCEL', is_primary=False)
        role = self._role(self.hr)
        self.assertEqual((role['position'], role['required_count'], role['met_count']), ('Payroll Executive', 3, 2))
        self.assertEqual([(row['skill_name'], row['responsibility']) for row in role['gaps']], [('Tally', 'monthly payroll')])
        self.assertEqual((role['source'], [row['skill_name'] for row in role['strengthen']]), ('position', ['Excel']))
        self.assertEqual((role['next_steps'][0]['skill_name'], role['next_steps'][1]['builds_on']), ('Power BI', 'python'))
        self.assertEqual(self._role(self.employee), role)   # the employee sees their own
        self.assertEqual(self._api(self.other_hr).get(reverse('employee-skills', args=[self.employee.pk])).status_code, 404)

    def test_somebody_without_a_position_or_a_job_title_has_no_gaps(self):
        self._save(NEEDED)
        Placement.objects.filter(employee=self.employee).delete()
        role = self._role(self.hr)
        self.assertEqual((role['source'], role['position'], role['required_count'], role['gaps']), ('', '', 0, []))

    def test_without_the_table_the_record_still_opens_and_saving_says_why_not(self):
        with mock.patch('apps.accounts.services_position_skills.has_table', return_value=False):
            role = self._role(self.hr)
            self.assertEqual((role['is_ready'], role['source']), (False, 'job_title'))   # compared with what is usual for the title
            self.assertIn('Payroll Processing', [row['skill_name'] for row in role['gaps']])
            refused = self._save(NEEDED)
            self.assertEqual(refused.status_code, 409)
            self.assertIn('database update', refused.json()['message'])
