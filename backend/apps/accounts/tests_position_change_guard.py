"""NO DIRECT POSITION EDITING: every other door that could move an employee is closed, whoever knocks (HR and administrators too)."""
from __future__ import annotations

import ast
from datetime import timedelta
from pathlib import Path

from django.contrib import admin as django_admin

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import EmploymentAction, Placement, User
from apps.accounts.models_personnel_action import PersonnelActionRequest
from apps.accounts.position_change_test_support import BRANCH, PositionChangeTestCase
from apps.accounts.services_actions import ActionConflictError, apply_employment_action
from apps.accounts.services_placement import assign_position
from apps.accounts.services_position_guard import PositionChangeRequired


class ClosedDoorTests(PositionChangeTestCase):
    def setUp(self):
        super().setUp()
        keys = ['employees.view', 'employees.edit', 'employees.approve', 'settings.edit', 'org_structure.edit', 'org_structure.backdate', 'employees.raise_action']
        self.powerful = self.person('powerful', keys=keys)
        self.code = self.employee.employee_id

    def assert_not_moved(self):
        self.assertEqual(self.current_seat_id(), self.old_seat.pk)
        self.assertEqual(Placement.objects.filter(employee=self.employee).count(), 1)
        self.employee.refresh_from_db()
        self.assertEqual((self.employee.designation, self.employee.department), ('Software Engineer', self.employee.department))

    def test_editing_the_employee_record(self):
        for method in ('put', 'patch'):
            response = getattr(self.api(self.powerful), method)(f'/api/employees/{self.code}/', {'position': str(self.new_seat.pk)}, format='json')
            self.assertEqual(response.status_code, 409, response.content)
            self.assertIn('position change request', response.json()['message'])
        self.assert_not_moved()

    def test_the_rest_of_the_record_can_still_be_edited_with_the_same_position_sent_back(self):
        response = self.api(self.powerful).put(f'/api/employees/{self.code}/', {'position': str(self.old_seat.pk), 'work_mode': 'remote'}, format='json')
        self.assertEqual(response.status_code, 200, response.content)
        self.assert_not_moved()

    def test_sending_designation_or_department_changes_nothing(self):
        self.api(self.powerful).put(f'/api/employees/{self.code}/', {'designation': 'Director', 'department': 'Board'}, format='json')
        self.assert_not_moved()

    def test_the_org_chart(self):
        client = self.api(self.powerful)
        assign = client.post(f'/api/org-structure/positions/{self.new_seat.pk}/placements/', {'employee': str(self.employee.pk), 'effective_from': self.today.isoformat()}, format='json')
        self.assertEqual(assign.status_code, 409, assign.content)
        displace = client.post(f'/api/org-structure/positions/{self.old_seat.pk}/placements/', {'employee': str(self.colleague.pk), 'effective_from': self.today.isoformat()}, format='json')
        self.assertEqual(displace.status_code, 409, displace.content)
        self.assertEqual(client.post(f'/api/org-structure/positions/{self.old_seat.pk}/placements/end/', {}, format='json').status_code, 409)
        held = Placement.objects.get(employee=self.employee)
        self.assertEqual(client.delete(f'/api/org-structure/placements/{held.pk}/').status_code, 409)
        self.assert_not_moved()
        self.assertFalse(Placement.objects.filter(employee=self.colleague).exists())

    def test_the_bulk_move(self):
        response = self.api(self.powerful).post('/api/employees/bulk-move-org-unit/', {'moves': [{'employee_id': self.code, 'position_id': str(self.new_seat.pk)}]}, format='json')
        self.assertEqual(response.json()['data']['moved'], [])
        self.assertIn('position change request', response.json()['data']['skipped'][0]['reason'])
        self.assert_not_moved()

    def test_perform_an_action(self):
        raiser = self.person('raiser', keys=['employees.view', 'employees.raise_action'], team=True)
        self.employee.reporting_manager = raiser
        self.employee.save(update_fields=['reporting_manager'])
        for action_type in ('promotion', 'org_assignment'):
            response = self.api(raiser).post(f'/api/employees/{self.code}/action-requests/', {
                'action_type': action_type, 'reason': 'restructuring', 'effective_from': self.today.isoformat(), 'position': str(self.new_seat.pk),
            }, format='json')
            self.assertEqual(response.status_code, 409, response.content)
        old_request = PersonnelActionRequest.objects.create(
            employee=self.employee, action_type='promotion', reason='restructuring', effective_from=self.today, raised_by=raiser,
            payload={'position': str(self.new_seat.pk)}, steps=[{'key': 'hr', 'label': 'HR', 'status': 'pending'}])
        self.assertEqual(self.api(self.powerful).post(f'/api/action-requests/{old_request.pk}/approve/', {}, format='json').status_code, 409)
        old_request.refresh_from_db()
        self.assertEqual(old_request.status, PersonnelActionRequest.STATUS_PENDING)  # it can still be rejected
        self.assert_not_moved()

    def test_scheduled_employment_actions(self):
        from apps.accounts.models_actions import ActionType
        action_type = ActionType.objects.create(code='PC_TEST', name='Move', effects=[{'handler': 'set_placement'}])
        action = EmploymentAction.objects.create(
            employee=self.employee, action_type=action_type, effective_date=self.today, payload={'position_id': str(self.new_seat.pk)},
            created_by=self.powerful, applied_by=self.powerful)
        with self.assertRaises(ActionConflictError):
            apply_employment_action(action)
        self.assert_not_moved()

    def test_any_other_code_path(self):
        with self.assertRaises(PositionChangeRequired):
            assign_position(self.employee, self.new_seat, effective_from=self.today, created_by=self.powerful)
        self.assert_not_moved()

    def test_an_unapproved_or_foreign_request_authorises_nothing(self):
        pending = self.submitted()
        with self.assertRaises(PositionChangeRequired):
            assign_position(self.employee, self.new_seat, effective_from=self.today, position_change=pending)
        pending.status = 'approved'  # only in memory: the guard reads the database
        with self.assertRaises(PositionChangeRequired):
            assign_position(self.employee, self.new_seat, effective_from=self.today, position_change=pending)
        self.assert_not_moved()

    def test_deactivating_and_reactivating_does_not_open_a_way_round(self):
        from apps.accounts.services_placement import vacate_employee
        vacate_employee(self.employee)
        with self.assertRaises(PositionChangeRequired):
            assign_position(self.employee, self.new_seat, effective_from=self.today + timedelta(days=1))

    def test_django_admin_shows_designation_and_department_read_only(self):
        self.assertTrue({'designation', 'department'} <= set(django_admin.site._registry[User].readonly_fields))


