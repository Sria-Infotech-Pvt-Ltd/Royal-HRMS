"""A superuser corrects the title and the job template of a position somebody holds; everybody else still goes through Change Position."""
from __future__ import annotations

from datetime import timedelta

from rest_framework.test import APIClient

from apps.accounts.models import AuditLog, JobTemplate, Placement, Position, User
from apps.accounts.position_change_test_support import OTHER_BRANCH, PositionChangeTestCase
from apps.accounts.services_placement import assign_position


class SeatCorrectionTestCase(PositionChangeTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.root = User.objects.create_superuser('root@example.com', 'TestPass123!')
        cls.job = JobTemplate.objects.create(name='Fifth level', band='B1')

    def edit(self, actor: User, seat: Position, **fields):
        return self.api(actor).patch(f'/api/org-structure/positions/{seat.pk}/', fields, format='json')

    def own_history(self, person: User) -> list[AuditLog]:
        return list(AuditLog.objects.filter(module='employees', action='employee_updated', object_id=str(person.pk)))


class SuperuserSeatCorrectionTests(SeatCorrectionTestCase):
    def test_the_title_changes_the_designation_follows_and_both_histories_say_so(self):
        response = self.edit(self.root, self.old_seat, title='Software Developer')
        self.assertEqual(response.status_code, 200, response.content)
        self.old_seat.refresh_from_db()
        self.employee.refresh_from_db()
        self.assertEqual((self.old_seat.title, self.employee.designation), ('Software Developer', 'Software Developer'))
        self.assertEqual(self.current_seat_id(), self.old_seat.pk)

        seat_entry = AuditLog.objects.filter(module='org_structure', object_id=str(self.old_seat.pk)).latest('created_at')
        self.assertEqual((seat_entry.user, seat_entry.changes['edits']), (self.root, {'title': {'from': 'Software Engineer', 'to': 'Software Developer'}}))
        [entry] = self.own_history(self.employee)
        self.assertEqual((entry.user, entry.branch), (self.root, self.employee.branch))
        self.assertEqual(entry.changes['designation'], {'from': 'Software Engineer', 'to': 'Software Developer'})

    def test_the_job_template_sets_the_grade_and_can_be_taken_away_again_without_touching_the_designation(self):
        for template in (str(self.job.pk), None):
            response = self.edit(self.root, self.old_seat, job_template=template)
            self.assertEqual(response.status_code, 200, response.content)
            self.employee.refresh_from_db()
            self.old_seat.refresh_from_db()
            self.assertEqual((self.employee.designation, self.old_seat.grade), ('Software Engineer', 'B1'))
        self.assertEqual(self.own_history(self.employee), [])

    def test_the_org_unit_stays_locked_even_together_with_the_title(self):
        response = self.edit(self.root, self.old_seat, title='Software Developer', org_unit=str(self.new_unit.pk))
        self.assertEqual(response.status_code, 409, response.content)
        self.old_seat.refresh_from_db()
        self.assertEqual((self.old_seat.title, self.old_seat.org_unit_id), ('Software Engineer', self.old_unit.pk))

    def test_a_blank_title_is_refused(self):
        self.assertEqual(self.edit(self.root, self.old_seat, title='   ').status_code, 400)

    def test_a_superuser_does_not_correct_their_own_position(self):
        own = self.seat(self.new_unit, 'Head of Platform')
        assign_position(self.root, own, effective_from=self.since)
        self.assertEqual(self.edit(self.root, own, title='Director').status_code, 409)
        own.refresh_from_db()
        self.assertEqual(own.title, 'Head of Platform')

    def test_a_position_promised_by_an_approved_change_stays_as_it_was_approved(self):
        change = self.submitted(effective_date=(self.today + timedelta(days=5)).isoformat())
        self.assertEqual(self.approve(change).status_code, 200)
        response = self.edit(self.root, self.new_seat, title='Director')
        self.assertEqual(response.status_code, 409, response.content)
        self.assertIn('reserved by an approved position change', response.json()['message'])

    def test_somebody_whose_first_day_is_still_ahead_gets_the_new_title_as_well(self):
        newcomer = self.person('newcomer')
        assign_position(newcomer, self.new_seat, effective_from=self.today + timedelta(days=10))
        self.assertEqual(self.edit(self.root, self.new_seat, title='Lead Engineer').status_code, 200)
        newcomer.refresh_from_db()
        self.assertEqual(newcomer.designation, 'Lead Engineer')

    def test_a_vacant_position_and_a_grade_leave_no_entry_with_a_person(self):
        self.assertEqual(self.edit(self.root, self.new_seat, title='Lead Engineer').status_code, 200)
        self.assertEqual(self.edit(self.root, self.old_seat, grade='B2').status_code, 200)
        self.assertFalse(AuditLog.objects.filter(module='employees', action='employee_updated').exists())


class SeatCorrectionAccessTests(SeatCorrectionTestCase):
    def assert_unchanged(self):
        self.old_seat.refresh_from_db()
        self.assertEqual((self.old_seat.title, self.old_seat.job_template_id), ('Software Engineer', None))

    def test_an_administrator_who_is_not_a_superuser_is_refused(self):
        keys = ['employees.view', 'org_chart.view', 'org_structure.edit', 'settings.edit']
        for name, branch in (('editor', self.employee.branch), ('far_editor', OTHER_BRANCH)):
            editor = self.person(name, keys=keys, branch=branch)
            for fields in ({'title': 'Director'}, {'job_template': str(self.job.pk)}):
                self.assertEqual(self.edit(editor, self.old_seat, **fields).status_code, 409)
        self.assert_unchanged()

    def test_hr_a_manager_and_the_holder_are_refused(self):
        for person in (self.hr, self.manager, self.employee):
            self.assertEqual(self.edit(person, self.old_seat, title='Director').status_code, 403)
        self.assert_unchanged()

    def test_nobody_signed_in_is_refused(self):
        response = APIClient().patch(f'/api/org-structure/positions/{self.old_seat.pk}/', {'title': 'Director'}, format='json')
        self.assertEqual(response.status_code, 401)
        self.assert_unchanged()

    def test_the_placement_itself_is_untouched(self):
        before = Placement.objects.values_list('pk', 'effective_from', 'effective_to').get(employee=self.employee)
        self.edit(self.root, self.old_seat, title='Software Developer')
        self.assertEqual(Placement.objects.values_list('pk', 'effective_from', 'effective_to').get(employee=self.employee), before)
