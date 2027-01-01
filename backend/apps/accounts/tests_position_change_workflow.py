"""The whole workflow through the API, with a different person in each role: raise, submit, approve, reject, cancel, history."""
from __future__ import annotations

from datetime import timedelta

from django.db import DatabaseError, IntegrityError, connection, transaction

from apps.accounts.models import AuditLog, Placement, PositionChangeHistory, PositionChangeRequest, PromotionRecord
from apps.accounts.position_change_test_support import PositionChangeTestCase
from apps.accounts.services_placement import assign_position
from apps.accounts.services_position_change_apply import apply_due_changes
from apps.notifications.models import Notification


class SubmissionTests(PositionChangeTestCase):
    def test_the_form_is_filled_in_from_the_employee_record(self):
        data = self.api(self.manager).get(f'/api/employees/{self.employee.employee_id}/position-change/form/').json()['data']
        self.assertEqual(data['employee']['name'], self.employee.full_name)
        self.assertEqual(data['employee']['employee_id'], self.employee.employee_id)
        self.assertEqual((data['department'], data['current_position']), ('Delivery Unit', 'Software Engineer'))
        self.assertEqual(data['reporting_manager']['name'], self.manager.full_name)
        self.assertEqual([row['label'] for row in data['change_types']], [
            'Promotion', 'Internal Transfer', 'Role Change', 'Demotion', 'Department Change', 'Other'])

    def test_the_position_dropdown_lists_existing_vacant_positions_only(self):
        data = self.api(self.manager).get(f'/api/employees/{self.employee.employee_id}/position-change/options/').json()['data']
        offered = {row['id'] for row in data['positions']}
        self.assertIn(str(self.new_seat.pk), offered)
        self.assertNotIn(str(self.old_seat.pk), offered)
        self.assertIn('Platform Unit', [unit['name'] for unit in data['org_units']])

    def test_submitting_records_the_request_and_does_not_change_the_position(self):
        change = self.submitted()
        self.assertEqual(change.status, PositionChangeRequest.STATUS_PENDING)
        self.assertRegex(change.request_number, rf'^PCR-{self.today.year}-\d{{5}}$')
        self.assertEqual(change.requested_by, self.manager)
        self.assertIsNotNone(change.submitted_at)
        self.assertEqual((change.previous_position_title, change.new_position_title), ('Software Engineer', 'Senior Engineer'))
        self.assertEqual((change.previous_department, change.new_department), ('Delivery Unit', 'Platform Unit'))
        self.assertEqual(self.current_seat_id(), self.old_seat.pk)
        self.employee.refresh_from_db()
        self.assertEqual(self.employee.designation, 'Software Engineer')
        self.assertTrue(AuditLog.objects.filter(action='position_change_submitted', user=self.manager, object_id=str(change.pk)).exists())

    def test_hr_of_the_branch_is_notified_and_nobody_else(self):
        change = self.submitted()
        told = set(Notification.objects.filter(module='position_change', reference_id=str(change.pk)).values_list('user_id', flat=True))
        self.assertEqual(told, {self.hr.pk, self.second_hr.pk})
        self.assertTrue(Notification.objects.filter(user=self.hr, is_for_approver=True, notification_type='position_change_request').exists())

    def test_each_request_gets_its_own_number(self):
        first = self.submitted()
        self.step(self.manager, first.pk, 'cancel')
        self.assertNotEqual(first.request_number, self.submitted().request_number)

    def test_mandatory_fields_are_checked_on_submission_not_on_a_draft(self):
        for field, value in (('new_position', None), ('change_type', ''), ('effective_date', None), ('reason', '  ')):
            saved = self.draft(**{field: value})
            self.assertEqual(saved.status_code, 201, saved.content)
            refused = self.step(self.manager, saved.json()['data']['id'], 'submit')
            self.assertEqual(refused.status_code, 400, field)
            self.assertIn(field, refused.json()['data'])
        self.assertFalse(PositionChangeRequest.objects.exclude(status=PositionChangeRequest.STATUS_DRAFT).exists())

    def test_saving_again_updates_the_one_draft_and_it_can_be_discarded(self):
        first = self.draft(reason='First version').json()['data']
        second = self.draft(reason='Second version').json()['data']
        self.assertEqual(first['id'], second['id'])
        self.assertEqual(PositionChangeRequest.objects.get().reason, 'Second version')
        self.assertIsNone(PositionChangeRequest.objects.get().request_number)
        self.assertEqual(self.api(self.hr).get(f'/api/position-changes/{first["id"]}/').status_code, 404)  # a draft is private
        self.assertEqual(self.api(self.manager).delete(f'/api/position-changes/{first["id"]}/').status_code, 200)
        self.assertFalse(PositionChangeRequest.objects.exists())

    def test_invalid_choices_are_refused(self):
        taken = self.seat(self.new_unit, 'Lead Engineer')
        assign_position(self.colleague, taken, effective_from=self.since)
        cases = {
            'a held seat': {'new_position': str(taken.pk)},
            'the same seat': {'new_position': str(self.old_seat.pk)},
            'a date before the current position started': {'effective_date': (self.since - timedelta(days=1)).isoformat()},
            'the day the current position started': {'effective_date': self.since.isoformat()},
            'a date more than a year ahead': {'effective_date': (self.today + timedelta(days=400)).isoformat()},
        }
        for label, overrides in cases.items():
            saved = self.draft(**overrides)
            self.assertEqual(saved.status_code, 201, saved.content)
            refused = self.step(self.manager, saved.json()['data']['id'], 'submit')
            self.assertEqual(refused.status_code, 400, label)
        by_hand = self.draft(new_reporting_manager=str(self.other_manager.pk))
        self.assertEqual(by_hand.status_code, 400)
        self.assertIn('organisation chart', str(by_hand.json()['data']['new_reporting_manager']))
        mismatch = self.draft(new_org_unit=str(self.old_unit.pk))
        self.assertEqual(mismatch.status_code, 400)
        self.assertEqual(self.draft(change_type='sideways').status_code, 400)

    def test_backdating_is_limited_by_the_settings(self):
        self.assertEqual(self.api(self.admin).put('/api/position-changes/settings/', {'max_backdate_days': 5}, format='json').status_code, 200)
        saved = self.draft(effective_date=(self.today - timedelta(days=6)).isoformat())
        self.assertEqual(self.step(self.manager, saved.json()['data']['id'], 'submit').status_code, 400)
        self.submitted(effective_date=(self.today - timedelta(days=5)).isoformat())

    def test_a_second_request_for_the_same_employee_is_refused_while_one_is_open(self):
        change = self.submitted()
        self.assertEqual(self.step(self.manager, change.pk, 'submit').status_code, 409)  # pressing Submit twice
        another = self.draft()
        self.assertEqual(self.step(self.manager, another.json()['data']['id'], 'submit').status_code, 409)
        with self.assertRaises(IntegrityError), transaction.atomic():  # the database refuses it too
            PositionChangeRequest.objects.create(
                request_number='PCR-X', employee=self.employee, new_position=self.new_seat, effective_date=self.today,
                status=PositionChangeRequest.STATUS_PENDING, requested_by=self.manager)


