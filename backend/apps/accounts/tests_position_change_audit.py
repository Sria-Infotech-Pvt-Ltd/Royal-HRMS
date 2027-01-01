"""What surrounds a decision must leave a trace too: who may raise (the reporting manager), who may approve, and since when a seat is held."""
from __future__ import annotations

from datetime import timedelta

from django.contrib import admin as django_admin
from django.test import RequestFactory

from apps.accounts.factories import make_user
from apps.accounts.models import AuditLog, OrgUnit, Placement, PositionChangeApprover, User
from apps.accounts.position_change_test_support import BRANCH, HR_KEYS, PositionChangeTestCase
from apps.accounts.services_placement import assign_position


class ManagerChangeTests(PositionChangeTestCase):
    def last_edit(self) -> dict:
        return AuditLog.objects.filter(action='employee_updated', object_id=str(self.employee.pk)).latest('created_at').changes

    def test_no_screen_sets_a_reporting_manager_by_hand(self):
        code, client = self.employee.employee_id, self.api(self.hr)
        body = {'reporting_manager_id': str(self.other_manager.pk)}
        self.assertEqual(client.patch(f'/api/employees/{code}/reporting-manager/', body, format='json').status_code, 400)
        self.assertEqual(client.put(f'/api/employees/{code}/', body, format='json').status_code, 400)
        self.employee.refresh_from_db()
        self.assertEqual(self.employee.reporting_manager, self.manager)

    def test_a_changed_dotted_line_manager_is_recorded_once(self):
        code, client = self.employee.employee_id, self.api(self.hr)
        daily = self.person('daily', team=True, keys=['leave.approve'])
        for _repeat in range(2):
            response = client.put(f'/api/employees/{code}/', {'dotted_line_manager_id': str(daily.pk)}, format='json')
            self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(self.last_edit()['dotted_line_manager'], {'from': self.manager.employee_id, 'to': daily.employee_id})
        self.assertEqual(AuditLog.objects.filter(action='employee_updated', object_id=str(self.employee.pk)).count(), 1)  # no change, no entry

    def test_the_manager_an_approved_change_brings_is_recorded(self):
        head = self.person('platformhead')
        assign_position(head, self.seat(self.new_unit, 'Head of Platform', is_chief=True), effective_from=self.since)
        change = self.submitted()
        self.assertEqual(self.approve(change).status_code, 200)
        entry = AuditLog.objects.get(action='position_change_applied', object_id=str(change.pk))
        self.assertEqual(entry.ip_address, '127.0.0.1')
        synced = AuditLog.objects.filter(action='reporting_manager_from_org_chart', object_id=str(self.employee.pk)).latest('created_at')
        self.assertIn(head.employee_id, synced.changes['reporting_manager']['to'])
        self.assertIn(self.manager.employee_id, synced.changes['dotted_line_manager']['to'])


class RuleChangeTests(PositionChangeTestCase):
    def test_nobody_names_themselves_as_an_approver(self):
        both = self.person('hradmin', keys=[*HR_KEYS, 'settings.edit'])
        url = '/api/position-changes/settings/approvers/'
        self.assertEqual(self.api(both).post(url, {'user': str(both.pk)}, format='json').status_code, 403)
        offered = [person['id'] for person in self.api(both).get('/api/position-changes/settings/').json()['data']['eligible_approvers']]
        self.assertNotIn(str(both.pk), offered)
        self.assertEqual(self.api(self.admin).post(url, {'user': str(both.pk)}, format='json').status_code, 201)
        self.assertEqual(PositionChangeApprover.objects.get().assigned_by, self.admin)

    def test_the_audit_trail_cannot_be_deleted_in_django_admin(self):
        request = RequestFactory().get('/admin/')
        request.user = User.objects.create_superuser('root@example.com', 'TestPass123!')
        self.assertFalse(django_admin.site._registry[AuditLog].has_delete_permission(request))
        self.assertIn('reporting_manager', django_admin.site._registry[User].readonly_fields)


class PlacementRecordTests(PositionChangeTestCase):
    def setUp(self):
        super().setUp()
        self.client_api = self.api(self.person('chart', keys=['employees.view', 'employees.edit', 'org_chart.view', 'org_structure.edit', 'settings.edit']))

    def test_the_date_somebody_started_in_a_seat_cannot_be_rewritten(self):
        for start in (self.today, self.today + timedelta(days=3), self.since - timedelta(days=30)):
            response = self.client_api.post(f'/api/org-structure/positions/{self.old_seat.pk}/placements/', {
                'employee': str(self.employee.pk), 'effective_from': start.isoformat()}, format='json')
            self.assertEqual(response.status_code, 409, response.content)
        held = Placement.objects.get(employee=self.employee)
        self.assertEqual((held.effective_from, held.effective_to), (self.since, None))

    def test_a_first_position_and_a_renamed_unit_are_recorded_with_what_changed(self):
        hire = make_user('first@example.com', employee_id='PC9100', branch=BRANCH)
        self.assertEqual(self.client_api.put('/api/employees/PC9100/', {'position': str(self.new_seat.pk)}, format='json').status_code, 200)
        entry = AuditLog.objects.filter(action='employee_updated', object_id=str(hire.pk)).latest('created_at')
        self.assertEqual(entry.changes['position'], {'from': '', 'to': 'Senior Engineer (Platform Unit)'})
        unit = OrgUnit.objects.get(pk=self.new_unit.pk)
        self.assertEqual(self.client_api.patch(f'/api/org-structure/units/{unit.pk}/', {'name': 'Platform Group'}, format='json').status_code, 200)
        entry = AuditLog.objects.filter(module='org_structure', object_id=str(unit.pk)).latest('created_at')
        self.assertEqual(entry.changes['edits'], {'name': {'from': 'Platform Unit', 'to': 'Platform Group'}})
