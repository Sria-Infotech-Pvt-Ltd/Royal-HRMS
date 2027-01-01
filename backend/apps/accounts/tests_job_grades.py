"""Grades A1 to D1: one job template each, a template fills the grade of a position and never names the person in it."""
from __future__ import annotations

from importlib import import_module

from django.apps import apps as django_apps
from rest_framework.test import APIClient

from apps.accounts.models import JobTemplate, Position, User
from apps.accounts.position_change_test_support import OTHER_BRANCH, PositionChangeTestCase
from apps.accounts.services_job_grades import GRADES

add_grade_templates = import_module('apps.accounts.migrations.0262_grade_job_templates').add_grade_templates
EDITOR_KEYS = ['org_chart.view', 'org_structure.create', 'org_structure.edit']
POSITIONS = '/api/org-structure/positions/'
TEMPLATES = '/api/org-structure/job-templates/'
DESIGNATIONS = '/api/org-structure/designations/'


class GradeTestCase(PositionChangeTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        JobTemplate.objects.all().delete()
        cls.retired = JobTemplate.objects.create(name='SAP Architect', band='L5')
        add_grade_templates(django_apps, None)
        cls.retired.refresh_from_db()
        cls.templates = {template.band: template for template in JobTemplate.objects.filter(is_active=True)}
        cls.root = User.objects.create_superuser('root@example.com', 'TestPass123!')
        cls.editor = cls.person('editor', keys=EDITOR_KEYS)

    def create(self, actor=None, **fields):
        body = {'org_unit': str(self.new_unit.pk), 'title': 'Analyst', 'job_template': None, 'grade': '', 'is_chief': False, **fields}
        return self.api(actor or self.editor).post(POSITIONS, body, format='json')

    def edit(self, seat: Position, actor=None, **fields):
        response = self.api(actor or self.editor).patch(f'{POSITIONS}{seat.pk}/', fields, format='json')
        seat.refresh_from_db()
        return response


class GradeTemplateMigrationTests(GradeTestCase):
    def test_there_is_one_template_per_grade_and_the_earlier_ones_are_only_switched_off(self):
        self.assertEqual(sorted(self.templates), list(GRADES))
        self.assertEqual((self.retired.name, self.retired.is_active), ('SAP Architect', False))

    def test_running_it_again_keeps_a_new_name_and_adds_nothing(self):
        JobTemplate.objects.filter(band='B1').update(name='Associate')
        add_grade_templates(django_apps, None)
        self.assertEqual(JobTemplate.objects.filter(is_active=True).count(), 8)
        self.assertEqual(JobTemplate.objects.get(band='B1').name, 'Associate')

    def test_positions_keep_their_template_and_grade(self):
        self.new_seat.job_template = self.retired
        self.new_seat.save()
        add_grade_templates(django_apps, None)
        self.new_seat.refresh_from_db()
        self.assertEqual((self.new_seat.job_template_id, self.new_seat.grade), (self.retired.pk, 'L3'))


class PositionGradeTests(GradeTestCase):
    def test_a_job_template_fills_the_grade_of_a_new_position(self):
        for sent in ('', 'D1'):
            response = self.create(job_template=str(self.templates['A2'].pk), grade=sent)
            self.assertEqual(response.status_code, 200, response.content)
            data = response.json()['data']
            self.assertEqual((data['grade'], data['title'], data['job_template_name']), ('A2', 'Analyst', 'Job Template A2'))

    def test_every_grade_can_be_chosen_without_a_template_and_no_other_one(self):
        for grade in (*GRADES, 'b2', ''):
            response = self.create(grade=grade)
            self.assertEqual((response.status_code, response.json()['data']['grade']), (200, grade.upper()))
        for grade in ('L4', 'A4', 'E1', 'EXEC'):
            self.assertEqual(self.create(grade=grade).status_code, 400, grade)

    def test_an_earlier_grade_stays_until_a_new_one_is_chosen(self):
        self.assertEqual(self.edit(self.new_seat, title='Lead Engineer', grade='L3').status_code, 200)
        self.assertEqual((self.new_seat.title, self.new_seat.grade), ('Lead Engineer', 'L3'))
        self.assertEqual(self.edit(self.new_seat, grade='L4').status_code, 400)
        self.assertEqual(self.edit(self.new_seat, grade='C1').status_code, 200)
        self.assertEqual(self.edit(self.new_seat, grade='L3').status_code, 400)
        self.assertEqual(self.new_seat.grade, 'C1')

    def test_with_a_template_the_grade_is_the_templates(self):
        self.assertEqual(self.edit(self.new_seat, job_template=str(self.templates['C1'].pk)).status_code, 200)
        self.assertEqual(self.new_seat.grade, 'C1')
        refused = self.edit(self.new_seat, grade='D1')
        self.assertEqual((refused.status_code, self.new_seat.grade), (400, 'C1'))
        self.assertEqual(self.edit(self.new_seat, job_template=None, grade='D1').status_code, 200)
        self.assertEqual((self.new_seat.job_template_id, self.new_seat.grade), (None, 'D1'))

    def test_a_switched_off_template_can_be_kept_but_not_chosen(self):
        self.assertEqual(self.create(job_template=str(self.retired.pk)).status_code, 400)
        self.new_seat.job_template = self.retired
        self.new_seat.save()
        response = self.edit(self.new_seat, job_template=str(self.retired.pk), title='Architect', grade='B2')
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual((self.new_seat.job_template_id, self.new_seat.grade), (self.retired.pk, 'B2'))


class DesignationIsSeparateTests(GradeTestCase):
    def test_a_new_template_or_grade_leaves_the_designation_and_its_history_alone(self):
        self.employee.designation = 'Principal Engineer'       # not the title of the seat, as after an earlier template
        self.employee.save()
        self.assertEqual(self.edit(self.old_seat, self.root, job_template=str(self.templates['B1'].pk)).status_code, 200)
        self.assertEqual(self.edit(self.old_seat, self.root, job_template=None, grade='B2').status_code, 200)
        self.employee.refresh_from_db()
        self.assertEqual((self.employee.designation, self.old_seat.grade), ('Principal Engineer', 'B2'))

    def test_the_title_names_the_person_with_or_without_a_template(self):
        self.edit(self.old_seat, self.root, job_template=str(self.templates['B1'].pk))
        self.assertEqual(self.edit(self.old_seat, self.root, title='Platform Developer').status_code, 200)
        self.employee.refresh_from_db()
        self.assertEqual(self.employee.designation, 'Platform Developer')

    def test_the_list_of_designations_has_titles_and_no_template_names(self):
        self.seat(self.new_unit, 'Closed Position', is_active=False)
        names = self.api(self.editor).get(DESIGNATIONS).json()['data']
        self.assertTrue({'Software Engineer', 'Senior Engineer'} <= set(names))
        self.assertFalse({'Closed Position', 'SAP Architect', 'Job Template A1'} & set(names))


class JobTemplateRuleTests(GradeTestCase):
    def test_a_template_can_be_renamed_but_keeps_its_grade(self):
        url = f"{TEMPLATES}{self.templates['A1'].pk}/"
        self.assertEqual(self.api(self.editor).patch(url, {'name': 'Trainee level'}, format='json').status_code, 200)
        self.assertEqual(self.api(self.editor).patch(url, {'band': 'A2'}, format='json').status_code, 400)
        self.assertEqual(self.api(self.editor).patch(url, {'name': 'Job Template A2'}, format='json').status_code, 400)
        template = JobTemplate.objects.get(pk=self.templates['A1'].pk)
        self.assertEqual((template.name, template.band), ('Trainee level', 'A1'))

    def test_a_new_template_needs_a_grade_of_the_structure(self):
        for body in ({'name': 'Other'}, {'name': 'Other', 'band': ''}, {'name': 'Other', 'band': 'L4'}):
            self.assertEqual(self.api(self.editor).post(TEMPLATES, body, format='json').status_code, 400, body)


class GradeAccessTests(GradeTestCase):
    def test_nobody_signed_in_is_refused(self):
        client = APIClient()
        for response in (client.get(DESIGNATIONS), client.get(TEMPLATES), client.post(POSITIONS, {}, format='json'),
                         client.patch(f"{TEMPLATES}{self.templates['A1'].pk}/", {'name': 'X'}, format='json')):
            self.assertEqual(response.status_code, 401)

    def test_somebody_without_the_permission_is_refused(self):
        for person in (self.employee, self.manager, self.foreign_hr):
            api = self.api(person)
            self.assertEqual(api.get(DESIGNATIONS).status_code, 403)
            self.assertEqual(api.patch(f"{TEMPLATES}{self.templates['A1'].pk}/", {'name': 'X'}, format='json').status_code, 403)
            self.assertEqual(self.create(person, grade='A1').status_code, 403)

    def test_the_template_of_a_filled_position_stays_with_a_superuser(self):
        for name, branch in (('near', self.employee.branch), ('far', OTHER_BRANCH)):
            editor = self.person(name, keys=EDITOR_KEYS, branch=branch)
            self.assertEqual(self.edit(self.old_seat, editor, job_template=str(self.templates['A1'].pk)).status_code, 409)
        self.assertIsNone(self.old_seat.job_template_id)