class ApprovalTests(PositionChangeTestCase):
    def test_approval_moves_the_employee_and_writes_everything_down(self):
        head = self.person('platformhead')
        assign_position(head, self.seat(self.new_unit, 'Head of Platform', is_chief=True), effective_from=self.since)
        change = self.submitted()
        response = self.approve(change)
        self.assertEqual(response.status_code, 200, response.content)
        change.refresh_from_db()
        self.assertEqual((change.status, change.decided_by), (PositionChangeRequest.STATUS_APPROVED, self.hr))
        self.assertIsNotNone(change.decided_at)
        self.assertIsNotNone(change.applied_at)

        self.employee.refresh_from_db()
        self.assertEqual(self.current_seat_id(), self.new_seat.pk)
        self.assertEqual(self.employee.designation, 'Senior Engineer')
        self.assertEqual((self.employee.reporting_manager, self.employee.dotted_line_manager), (head, self.manager))
        old = Placement.objects.get(employee=self.employee, position=self.old_seat)
        self.assertEqual(old.effective_to, self.today - timedelta(days=1))  # the earlier position stays on record

        row = PositionChangeHistory.objects.get(employee=self.employee)
        self.assertEqual((row.previous_position, row.new_position), ('Software Engineer', 'Senior Engineer'))
        self.assertEqual((row.requested_by_name, row.decided_by_name), (self.manager.full_name, self.hr.full_name))
        self.assertEqual((row.final_status, row.effective_date), ('approved', self.today))
        self.assertEqual(set(AuditLog.objects.filter(module='position_change', object_id=str(change.pk)).values_list('action', flat=True)),
                         {'position_change_submitted', 'position_change_approved', 'position_change_applied'})
        self.assertTrue(PromotionRecord.objects.filter(employee=self.employee, new_designation='Senior Engineer').exists())

    def test_the_manager_and_the_employee_are_told_once_each(self):
        change = self.submitted()
        self.approve(change)
        self.assertEqual(Notification.objects.filter(user=self.manager, title='Position Change Approved').count(), 1)
        self.assertEqual(Notification.objects.filter(user=self.employee).count(), 1)  # the promotion congratulation, nothing twice

    def test_a_move_that_is_not_a_promotion_is_not_announced_as_one(self):
        self.approve(self.submitted(change_type='demotion'))
        notice = Notification.objects.get(user=self.employee)
        self.assertEqual(notice.title, 'Your Position Change Is Approved')
        self.assertFalse(PromotionRecord.objects.exists())

    def test_nothing_can_be_decided_twice(self):
        change = self.submitted()
        self.assertEqual(self.approve(change).status_code, 200)
        self.assertEqual(self.approve(change).status_code, 409)
        self.assertEqual(self.approve(change, self.second_hr).status_code, 409)
        self.assertEqual(self.step(self.hr, change.pk, 'reject', {'reason': 'Too late'}).status_code, 409)
        self.assertEqual(PositionChangeHistory.objects.count(), 1)
        self.assertEqual(Placement.objects.filter(employee=self.employee).count(), 2)

    def test_a_rejected_or_cancelled_request_cannot_be_approved(self):
        rejected = self.submitted()
        self.assertEqual(self.step(self.hr, rejected.pk, 'reject', {'reason': 'No budget'}).status_code, 200)
        self.assertEqual(self.approve(rejected).status_code, 409)
        cancelled = self.submitted()
        self.assertEqual(self.step(self.manager, cancelled.pk, 'cancel').status_code, 200)
        self.assertEqual(self.approve(cancelled).status_code, 409)
        self.assertEqual(self.current_seat_id(), self.old_seat.pk)

    def test_approval_is_refused_when_the_seat_was_filled_meanwhile(self):
        change = self.submitted()
        assign_position(self.colleague, self.new_seat, effective_from=self.today)
        self.assertEqual(self.approve(change).status_code, 409)
        change.refresh_from_db()
        self.assertEqual(change.status, PositionChangeRequest.STATUS_PENDING)
        self.assertEqual(self.current_seat_id(), self.old_seat.pk)
        self.assertFalse(PositionChangeHistory.objects.exists())

    def test_rejection_needs_a_reason_and_leaves_the_position_alone(self):
        change = self.submitted()
        self.assertEqual(self.step(self.hr, change.pk, 'reject', {'reason': ' '}).status_code, 400)
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.step(self.hr, change.pk, 'reject', {'reason': 'No budget this year'}).status_code, 200)
        change.refresh_from_db()
        self.assertEqual((change.status, change.decision_note), ('rejected', 'No budget this year'))
        self.assertEqual(self.current_seat_id(), self.old_seat.pk)
        self.assertIn('No budget this year', Notification.objects.get(user=self.manager, title='Position Change Rejected').message)
        self.assertFalse(Notification.objects.filter(user=self.employee).exists())
        self.assertTrue(AuditLog.objects.filter(action='position_change_rejected', user=self.hr).exists())


