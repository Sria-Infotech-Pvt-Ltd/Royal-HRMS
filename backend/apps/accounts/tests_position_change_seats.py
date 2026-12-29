"""The seat itself: retitling, moving, ending or deactivating the position somebody holds would change it without an approved request."""
from __future__ import annotations

from datetime import timedelta
from unittest import mock

from apps.accounts.factories import make_permission
from apps.accounts.models import AuditLog, Placement, PositionPermission
from apps.accounts.position_change_test_support import PositionChangeTestCase
from apps.accounts.services_employee_import_seats import SeatPool
from apps.accounts.services_position_change_apply import apply_due_changes
from apps.notifications.models import Notification

SEAT_KEYS = ['employees.view', 'org_chart.view', 'org_structure.edit', 'org_structure.backdate', 'settings.edit']


class SeatEditTests(PositionChangeTestCase):
    def setUp(self):
        super().setUp()
        self.editor = self.person('editor', keys=SEAT_KEYS)
        self.client_api = self.api(self.editor)

    def edit(self, seat, **fields):
        return self.client_api.patch(f'/api/org-structure/positions/{seat.pk}/', fields, format='json')

    def test_a_filled_seat_keeps_its_title_and_unit(self):
        for fields in ({'title': 'Director'}, {'org_unit': str(self.new_unit.pk)}):
            response = self.edit(self.old_seat, **fields)
            self.assertEqual(response.status_code, 409, response.content)
            self.assertIn('held by', response.json()['message'])
        self.old_seat.refresh_from_db()
        self.employee.refresh_from_db()
        self.assertEqual((self.old_seat.title, self.old_seat.org_unit_id), ('Software Engineer', self.old_unit.pk))
        self.assertEqual(self.employee.designation, 'Software Engineer')

    def test_a_vacant_seat_and_the_grade_of_a_filled_one_can_be_edited_and_are_recorded(self):
        self.assertEqual(self.edit(self.new_seat, title='Principal Engineer').status_code, 200)
        self.assertEqual(self.edit(self.old_seat, title='Software Engineer', grade='L4').status_code, 200)  # the title is sent back unchanged
        entry = AuditLog.objects.filter(module='org_structure', object_id=str(self.old_seat.pk)).latest('created_at')
        self.assertEqual(entry.changes['edits'], {'grade': {'from': 'L3', 'to': 'L4'}})
        self.assertIn('held by', entry.changes['seat'])

    def test_nobody_edits_their_own_seat(self):
        own = Placement.objects.get(employee=self.editor).position
        self.assertEqual(self.edit(own, is_chief=True).status_code, 409)
        own.refresh_from_db()
        self.assertFalse(own.is_chief)

    def test_a_seat_promised_by_an_approved_change_is_frozen_too(self):
        change = self.submitted(effective_date=(self.today + timedelta(days=5)).isoformat())
        self.assertEqual(self.approve(change).status_code, 200)
        self.assertEqual(self.edit(self.new_seat, title='Director').status_code, 409)
        self.assertEqual(self.client_api.post(f'/api/org-structure/positions/{self.new_seat.pk}/deactivate/').status_code, 409)
        pool = SeatPool(self.editor)  # the bulk import does not hand it out either
        self.assertIsNone(pool.allocate(self.new_unit.name, 'Senior Engineer', self.today, 2).position)

    def test_only_a_free_seat_can_be_deactivated(self):
        url = '/api/org-structure/positions/{}/deactivate/'
        self.assertEqual(self.client_api.post(url.format(self.old_seat.pk)).status_code, 409)
        self.assertEqual(self.client_api.post(url.format(self.new_seat.pk)).status_code, 200)
        self.assertEqual(self.current_seat_id(), self.old_seat.pk)

    def test_an_end_date_cannot_be_slipped_in_by_assigning_the_same_seat_again(self):
        held = Placement.objects.get(employee=self.employee)
        for start in (held.effective_from, self.today):
            response = self.client_api.post(f'/api/org-structure/positions/{self.old_seat.pk}/placements/', {
                'employee': str(self.employee.pk), 'effective_from': start.isoformat(), 'effective_to': self.today.isoformat()}, format='json')
            self.assertEqual(response.status_code, 409, response.content)
        held.refresh_from_db()
        self.assertIsNone(held.effective_to)
        self.assertEqual(Placement.objects.filter(employee=self.employee).count(), 1)

    def test_hr_approves_the_position_the_manager_asked_for_not_a_renamed_one(self):
        change = self.submitted()
        self.assertEqual(self.edit(self.new_seat, title='Director').status_code, 200)  # still vacant, so it may be renamed
        self.assertEqual(self.approve(change).status_code, 409)
        self.assertEqual(self.current_seat_id(), self.old_seat.pk)


class SafetyNetTests(PositionChangeTestCase):
    def test_a_seat_that_gained_access_after_the_approval_is_not_given_out_by_the_nightly_job(self):
        start = self.today + timedelta(days=5)
        change = self.submitted(effective_date=start.isoformat())
        self.assertEqual(self.approve(change).status_code, 200)
        PositionPermission.objects.create(position=self.new_seat, permission=make_permission('settings.edit'))
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(apply_due_changes(start)['failed'], 1)
        change.refresh_from_db()
        self.assertIn('may not hand out', change.apply_error)
        self.assertEqual(self.current_seat_id(), self.old_seat.pk)
        self.assertTrue(AuditLog.objects.filter(action='position_change_not_applied', object_id=str(change.pk)).exists())
        self.assertTrue(Notification.objects.filter(user=self.hr, title='Approved Position Change Could Not Take Effect').exists())

    def test_somebody_who_cannot_sign_in_is_neither_told_nor_allowed(self):
        self.hr.login_disabled = True
        self.hr.save(update_fields=['login_disabled'])
        change = self.submitted()
        self.assertFalse(Notification.objects.filter(user=self.hr).exists())
        self.assertTrue(Notification.objects.filter(user=self.second_hr, title='Position Change Request Pending Your Approval').exists())
        self.assertEqual(self.approve(change).status_code, 404)

    def test_hr_admin_is_told_when_nobody_can_decide(self):
        for person in (self.hr, self.second_hr, self.foreign_hr):
            person.is_active = False
            person.save(update_fields=['is_active'])
        self.submitted()
        titles = list(Notification.objects.filter(user=self.admin).values_list('title', flat=True))
        self.assertEqual(titles, ['Position Change Request Has No Approver'])

    def test_a_blank_employee_code_finds_nobody(self):
        self.assertEqual(self.draft(employee='').status_code, 404)
        self.assertEqual(self.draft(employee='  ').status_code, 404)

    def test_the_log_never_holds_the_address_of_a_private_file(self):
        from apps.accounts import views_position_change_documents as documents
        document = mock.Mock(pk='doc')
        document.file.url = 'https://files.example.com/secret-signature'
        with mock.patch.object(documents.PositionChangeDocument.objects, 'filter') as rows, \
                mock.patch.object(documents.http_req, 'get', side_effect=OSError('https://files.example.com/secret-signature')), \
                self.assertLogs(documents.logger, 'ERROR') as captured:
            rows.return_value.first.return_value = document
            change_id, document_id = self.employee.pk, self.manager.pk
            response = self.api(self.hr).get(f'/api/position-changes/{change_id}/documents/{document_id}/')
        self.assertEqual(response.status_code, 502)
        self.assertNotIn('secret-signature', ' '.join(captured.output))
