"""A superuser changes a position directly: no HR approval, the same checks, and a complete record of who did it."""
from __future__ import annotations

from datetime import timedelta

from rest_framework.test import APIClient

from apps.accounts.models import AuditLog, PositionChangeHistory, PositionChangeRequest, User
from apps.accounts.position_change_test_support import PositionChangeTestCase
from apps.accounts.services_placement import assign_position
from apps.notifications.models import Notification


class DirectChangeTestCase(PositionChangeTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.root = User.objects.create_superuser('root@example.com', 'TestPass123!')

    def change_directly(self, **overrides):
        """Saves the form and submits it, as the screen does. Returns (response of the submission, the request)."""
        saved = self.draft(self.root, **overrides)
        self.assertEqual(saved.status_code, 201, saved.content)
        change_id = saved.json()['data']['id']
        with self.captureOnCommitCallbacks(execute=True):
            response = self.step(self.root, change_id, 'submit')
        return response, PositionChangeRequest.objects.get(pk=change_id)


class DirectChangeTests(DirectChangeTestCase):
    def test_the_position_changes_at_once_and_everything_is_recorded(self):
        response, change = self.change_directly()
        self.assertEqual((response.status_code, response.json()['message']), (200, 'The position was changed.'), response.content)
        self.assertEqual(self.current_seat_id(), self.new_seat.pk)
        self.employee.refresh_from_db()
        self.assertEqual(self.employee.designation, 'Senior Engineer')
        self.assertEqual((change.status, change.requested_by, change.decided_by), ('approved', self.root, self.root))
        self.assertIsNotNone(change.applied_at)

        history = PositionChangeHistory.objects.get(employee=self.employee)
        self.assertEqual((history.previous_position, history.new_position, history.final_status), ('Software Engineer', 'Senior Engineer', 'approved'))
        entry = AuditLog.objects.get(action='position_change_direct')
        self.assertEqual((entry.user, entry.changes['position']), (self.root, {'from': 'Software Engineer', 'to': 'Senior Engineer'}))
        self.assertEqual(entry.changes['reason'], 'Ready for more responsibility')
        self.assertFalse(AuditLog.objects.filter(action='position_change_approved').exists(), 'a direct change is never shown as an HR approval')

    def test_only_the_employee_is_told(self):
        self.change_directly(change_type='role_change')
        told = set(Notification.objects.filter(module='position_change').values_list('user__email', flat=True))
        self.assertEqual(told, {self.employee.email})

    def test_a_later_date_is_scheduled_and_can_be_called_off(self):
        response, change = self.change_directly(effective_date=(self.today + timedelta(days=5)).isoformat())
        self.assertEqual(response.json()['message'], 'The position change is scheduled.')
        self.assertTrue(response.json()['data']['can_cancel'])
        self.assertEqual(self.current_seat_id(), self.old_seat.pk)
        cancelled = self.step(self.root, change.pk, 'cancel', {'reason': 'Wrong date'})
        self.assertEqual(cancelled.status_code, 200, cancelled.content)
        change.refresh_from_db()
        self.assertEqual(change.status, 'cancelled')

    def test_the_reporting_manager_follows_the_new_seat(self):
        head = self.person('platformhead')
        assign_position(head, self.seat(self.new_unit, 'Head of Platform', is_chief=True), effective_from=self.since)
        response, _ = self.change_directly()
        self.assertEqual(response.status_code, 200, response.content)
        self.employee.refresh_from_db()
        self.assertEqual((self.employee.reporting_manager, self.employee.dotted_line_manager), (head, self.manager))  # the daily manager stays

    def test_the_screens_offer_it_for_everybody_but_oneself(self):
        state = self.api(self.root).get(f'/api/employees/{self.employee.employee_id}/position-change/').json()['data']
        self.assertEqual((state['can_raise'], state['is_direct'], state['is_admin_override']), (True, True, False))
        team = self.api(self.root).get('/api/position-changes/team/?page_size=100').json()['data']['results']
        listed = {row['id'] for row in team}
        self.assertTrue({str(self.employee.pk), str(self.manager.pk), str(self.foreign_hr.pk)} <= listed)
        self.assertNotIn(str(self.root.pk), listed)


class DirectChangeRefusalTests(DirectChangeTestCase):
    def assert_not_moved(self):
        self.assertEqual(self.current_seat_id(), self.old_seat.pk)
        self.assertFalse(PositionChangeHistory.objects.filter(employee=self.employee).exists())

    def test_a_reason_is_required(self):
        response, change = self.change_directly(reason='')
        self.assertEqual(response.status_code, 400)
        self.assertIn('reason', response.json()['data'])
        self.assertEqual(change.status, 'draft')
        self.assert_not_moved()

    def test_a_seat_somebody_holds_is_never_taken(self):
        assign_position(self.colleague, self.new_seat, effective_from=self.since)
        response, change = self.change_directly()
        self.assertEqual(response.status_code, 400, response.content)
        self.assertIn('new_position', response.json()['data'])
        self.assertEqual(change.status, 'draft')
        self.assert_not_moved()

    def test_a_request_waiting_for_hr_is_decided_first(self):
        self.submitted()
        response, _ = self.change_directly()
        self.assertEqual(response.status_code, 409)
        self.assert_not_moved()

    def test_nobody_changes_their_own_position(self):
        self.root.employee_id = 'PC9999'
        self.root.save(update_fields=['employee_id'])
        self.assertEqual(self.draft(self.root, employee='PC9999').status_code, 403)

    def test_everybody_else_still_needs_an_approval(self):
        for actor in (self.hr, self.foreign_hr, self.admin, self.colleague):
            self.assertIn(self.draft(actor).status_code, (403, 404), actor.email)
        change = self.submitted()   # the reporting manager
        self.assertEqual(change.status, 'pending_hr')
        self.assertFalse(self.api(self.manager).get(f'/api/employees/{self.employee.employee_id}/position-change/').json()['data']['is_direct'])
        self.assert_not_moved()

    def test_a_visitor_is_refused(self):
        self.assertEqual(APIClient().post('/api/position-changes/', self.fields(), format='json').status_code, 401)
        self.assert_not_moved()

    def test_somebody_who_is_no_longer_a_superuser_cannot_use_an_old_draft(self):
        change_id = self.draft(self.root).json()['data']['id']
        User.objects.filter(pk=self.root.pk).update(is_superuser=False)
        former = User.objects.get(pk=self.root.pk)
        self.assertIn(self.step(former, change_id, 'submit').status_code, (403, 404))
        self.assert_not_moved()