class FutureDateTests(PositionChangeTestCase):
    def setUp(self):
        super().setUp()
        self.start = self.today + timedelta(days=10)
        self.change = self.submitted(effective_date=self.start.isoformat(), change_type='internal_transfer')
        self.assertEqual(self.approve(self.change).status_code, 200)
        self.change.refresh_from_db()

    def test_the_position_changes_on_the_effective_date_not_on_approval(self):
        self.assertTrue(self.change.is_scheduled)
        self.assertEqual(self.current_seat_id(), self.old_seat.pk)
        self.employee.refresh_from_db()
        self.assertEqual(self.employee.designation, 'Software Engineer')
        self.assertEqual(apply_due_changes(self.start - timedelta(days=1))['applied'], 0)
        self.assertEqual(apply_due_changes(self.start)['applied'], 1)
        self.assertEqual(apply_due_changes(self.start)['applied'], 0)  # running the job again changes nothing
        self.employee.refresh_from_db()
        self.assertEqual(self.employee.designation, 'Senior Engineer')
        self.assertEqual(Placement.objects.get(employee=self.employee, position=self.new_seat).effective_from, self.start)

    def test_the_promised_seat_is_reserved(self):
        from apps.accounts.services_position_guard import PositionChangeRequired
        with self.assertRaises(PositionChangeRequired):
            assign_position(self.colleague, self.new_seat, effective_from=self.today)
        self.assertEqual(self.step(self.manager, self.draft().json()['data']['id'], 'submit').status_code, 409)

    def test_hr_can_call_it_off_with_a_reason_and_the_history_keeps_both_rows(self):
        self.assertEqual(self.step(self.manager, self.change.pk, 'cancel', {'reason': 'x'}).status_code, 403)
        self.assertEqual(self.step(self.hr, self.change.pk, 'cancel').status_code, 400)
        self.assertEqual(self.step(self.hr, self.change.pk, 'cancel', {'reason': 'Project stopped'}).status_code, 200)
        self.assertEqual(sorted(PositionChangeHistory.objects.values_list('final_status', flat=True)), ['approved', 'cancelled'])
        self.assertEqual(apply_due_changes(self.start)['applied'], 0)

    def test_somebody_who_left_is_not_moved_and_the_seat_is_free_again(self):
        self.employee.is_active = False
        self.employee.save(update_fields=['is_active'])
        self.assertEqual(apply_due_changes(self.start)['applied'], 0)
        self.change.refresh_from_db()
        self.assertEqual(self.change.status, 'cancelled')
        self.assertFalse(Placement.objects.filter(position=self.new_seat).exists())