class FirstPositionTests(PositionChangeTestCase):
    def test_somebody_who_never_had_a_position_still_gets_one_directly(self):
        hire = make_user('hire@example.com', employee_id='PC9001', branch=BRANCH)
        hr = make_user('door@example.com', employee_id='PC9002', branch=BRANCH, role=make_role('pc_door', permission_codenames=['employees.view', 'employees.edit']))
        response = self.api(hr).put(f'/api/employees/{hire.employee_id}/', {'position': str(self.new_seat.pk)}, format='json')
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(self.current_seat_id(hire), self.new_seat.pk)


class PlacementWritersTests(PositionChangeTestCase):
    """A new piece of code that writes placements or designations itself would go round the guard: it fails here."""
    WRITERS = {'accounts/services_placement.py', 'accounts/views/org_structure.py', 'accounts/factories.py', 'announcements/lifecycle_test_support.py'}
    # A confirmation keeps the title its letter was written with. That is the confirmation's own field, not the employee's, so only
    # this one variable in this one file is let through: `employee.designation = ...` there still fails.
    OWN_FIELDS = {('accounts/services_confirmation.py', 'confirmation')}

    def _is_title_write(self, node: ast.AST, relative: str) -> bool:
        return isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Attribute) and target.attr == 'designation' and (relative, ast.unparse(target.value)) not in self.OWN_FIELDS
            for target in node.targets)

    def test_the_exception_covers_the_confirmation_record_and_nothing_else(self):
        own, employee = (ast.parse(f'{name}.designation = title').body[0] for name in ('confirmation', 'employee'))
        self.assertFalse(self._is_title_write(own, 'accounts/services_confirmation.py'))
        self.assertTrue(self._is_title_write(employee, 'accounts/services_confirmation.py'))
        self.assertTrue(self._is_title_write(own, 'accounts/services_letter.py'))

    def test_only_the_known_files_create_placements_or_set_a_designation(self):
        apps_dir = Path(__file__).resolve().parents[1]
        found = set()
        for path in apps_dir.rglob('*.py'):
            relative = path.relative_to(apps_dir).as_posix()
            if {'migrations', 'management'} & set(path.parts) or path.name.startswith('tests'):
                continue
            for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
                is_new_row = isinstance(node, ast.Call) and (
                    (isinstance(node.func, ast.Name) and node.func.id == 'Placement')
                    or (isinstance(node.func, ast.Attribute) and node.func.attr in ('create', 'bulk_create', 'update_or_create', 'get_or_create')
                        and ast.unparse(node.func.value).startswith('Placement.objects')))
                if is_new_row or self._is_title_write(node, relative):
                    found.add(relative)
        self.assertEqual(found - self.WRITERS, set())
        self.assertIn('accounts/services_placement.py', found)