class HistoryTests(PositionChangeTestCase):
    def history(self, viewer):
        return self.api(viewer).get(f'/api/employees/{self.employee.employee_id}/position-history/')

    def test_the_history_grows_and_earlier_rows_never_change(self):
        rejected = self.submitted()
        self.step(self.hr, rejected.pk, 'reject', {'reason': 'Not yet'})
        self.approve(self.submitted(effective_date=(self.today - timedelta(days=1)).isoformat()))
        third_seat = self.seat(self.new_unit, 'Principal Engineer')
        self.approve(self.submitted(new_position=str(third_seat.pk)))
        rows = self.history(self.hr).json()['data']['results']
        self.assertEqual([row['final_status'] for row in rows], ['approved', 'approved', 'rejected'])
        self.assertEqual([row['new_position'] for row in rows], ['Principal Engineer', 'Senior Engineer', 'Senior Engineer'])

    def test_the_employee_sees_their_approved_changes_but_not_a_rejected_proposal(self):
        rejected = self.submitted()
        self.step(self.hr, rejected.pk, 'reject', {'reason': 'Not yet'})
        self.assertEqual(self.history(self.employee).json()['data']['count'], 0)
        self.approve(self.submitted())
        rows = self.history(self.employee).json()['data']['results']
        self.assertEqual([row['final_status'] for row in rows], ['approved'])
        self.assertEqual(self.history(self.colleague).status_code, 404)
        self.assertEqual(self.history(self.foreign_hr).status_code, 404)

    def test_the_database_refuses_to_change_or_delete_a_row(self):
        self.approve(self.submitted())
        for statement in ("UPDATE hrms_position_change_history SET reason = 'x'", 'DELETE FROM hrms_position_change_history'):
            with self.assertRaises(DatabaseError), transaction.atomic(), connection.cursor() as cursor:
                cursor.execute(statement)
        self.assertEqual(PositionChangeHistory.objects.count(), 1)

    def test_the_action_history_shows_the_move_under_its_own_name(self):
        self.approve(self.submitted(change_type='role_change'))
        rows = self.api(self.hr).get(f'/api/employees/{self.employee.employee_id}/action-history/').json()['data']
        self.assertEqual(rows[-1]['action_type'], 'Role Change')
        self.assertEqual(rows[-1]['position_title'], 'Senior Engineer')
